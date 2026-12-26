"""One design request, with a common set of dimensions across delivered files."""
from pathlib import Path
import json
import re

from .. import __version__, artifacts
from ..agent.cli import _convert, _digest, _json, _regular, _write
from ..assembly.engine import _compile, _stable
from ..drawing.engine import _rebuild
from ..machine.bundle import _files, normalize, PRICING
from ..machine.expressions import resolve, paths, keys
from ..machine.graph import encode, OK
from ..machine.reviews import grade
from ..optimize.cli import _Integer, _Real
from ..solid.bundle import _bundle
from ..solid.spec import fields, identifier, require


LIMIT = 4194304


def _normalize(request):
    fields(request, {"schema", "calculation", "assembly", "sheets"})
    require(type(request["calculation"]) is dict, "expected calculation graph")
    graph = normalize(request["calculation"])
    result = _convert(dict(request, calculation=graph))
    require(type(result["schema"]) is int and result["schema"] == 1, "expected design schema 1")
    require(type(result["assembly"]) is dict and type(result["sheets"]) is dict,
            "expected assembly and sheets")
    if graph.get("mode") == "course":
        for path in paths(result["assembly"]):
            require(not any(PRICING.search(k) for k in keys(path)),
                    "commercial references are excluded in course mode")
    require(len(_json(result)) <= LIMIT, "expanded design exceeds 4 MiB")
    return result


def read(path):
    try:
        raw = artifacts._read(path, LIMIT)
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs,
                         parse_float=_Real, parse_int=_Integer, parse_constant=artifacts._float)
        return _normalize(obj)
    except RecursionError as exc:
        raise ValueError("excessive design nesting") from exc


def _part(recipe):
    # Keep downstream 'solid verify' valid while making separate runs byte-identical.
    result, files = _bundle(recipe)
    files["model.step"] = _stable(files["model.step"])
    result.pop("manifest_sha256")
    result["step_sha256"] = _digest(files["model.step"])
    files["result.json"] = _json(result)
    manifest = json.loads(files["manifest.json"])
    manifest["files"] = {k: _digest(files[k]) for k in manifest["files"]}
    files["manifest.json"] = _json(manifest)
    return files, result


def _exchange(graph, calculation, env, files):
    """An exchange record must identify a rebuilt STEP file of the same scope."""
    links = {}
    for name, row in calculation["reviews"].items():
        if row["op"] != "reopen" or "instances" not in row:
            continue
        request = resolve(graph["nodes"][name]["args"], env)
        if request["kind"] not in ("AP203", "AP214"):
            continue
        expected = request["files"][request["entry"]]
        model = env[graph["integration"]["model"]]
        candidates = []
        if set(row["instances"].values()) == model["instances"].keys():
            candidates.append("assembly/assembly.step")
        if len(row["instances"]) == 1:
            instance = next(iter(row["instances"].values()))
            if instance in model["instances"]:
                candidates.append("parts/"+model["instances"][instance]["part"]+"/model.step")
        matched = next((k for k in candidates if k in files and _digest(files[k]) == expected), None)
        links[name] = dict(status="PASS" if matched else "UNVERIFIED", artifact=matched, sha256=expected)
    return links


def _on_segment(start, end, a, b, reverse):
    """Both endpoints must lie on the same signed straight joint-space segment."""
    delta = [y-x for x, y in zip(a, b)]
    axis = max(range(len(delta)), key=lambda i: abs(delta[i]))
    scale = delta[axis]
    fractions = []
    for point in (start, end):
        t = (point[axis]-a[axis])/scale if scale else 0.
        if not 0 <= t <= 1 or any(abs(x+t*d-value) > 1e-9 for x, d, value in zip(a, delta, point)):
            return False
        fractions.append(t)
    return reverse or fractions[0] <= fractions[1]


def _paths(graph, calculation, assembly, assy, env):
    links = {}
    allowed = {frozenset(pair) for pair in assy["contacts"]}
    for name, row in calculation["continuous_reviews"].items():
        if row.get("mode") not in ("path", "domain") or row["binding_status"] != "PASS":
            continue
        request = resolve(graph["nodes"][name]["args"], env)
        link = links[name] = dict(status="UNVERIFIED", mapped_joints=row["joint_order"],
                                  assembly_clearance_mm=assy["clearance_mm"],
                                  reviewed_clearance_mm=request["clearance_mm"])
        if request["clearance_mm"] < assy["clearance_mm"]:
            link["reason"] = "review_clearance_too_small"
            continue
        state = "held" if "payload" in request else "none"
        if state not in request["states"]:
            link["reason"] = "assembly_load_not_reviewed"
            continue
        unapproved = [sorted(row["instances"][key] for key in seat["pair"])
                      for seat in request.get("seats", []) if seat["state"] == state]
        unapproved = [pair for pair in unapproved if frozenset(pair) not in allowed]
        if unapproved:
            link.update(reason="unapproved_contact", pairs=unapproved)
            continue
        if row["mode"] == "domain":
            link.update(status="PASS", coverage="declared_domain")
            continue
        path, reverse = request["path_deg"], request.get("bidirectional", False)
        points = [[f["q"][k] for k in row["joint_order"]] for f in assembly["motion"]["frames"]]
        if not points or len(points)*len(path) > 1_000_000:
            link["reason"] = "no_frames_or_comparison_budget"
            continue
        # The assembly carries its modelled payload. A docked segment cannot
        # substitute for movement with that body fixed on the end effector.
        for i, (start, end) in enumerate(zip(points, points[1:] or points)):
            if not any(("payload" not in request or state == "held")
                       and _on_segment(start, end, a, b, reverse)
                       for a, b, state in zip(path, path[1:], request["states"])):
                link.update(reason="assembly_segment_outside_review", segment=i)
                break
        else:
            link.update(status="PASS", frames=len(points))
    return links


