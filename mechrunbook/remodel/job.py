"""Apply an ordered, all-or-nothing change and rebind references on each rebuild."""
import math

from .brep import ANG, EPS, close, dot, export, inside, k, overlap, plus, read_solids, rnd, sub, xyz
from .edit import change, offset
from .recognize import Body
from .replace import substitute
from .spec import Refusal, check


def occurrences(data):
    # A sorted geometric inventory, never a product label or transfer index.
    return sorted((Body(s) for s in read_solids(data)), key=lambda b: b.ref)


def _pick(bodies, initial, sel):
    if "ref" in sel:
        matches = [i for i, b in enumerate(bodies) if sel["ref"] in (b.ref, initial[i].ref)]
    else:
        p = sel["contains_mm"]
        matches = [i for i, b in enumerate(bodies) if inside(b.shape, p)]
    check(len(matches) == 1, "AMBIGUOUS_BODY" if matches else "MISSING_BODY",
          requested=sel, matches=len(matches))
    return matches[0]


def _check_contacts(changed, bodies, index):
    tests = []
    for j, other in enumerate(bodies):
        if index == j:
            continue
        if any(changed.box[a] > other.box[a+3]+EPS or other.box[a] > changed.box[a+3]+EPS
               for a in range(3)):
            continue
        v = overlap(changed.shape, other.shape)
        check(v <= 1e-5, "ASSEMBLY_INTERFERENCE", other=other.ref, common_mm3=rnd(v))
        tests.append(dict(other=other.ref, common_mm3=rnd(v)))
    return dict(other_occurrences=len(bodies)-1, exact_checks=tests)


def _mapped(feature, other, links, point=None, origin=None):
    if feature in links:
        return links[feature], {}
    peers = []
    plane = feature.kind == "plane"
    for f in other.features:
        if (f.kind != feature.kind or f.opening != feature.opening
                or abs(f.width-feature.width) > EPS or abs(f.length-feature.length) > EPS):
            continue
        common = feature.shared_extent(f)
        minimum = EPS**2 if plane else EPS
        # A sequence of pairwise overlaps must not silently walk a reference
        # away from the source area. A declared correspondence resets the anchor.
        if (common > minimum and (point is None or f.at(point))
                and (origin is None or origin is feature or origin.shared_extent(f) > minimum)):
            peers.append((f, {"common_area_mm2" if plane else "common_axis_mm": rnd(common)}))
    check(len(peers) == 1, "LOST_REFERENCE", previous=feature.ref, kind=feature.kind)
    return peers[0]


def _move_pick(feature, new, point, op, evidence):
    """Carry a material pick only along an explicitly declared change."""
    if point is None:
        return None
    if op["op"] == "offset":
        point = plus(point, feature.axis, op["distance_mm"])
    elif op["op"] == "replace":
        # A datum names one feature, yet several independent picks may
        # reference that feature. Only the named pick may use a new location.
        if not new.at(point):
            role = next(r["role"] for r in evidence["repaired_datums"]
                        if r["previous"] == feature.ref and r["restored"] == new.ref)
            original = op["datums"][role].get("at_mm")
            local = op["replacement_datums"][role].get("at_mm")
            if original is not None and local is not None and math.dist(point, original) <= EPS:
                point = [dot(row[:3], local)+row[3] for row in evidence["placement_3x4"]]
    elif new.kind != "plane":
        fraction = dot(sub(point, feature.center), feature.axis)/feature.depth
        point = plus(new.center, new.axis, fraction*new.depth)
    check(new.at(point), "LOST_REFERENCE", previous=feature.ref, kind=feature.kind)
    return point


def _carry_selectors(before, after, links, future):
    """Revalidate any earlier fingerprint a later edit may reuse."""
    requested = set()
    for op in future:
        selectors = [op.get("feature", {}), *op.get("holes", []), *op.get("datums", {}).values()]
        requested.update(s["ref"] for s in selectors if "ref" in s)
    for ref in sorted(requested):
        if ref in before.aliases:
            feature = before.aliases[ref]
        else:
            candidates = [f for f in before.features if f.ref == ref]
            if not candidates:
                continue
            feature = candidates[0] if len(candidates) == 1 else None
        after.aliases[ref] = None
        if feature is not None:
            try:
                origin = before.alias_origins.get(ref, feature)
                new = _mapped(feature, after, links, origin=origin)[0]
                after.aliases[ref] = new
                after.alias_origins[ref] = new if feature in links else origin
            except Refusal as failure:
                if failure.issue["code"] != "LOST_REFERENCE":
                    raise


def _diff(a, b):
    both = overlap(a.shape, b.shape)
    check(both <= min(a.volume, b.volume) + max(1e-5, min(a.volume, b.volume)*2e-8),
          "DIFFERENCE_UNCERTAIN")
    added, removed = max(0, b.volume-both), max(0, a.volume-both)
    check(added+removed > 1e-5, "NO_GEOMETRY_CHANGE")
    return dict(before_mm3=rnd(a.volume), after_mm3=rnd(b.volume), common_mm3=rnd(both),
                added_mm3=rnd(added), removed_mm3=rnd(removed), net_mm3=rnd(b.volume-a.volume))


def _equivalent(a, b):
    if (a.kind != b.kind or a.opening != b.opening or math.dist(a.axis, b.axis) > ANG
            or math.dist(a.center, b.center) > EPS or abs(a.width-b.width) > EPS
            or abs(a.length-b.length) > EPS or abs(a.depth-b.depth) > EPS
            or not close(a.area, b.area)):
        return False
    return not a.direction or math.dist(a.direction, b.direction) <= ANG


