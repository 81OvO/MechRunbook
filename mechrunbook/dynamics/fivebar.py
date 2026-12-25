"""Bind the original mechanism request to a load, obstacle and probe review."""
from ..synthesis import fivebar as synthesize
from ..synthesis.path import Stop
from . import clearance, motion, probe
from .inputs import validate


def fivebar(request):
    """Recompute a single mechanism, then run all independent downstream checks."""
    spec = validate(request)
    upstream = synthesize(spec["synthesis"])
    if len(upstream["candidates"]) != 1:
        raise ValueError("select one geometry and elbow pair before dynamics")
    result = dict(schema=1, model="fivebar", mode=spec["mode"], inputs=spec, synthesis=upstream,
                  status=upstream["status"], screening_status=upstream["screening_status"],
                  engineering_release=False, failed=[], unresolved=[],
                  unchecked=["self_collision","3D","transient_elasticity","safety","manufacture","hardware"])
    row = upstream["candidates"][0]
    if row["status"] != "PASS":
        result["failed" if row["status"] == "FAIL" else "unresolved"].append("synthesis")
        return dict(result,stop="synthesis")

    try:
        strokes,force,dynamic = motion.evaluate(spec,row)
        gaps = clearance.check(strokes,spec["clearance"])
    except Stop as exc:
        issue = "failed" if exc.status == "FAIL" else "unresolved"
        result[issue].append(exc.reason)
        return dict(result,status=exc.status,screening_status=exc.status,stop="kinematics",location=exc.where)
    if force > 1e6:
        probe.solve(spec["probe"],0)  # Validate the beam even outside the solver's load range.
        beam = dict(status="UNVERIFIED",force_N=force,meshes=[],unresolved=["load_range"],
                    deflection_mm=None,stress_MPa=None,engineering_release=False)
    else:
        beam = probe.solve(spec["probe"],force)
    result.update(dynamic,clearance=gaps,probe=beam)
    checks = {"clearance":gaps,"probe":beam, **{f"drive_{i}":d for i,d in enumerate(dynamic["drives"])}}
    failed = [k for k,v in checks.items() if v["status"] == "FAIL"]
    unresolved = [k for k,v in checks.items() if v["status"] == "UNVERIFIED"]
    screening = "FAIL" if failed else ("UNVERIFIED" if unresolved else "PASS")
    status = screening
    if screening == "PASS" and (upstream["status"] != "PASS" or spec["basis"] == "assumed"):
        status = "UNVERIFIED"
    return dict(result,status=status,screening_status=screening,failed=failed,unresolved=unresolved)
