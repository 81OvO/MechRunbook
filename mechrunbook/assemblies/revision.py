"""Reuse preflighted in-memory results between adjacent assembly revisions."""

from collections import Counter
from itertools import combinations
from math import fsum

from ..agent.cli import _digest, _json
from ..solid import kernel as k
from . import geometry as geo
from .exchange import exchange
from .model import endpoint, expand, matrix, part_model


def digest(obj):
    return _digest(_json(obj))


class Replay:
    """The verification pass executes every function even for a matching dependency signature."""

    stages = ("parts", "placements", "interfaces", "narrow_phase")

    def __init__(self, previous, full):
        self.previous = previous
        self.full = full
        self.values = {stage: {} for stage in self.stages}
        self.keys = {stage: {} for stage in self.stages}
        self.trace = {stage: dict(rebuilt=[], reused=[], removed=[]) for stage in self.stages}

    def calculate(self, stage, name, inputs, function, *args):
        key = self.keys[stage][name] = digest(inputs)
        eligible = self.previous is not None and self.previous.keys[stage].get(name) == key
        self.trace[stage]["reused" if eligible else "rebuilt"].append(name)
        if eligible and not self.full:
            result = self.previous.values[stage][name]
        else:
            result = function(*args)
        self.values[stage][name] = result
        return result

    def close(self, drivers):
        before = self.previous
        for stage in self.stages:
            if before is not None:
                self.trace[stage]["removed"] = sorted(before.keys[stage].keys() - self.keys[stage].keys())
        self.drivers = drivers
        changed = sorted(name for name, v in drivers.items() if before is None or before.drivers[name] != v)
        self.previous = None
        counts = {s: {kind: len(items) for kind, items in t.items()} for s, t in self.trace.items()}
        return dict(counts, changed_drivers=changed)


def _parts(request, state, replay, issues):
    parts, records, references = {}, {}, {}
    active = {n["product"] for n in state["leaves"]}
    # A complete replacement may remove every instance of the original.
    # Keep its inspected geometry as a contract source, outside the active BOM.
    for code in sorted(active.union(n["base"] for n in state["leaves"])):
        part = part_model(request["parts"][code], state["drivers"])
        product = replay.calculate("parts", code, part, geo.construct, part)
        parts[code] = dict(product, selectors=part["datums"])
        dest = records if code in active else references
        dest[code] = dict(product["data"], input=part, source_sha256=digest(request["parts"][code]),
                          resolved_sha256=replay.keys["parts"][code])
        for name, datum in dest[code]["datums"].items():
            if "issue" in datum:
                issues.append(dict(code=datum["issue"], id=code + "." + name))
    return parts, records, references


def _placements(state, parts, replay):
    placed = {}
    for node in state["leaves"]:
        code, path = node["product"], node["path"]
        inputs = [code, replay.keys["parts"][code], parts[code]["data"]["brep_sha256"], matrix(node["world"])]
        placed[path] = replay.calculate("placements", path, inputs, geo.place, parts[code], node["world"])
    return placed


def _interfaces(products, state, placed, replay, issues):
    results, paths, used = {}, set(), set()
    for name, spec in state["mates"].items():
        a, b = (endpoint(spec[key])[0] for key in ("a", "b"))
        if a not in placed or b not in placed:
            result = dict(suppressed=True, issues=[] if spec.get("optional") else ["REQUIRED_MATE_SUPPRESSED"])
        else:
            paths.update([a, b])
            used.update([spec["a"], spec["b"]])
            inputs = [spec, replay.keys["placements"][a], replay.keys["placements"][b]]
            result = replay.calculate("interfaces", name, inputs, geo.evaluate, spec, placed[a], placed[b])
        results[name] = dict(result, contract=spec)
        issues.extend(dict(code=code, id=name) for code in result["issues"])
    for path, code in sorted(state["replace"].items()):
        original = products[state["nodes"][path]["base"]]["selectors"]
        if path not in paths or not original:
            issues.append(dict(code="UNCHECKED_REPLACEMENT", id=path))
        for ref in sorted(used):
            target, label = endpoint(ref)
            if target == path and label not in original:
                issues.append(dict(code="UNKNOWN_BASE_DATUM", id=ref))
        for label, old in original.items():
            actual = placed[path]["data"]["datums"].get(label)
            ref = path + "." + label
            if not actual or actual["kind"] != old["kind"]:
                issues.append(dict(code="LOST_DATUM", id=ref))
            elif ref not in used and not geo.match(products[code]["faces"][label], old):
                issues.append(dict(code="UNMATED_DATUM_CHANGED", id=ref))
    return results, sorted(placed.keys() - paths)


def _overlap(a, b):
    return geo.volume(geo.intersection(a, b))