def _impact(before, result, files, calculation):
    old, old_files = before
    changed = sorted(k for k in old_files.keys() | files.keys()
                     if k not in ("manifest.json", "result.json") and old_files.get(k) != files.get(k))
    return dict(previous_manifest_sha256=old["manifest_sha256"], previous_status=old["status"],
                previous_issues=old["issues"], changed_inputs=calculation["revision"]["changed_inputs"],
                recomputed=calculation["recomputed"], reused=calculation["reused"],
                delta_mass_kg=result["mass_kg"]-old["mass_kg"],
                changed=changed, unchanged=sorted(files.keys()-set(changed)),
                bom_changed="assembly/bom.csv" in changed,
                assembly_changed="assembly/assembly.step" in changed,
                parts={k: dict(solid_changed=f"parts/{k}/model.step" in changed,
                               drawing_changed=f"drawings/{k}/drawing.svg" in changed)
                       for k in result["sheets"]})


def _produce(request, history=None, before=None):
    spec = _normalize(request)
    graph = spec["calculation"]
    history = [] if history is None else history
    prior = None
    if before is not None:
        prior = dict(graph, inputs=history[-1]), json.loads(before[1]["calculation/results.json"])
    calculation, math_files = _files(graph, history, prior)
    env = dict(calculation["nodes"], requirements=graph["requirements"], inputs=graph["inputs"])
    if "reviews" in calculation:
        for path in paths(spec["assembly"]):
            name = keys(path)[0]
            item = calculation["reviews"].get(name, env.get(name))
            if name not in ("requirements", "inputs") and item is not None:
                require(item["status"] in OK, "assembly depends on an unsuccessful node: "+name)
    assy = resolve(spec["assembly"], env)
    parts = assy.get("parts")
    sheets = spec["sheets"]
    require(type(parts) is dict and parts.keys() == sheets.keys() and 1 <= len(parts) <= 64,
            "each assembly part requires exactly one sheet")
    require(len(set(k.lower() for k in parts)) == len(parts), "part IDs must differ ignoring case")
    for key, sheet in sheets.items():
        identifier(key)
        require(not re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", key),
                "reserved directory name: "+key)
        fields(sheet, {"number", "revision", "title"}, {"notes"})
        require(type(sheet["number"]) is str, "expected a drawing number")
    require(len({s["number"].lower() for s in sheets.values()}) == len(parts), "duplicate drawing number")

    files = {"input.json": _json(spec)}

    def add(folder, rows):
        files.update({folder+"/"+k: v for k, v in rows.items()})

    add("calculation", math_files)
    if "integration" in graph:
        model_name = graph["integration"]["model"]
        model = env[model_name]
        require(model["status"] == "PASS" and all(encode(assy[k]) == encode(model[k]) for k in ("parts", "nodes")),
                "assembly parts and occurrences must match the reviewed model")
        sheets = {k: dict(s, revision=model["revision"]) if s["revision"] == "$"+model_name+".revision"
                  else s for k, s in sheets.items()}
        require(all(sheet["revision"] == model["revision"] for sheet in sheets.values()),
                "drawing revision differs from the reviewed model")
    assembly, assembly_files = _compile(assy)
    add("assembly", assembly_files)
    index = {}
    for key, definition in sorted(assy["parts"].items()):
        recipe = definition["solid"]
        try:
            objects, solid = _part(recipe)
            drawing, measured = _rebuild(dict(sheets[key], schema=1, solid=recipe))
        except Exception as exc:
            raise ValueError(f"part {key}: {exc}") from exc
        item = assembly["parts"][key]
        require(item["volume_mm3"] == solid["volume_mm3"], "assembly volume changed: "+key)
        require(all(abs((hi-lo)-size) < 1e-5 for lo, hi, size in
                    zip(item["bounds_mm"], item["bounds_mm"][3:], measured["size_mm"])),
                "sheet dimensions changed: "+key)
        add("parts/"+key, objects)
        add("drawings/"+key, drawing)
        index[key] = dict(number=sheets[key]["number"], revision=sheets[key]["revision"],
                          quantity=item["quantity"], instances=item["instances"],
                          volume_mm3=item["volume_mm3"], size_mm=measured["size_mm"],
                          solid_input_sha256=_digest(objects["input.json"]))
    issues = [dict(stage=stage, detail=issue) for stage, r in
              (("calculation", calculation), ("assembly", assembly)) for issue in r["issues"]]
    passed = calculation["status"] == assembly["status"] == "PASS"
    result = dict(schema=1, version=__version__, status="PASS" if passed else "FAIL", mode=graph["mode"],
                  issues=issues, engineering_release=False, continuous_check=False, native_status="NOT_RUN",
                  calculation_status=calculation["status"], assembly_status=assembly["status"],
                  requirements_sha256=_digest(_json(graph["requirements"])),
                  references=sorted(set(paths(spec["assembly"]))), sheets=index,
                  part_count=len(parts), instance_count=len(assy["nodes"]),
                  mass_kg=assembly["mass_kg"], dof=assembly["motion"]["dof"],
                  samples=len(assembly["motion"]["frames"]), order=assembly["collision"]["order"])
    if calculation["status"] in ("UNVERIFIED", "ERROR"):
        result["status"] = grade([calculation["status"], assembly["status"]])
    if "reviews" in calculation:
        result.update({k: calculation[k] for k in ("reviews", "host_status", "integration",
                                                    "continuous_reviews", "safety_release") if k in calculation})
        result["assembly_continuous_check"] = False
        result["exchange_links"] = _exchange(graph, calculation, env, files)
        result["path_links"] = _paths(graph, calculation, assembly, assy, env)
        grades = [calculation["status"], assembly["status"]]
        for stage in ("exchange_links", "path_links"):
            for name, link in result[stage].items():
                grades.append(link["status"])
                if link["status"] != "PASS":
                    issues.append(dict(stage=stage, detail=dict(id=name, **link)))
        result["status"] = grade(grades)
    if before is not None:
        result["revision"] = _impact(before, result, files, calculation)
    files["result.json"] = _json(result)
    files["manifest.json"] = _json(dict(schema=1, generator="design.v1", version=__version__,
                                        files={k: _digest(v) for k, v in files.items()}))
    result["manifest_sha256"] = _digest(files["manifest.json"])
    return result, files