def _readback(bodies, data, changed, references):
    restored = occurrences(data)
    check(len(restored) == len(bodies), "STEP_OCCURRENCE_COUNT")
    evidence, measured, mapped = [], [], {}
    for i, prior in enumerate(bodies):
        possible = [b for b in restored if math.dist(b.box, prior.box) <= EPS
                    and math.dist(b.center, prior.center) <= EPS and close(b.volume, prior.volume)]
        matches = []
        for candidate in possible:
            common = overlap(candidate.shape, prior.shape)
            if close(common, prior.volume) and close(common, candidate.volume):
                matches.append((candidate, common))
        check(len(matches) == 1, "STEP_PLACEMENT_MISMATCH", expected=prior.ref, matches=len(matches))
        now, common = matches[0]
        restored.remove(now)
        measured.append(now)
        check(len(now.features) == len(prior.features), "STEP_FEATURE_COUNT", expected=prior.ref)
        for f in prior.features:
            peers = [g for g in now.features if _equivalent(f, g)]
            check(len(peers) == 1, "STEP_FEATURE_MISMATCH", expected=f.ref)
            mapped[f] = peers[0]
        evidence.append(dict(before_export=prior.ref, after_import=now.ref, edited=i in changed,
                             matched_features=len(prior.features), intersection_mm3=rnd(common),
                             symmetric_difference_mm3=rnd(max(0, prior.volume+now.volume-2*common))))
    for i in sorted(changed):
        _check_contacts(measured[i], measured, i)
    rebound = []
    for key, (i, f, point) in sorted(references.items()):
        final = mapped[f]
        check(f.shared_extent(final) > (EPS**2 if f.kind == "plane" else EPS)
              and (point is None or final.at(point)), "LOST_REFERENCE", previous=f.ref, kind=f.kind)
        rebound.append(dict(id=key, body=measured[i].ref, feature=final.row(),
                            pick_mm=xyz(point) if point is not None else None))
    return dict(occurrences=evidence, references=rebound, bodies=[b.row() for b in measured])


def run(request, assets):
    baseline = occurrences(assets[request["source"]["sha256"]])
    bodies, history, references, changed = baseline[:], [], {}, set()
    origins = {}
    record = dict(ocp=k.OCP.__version__, source_bodies=[b.row() for b in baseline], history=history,
                  input_references=[], issues=[], occurrences=len(bodies),
                  limitations=["Analytic planar, circular and capsule features only",
                               "STEP exported as world-space solid occurrences without native history, "
                               "hierarchy or constraints", "Nominal static overlap checks for edited occurrences"])
    stage = "references"
    try:
        for anchor in request.get("references", []):
            i = _pick(bodies, baseline, anchor["body"])
            f = bodies[i].select(anchor["feature"])
            references[anchor["id"]] = (i, f, anchor["feature"].get("at_mm"))
            origins[anchor["id"]] = f
            record["input_references"].append(dict(id=anchor["id"], body=bodies[i].ref, feature=f.row()))
        for sequence, op in enumerate(request["operations"], 1):
            stage = "operations/" + str(sequence)
            i = _pick(bodies, baseline, op["body"])
            before = bodies[i]
            if op["op"] == "replace":
                replacement = occurrences(assets[op["part"]["sha256"]])
                check(len(replacement) == 1, "REPLACEMENT_NOT_ONE_BODY")
                after, links, evidence = substitute(before, replacement[0], op)
            elif op["op"] == "offset":
                after, links, evidence = offset(before, op)
            else:
                after, links, evidence = change(before, op)
            difference = _diff(before, after)
            contacts = _check_contacts(after, bodies, i)
            _carry_selectors(before, after, links, request["operations"][sequence:])
            repairs = []
            for key, (idx, feature, point) in sorted(references.items()):
                if idx == i:
                    new, extent = _mapped(feature, after, links, point, origins[key])
                    if feature in links:
                        point = _move_pick(feature, new, point, op, evidence)
                        origins[key] = new
                    references[key] = (idx, new, point)
                    repairs.append(dict(id=key, before=feature.ref, after=new.ref,
                                        pick_mm=xyz(point) if point is not None else None, **extent,
                                        method="declared_change" if feature in links else "geometric_rebind"))
            history.append(dict(sequence=sequence, op=op["op"], original_occurrence=baseline[i].ref,
                                previous=before.ref, rebuilt=after.ref, geometry=evidence, difference=difference,
                                contacts=contacts, reference_repairs=repairs))
            bodies[i] = after
            changed.add(i)
        stage = "readback"
        data = export([b.shape for b in bodies])
        record.update(readback=_readback(bodies, data, changed, references),
                      edited_occurrences=len(changed), unchanged_occurrences=len(bodies)-len(changed))
        return dict(record, status="OK"), data
    except Refusal as refusal:
        record["issues"].append(dict(refusal.issue, stage=stage))
    except (ValueError, RuntimeError, ArithmeticError):
        # Never publish a partial assembly when the kernel cannot close or
        # certify a proposed edit. No volatile native exception text in evidence.
        record["issues"].append(dict(code="GEOMETRY_NOT_CERTIFIED", stage=stage))
    return dict(record, status="FAIL"), None
