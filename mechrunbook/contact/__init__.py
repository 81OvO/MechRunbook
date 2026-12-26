"""Continuous nominal solid clearance, configuration domains and service routes."""
from .. import __version__
from ..api import digest
from .model import Model
from .proof import Proof
from .route import search

__all__ = ["review"]


def _run(model, proof):
    switches, failure = model.preflight()
    result = dict(switches=switches, verified_segments=0, segments=[], contact_measurements=[])
    if failure:
        return dict(result, **failure)
    for task in model.touches:
        entry = proof.touch(*task)
        result["contact_measurements"].append(entry)
        if entry["status"] != "PASS":
            key = "witness" if entry["status"] == "FAIL" else "unresolved"
            return dict(result, status=entry["status"], reason=entry["reason"], **{key: entry})
    domain = model.mode == "domain"
    if domain:
        low, high = zip(*(j.limits for j in model.joints))
    for i, state in enumerate(model.states):
        if not domain:
            low, high = model.path[i:i+2]
        row = dict(segment=i, state=state)
        if model.mode == "route":
            check = search(proof, state, low, high)
        else:
            check = proof.cover(state, low, high)
            if not domain:
                t, u = model.times[i:i+2]
                row["time_s"] = [t, u]
                for key in ("witness", "unresolved", "earlier_unresolved"):
                    if check.get(key):
                        entry = check[key]
                        entry["time_interval_s"] = [t + f*(u-t) for f in entry["interval"]]
                        if "fraction" in entry:
                            entry["time_s"] = t + entry["fraction"]*(u-t)
        if check["status"] != "PASS":
            return dict(result, **row, **check)
        result["segments"].append(dict(row, **check))
        result["verified_segments"] += 1
    return dict(result, status="PASS", reason="route_found" if model.mode == "route" else "covered")


def review(data):
    """Check every listed body pair, using optional Open CASCADE, without CAD or file I/O."""
    m = Model(data)
    import OCP
    proof = Proof(m)
    result = _run(m, proof)
    if m.mode == "route":
        result.update(operation=m.operation, route_scope="adjacent grid coordinates, one axis per edge")
    return dict(result, schema=1, version=__version__, ocp=OCP.__version__, mode=m.mode,
                revision=m.revision, world_frame=m.world, input_sha256=digest(data),
                body_metrics=[g.info for g in m.geometries.values()],
                joint_order=[j.key for j in m.joints], joint_units=[j.unit for j in m.joints],
                pairs_per_state=len(m.pairs), states=m.states, clearance_mm=m.clearance,
                budget=m.budget, stats=proof.stats, envelope_cleared_example=proof.example,
                seat_example=proof.seat_example, continuous_coverage=result["status"] == "PASS",
                native_status="NOT_RUN", engineering_release=False, safety_release=False)