def _screen(placed, replay, issues):
    candidates, interference = {}, []
    for a, b in combinations(sorted(placed), 2):
        first = placed[a]["data"]["bounds_mm"]
        second = placed[b]["data"]["bounds_mm"]
        if any(min(first[d + 3], second[d + 3]) <= max(first[d], second[d]) for d in range(3)):
            continue
        key = a + "|" + b
        inputs = [replay.keys["placements"][a], replay.keys["placements"][b]]
        common = replay.calculate("narrow_phase", key, inputs, _overlap, placed[a]["body"], placed[b]["body"])
        candidates[key] = common
        if common > geo.VOLUME_TOL:
            interference.append(dict(a=a, b=b, volume_mm3=common))
            issues.append(dict(code="INTERFERENCE", id=key))
    pairs = len(placed) * (len(placed) - 1) // 2
    return dict(pairs=pairs, rejected_by_bounds=pairs - len(candidates),
                common_mm3=candidates, limit_mm3=geo.VOLUME_TOL, interferences=interference)


def _bom(nodes, records):
    # Occurrence paths describe a concrete build. Equal subassemblies share a
    # product. Suppression or a different child definition creates a new variant.
    flat, levels = Counter(), []
    masses = {}
    for path, row in reversed(list(nodes.items())):
        if not row["active"]:
            continue
        if row["kind"] == "part":
            flat[row["product"]] += 1
            masses[path] = records[row["product"]]["mass_kg"]
        else:
            masses[path] = fsum(masses[c] for c in row["children"])
    for path, row in nodes.items():
        if not row["active"] or row["kind"] != "group":
            continue
        members = {}
        for child in row["children"]:
            key = nodes[child]["product"]
            members.setdefault(key, []).append(child)
        for key, children in members.items():
            levels.append(dict(parent=path or "/", assembly=row["product"], kind=nodes[children[0]]["kind"],
                               product=key, quantity=len(children), occurrences=children,
                               total_kg=fsum(masses[c] for c in children)))
    return dict(flat=dict(sorted(flat.items())), levels=levels, mass_kg=masses[""])


def _csv(bom, revision, geometry):
    rows = ["revision,geometry_sha256,parent_path,assembly,kind,product,quantity,total_kg,occurrence_paths"]
    for row in bom["levels"]:
        rows.append(",".join([revision, geometry, row["parent"], row["assembly"], row["kind"],
                              row["product"], str(row["quantity"]), f'{row["total_kg"]:.12g}',
                              "|".join(row["occurrences"])]))
    return ("\n".join(rows) + "\n").encode("ascii")


def run(request, revision, index, previous, full):
    state = expand(k, request, revision)
    replay, issues = Replay(previous, full), []
    products, records, references = _parts(request, state, replay, issues)
    placed = _placements(state, products, replay)
    mates, unchecked = _interfaces(products, state, placed, replay, issues)
    screen = _screen(placed, replay, issues)
    # All revisions get a fresh exchange and actual readback, including a
    # failing revision. The report keeps history independent of the last result.
    step, readback = exchange(state["nodes"], products, placed)
    occurrences, geometry = {}, {}
    for path, row in state["nodes"].items():
        if not row["active"]:
            continue
        data = dict(kind=row["kind"], product=row["product"], base=row["base"], drivers=row["drivers"],
                    local=matrix(row["local"]), world=matrix(row["world"]), children=row["children"])
        if row["kind"] == "part":
            data.update(placed[path]["data"])
            geometry[path] = [row["product"], records[row["product"]]["brep_sha256"], data["world"]]
        occurrences[path or "/"] = data
    bom = _bom(state["nodes"], records)
    digest_geometry = digest(geometry)
    summary = dict(revision=revision["id"], configuration=revision["configuration"],
                   status="FAIL" if issues else "OK", instances=len(placed), parts=len(records),
                   suppressed=state["suppressed"], replacements=state["replace"], issues=issues,
                   mates=len(replay.keys["interfaces"]), checked_pairs=screen["pairs"],
                   narrow_pairs=len(screen["common_mm3"]), interferences=screen["interferences"],
                   mass_kg=bom["mass_kg"], geometry_sha256=digest_geometry, step_sha256=_digest(step),
                   recompute=replay.close(state["drivers"]))
    base = f"r{index:03d}"
    detail = dict(drivers=state["drivers"], dependencies=state["dependencies"], parts=records,
                  reference_parts=references,
                  occurrences=occurrences, mates=mates, without_mates=unchecked,
                  screening=screen, readback=readback, bom=bom)
    summary.update(state_sha256=digest(detail), step_file=base + ".step", detail_file=base + ".json",
                   bom_file=base + "-bom.csv")
    detail.update(summary=summary, work=replay.trace, keys=replay.keys)
    files = {summary["detail_file"]: _json(detail), summary["step_file"]: step,
             summary["bom_file"]: _csv(bom, revision["id"], digest_geometry)}
    return summary, files, replay
