"""Sequential removal through continuous, axis-aligned swept envelopes."""
import math

from ..verification.inputs import rational as q
from .performance import order


def _compare(moving, start, fixed, axis, shift, clearance):
    distances = [max(moving[i]-fixed[i+3], fixed[i]-moving[i+3]) for i in range(3)]
    square = sum(max(d,0)**2 for d in distances)
    # Accept initial face contact only when the two boxes immediately part.
    separating = (start[axis] == fixed[axis+3] if shift > 0
                  else start[axis+3] == fixed[axis])
    if max(distances) < 0:
        reason = "INTERSECTION"
    elif square < clearance**2:
        reason = "CLEARANCE"
    elif max(distances) == 0 and not separating:
        reason = "CONTACT"
    else:
        reason = None
    return reason, math.sqrt(square)


def _sequence(key, job, modules, boxes, fixed, fail):
    steps, removed = [], set()
    isolated = set(job["isolated"])
    target = job["target"]
    ends_at_target = job["steps"][-1]["module"] == target
    if not ends_at_target:
        fail("SERVICE_TARGET", key)
    for index, step in enumerate(job["steps"]):
        name = step["module"]
        module = modules[name]
        missing = sorted(set(module["hazards"])-isolated)
        earlier = sorted(set(module["remove_after"])-removed)
        reasons = []
        if name in removed:
            reasons.append("REPEATED_REMOVAL")
        if missing:
            reasons.append("ISOLATION")
        if earlier:
            reasons.append("REMOVAL_ORDER")
        axis, shift = next((i,q(v)) for i,v in enumerate(step["shift_mm"]) if v)
        start = boxes[name]
        margin = abs(shift)-(start[axis+3]-start[axis])
        if margin < 0:
            reasons.append("SHORT_EXTRACTION")
        swept = start.copy()
        swept[axis if shift < 0 else axis+3] += shift
        clearance = q(step["clearance_mm"])
        scans = []
        for prefix, group in (("module", boxes), ("obstacle", fixed)):
            for other, box in group.items():
                if prefix == "module" and (other == name or other in removed):
                    continue
                reason, distance = _compare(swept, start, box, axis, shift, clearance)
                scans.append(dict(kind=prefix, id=other, distance_mm=distance, issue=reason))
        if any(row["issue"] for row in scans):
            reasons.append("SERVICE_SPACE")
        for issue in reasons:
            fail(issue, key, step=index, module=name)
        if not reasons:
            removed.add(name)
        steps.append(dict(module=name, status="FAIL" if reasons else "PASS", issues=reasons,
                          missing_isolation=missing, pending_removals=earlier,
                          swept_mm=list(map(float,swept)), travel_margin_mm=float(margin),
                          checks=scans))
    passed = ends_at_target and all(s["status"] == "PASS" for s in steps)
    return dict(target=target, status="PASS" if passed else "FAIL", steps=steps)


def inspect(spec, modules, fail):
    boxes = {k:list(map(q,v["box_mm"])) for k,v in modules.items()}
    fixed = {k:list(map(q,v)) for k,v in spec["obstacles"].items()}
    deps = {k:v["remove_after"] for k,v in modules.items()}
    for name, parents in deps.items():
        missing = sorted(set(parents)-modules.keys())
        if missing:
            fail("UNKNOWN_REMOVAL", name, unknown=missing)
    removal_order = order({k:[p for p in v if p in modules] for k,v in deps.items()})
    if len(removal_order) < len(modules):
        fail("REMOVAL_CYCLE", "modules", blocked=sorted(modules.keys()-set(removal_order)))
    cases = {k:_sequence(k, job, modules, boxes, fixed, fail) for k,job in spec["service"].items()}
    covered = {step["module"] for job in cases.values() for step in job["steps"]}
    return dict(service=cases, untested_removals=sorted(modules.keys()-covered))