def run(request, *, out=None, previous=None, expect_sha256=None):
    """Build every component in memory before opening a fresh output directory."""
    if out is not None:
        root = Path(out)
        if root.exists() or root.is_symlink() or root.is_junction():
            raise FileExistsError(f"choose a new directory: {root}")
    spec = _normalize(request)
    history, before = [], None
    if previous is not None:
        old, history, before = _replay(previous, expect_sha256)
        prior = dict(old, calculation=dict(old["calculation"], inputs=spec["calculation"]["inputs"]))
        require(_json(prior) == _json(spec), "only calculation.inputs can change in a design revision")
        history.append(old["calculation"]["inputs"])
    else:
        require(expect_sha256 is None, "a digest pin requires a previous directory")
    result, files = _produce(spec, history, before)
    if out is not None:
        _write(root, files)
    return result


def _replay(out, expect_sha256):
    root = Path(out)
    _regular(root, True)
    _regular(root/"input.json")
    _regular(root/"manifest.json")
    if expect_sha256 is not None:
        require(type(expect_sha256) is str and
                _digest(artifacts._read(root/"manifest.json", 1024*1024)) == expect_sha256.lower(),
                "design manifest digest mismatch")
    _regular(root/"calculation", True)
    _regular(root/"calculation/history.json")
    history = artifacts.decode(artifacts._read(root/"calculation/history.json", 16*1024*1024))
    require(type(history) is list and len(history) <= 32, "invalid design revision history")
    spec, before = read(root/"input.json"), None
    for i, inputs in enumerate(history):
        revision = dict(spec, calculation=dict(spec["calculation"], inputs=inputs))
        normalized = _normalize(revision)
        require(encode(normalized["calculation"]["inputs"]) == encode(inputs), "invalid historical inputs")
        before = _produce(normalized, history[:i], before)
    result, files = _produce(spec, history, before)
    contents = {}
    for name in files:
        for pos, item in enumerate(name.split("/")):
            contents.setdefault("/".join(name.split("/")[:pos]), set()).add(item)
    for folder, expected in sorted(contents.items()):
        path = root/folder
        _regular(path, True)
        require({p.name for p in path.iterdir()} == expected, "unexpected entries in "+str(path))
    for name, blob in files.items():
        path = root/name
        _regular(path)
        require(path.stat().st_size == len(blob) and path.read_bytes() == blob, "rebuild mismatch: "+name)
    return spec, history, (result, files)


def verify(out, *, expect_sha256=None):
    """Rebuild the entire input history and all nested manifests and drawings."""
    _, _, (result, _) = _replay(out, expect_sha256)
    return dict(result, verified=True)
