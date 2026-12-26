"""Recompute spatial motion before sizing any drive or exporting a load history."""
from hashlib import sha256
import json

import numpy as np

from .. import spatial, __version__
from .balance import equilibrium
from .drives import select
from .model import guard, ordered, validate, UNITS
from .motion import derivatives, resolve, Unresolved


def _digest(req):
    raw = json.dumps(req, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode("utf-8")).hexdigest()


def _solve(req):
    guard(req)
    motion = spatial.solve(req["motion"])
    validate(req)
    digest = _digest(req)
    report = dict(schema=1, version=__version__, input_sha256=digest, units=UNITS.copy(),
                  frame="world", status="UNVERIFIED", native_status="NOT_RUN",
                  safety_release=False, engineering_release=False, continuous_check=False,
                  motion=motion, frames=[], loads=[], drives={}, diagnostics=[], limitations=[
                      "Inverse dynamics on sampled poses. No between-sample peak guarantee.",
                      "Independent rates use local three-point quadratics, including at endpoints.",
                      "Rigid links, ideal joints and bilateral closures. No impact or compliance.",
                      "Shaft inertias affect drive sizing only, not rigid-body interface loads.",
                      "Constant efficiencies and sampled RMS. No thermal, brake or safety release.",
                  ])
    frames = motion["frames"]
    if motion["status"] != "SOLVED":
        report["status"] = motion["status"]
        report["diagnostics"].append(dict(reason="motion", details=motion["diagnostics"]))
        return report
    if (motion["input_sha256"] != _digest(req["motion"]) or
            len(frames) != len(req["motion"]["frames"]) or
            any(f["status"] != "SOLVED" for f in frames)):
        report["diagnostics"].append(dict(reason="incomplete_motion"))
        return report
    joints = ordered(req["motion"]["joints"])
    moving = [j for j in joints if j["type"] != "fixed"]
    columns = {j["id"]: i for i, j in enumerate(moving)}
    ids = [k for k in columns if req["axes"][k]["candidates"]]
    active = [columns[k] for k in ids]
    passive = [i for i in columns.values() if i not in active]
    records = []
    previous_sign = None
    for i, frame in enumerate(frames):
        if frame["redundancy"]:
            report["diagnostics"].append(dict(reason="motion_redundancy", index=i,
                                               redundancy=frame["redundancy"]))
            return report
        velocity, acceleration = derivatives(frames, i, ids)
        try:
            state = resolve(joints, req["motion"], frame, columns, active, passive,
                            velocity, acceleration)
            sign = state[-1]["determinant_sign"]
            if previous_sign is not None and previous_sign != sign:
                raise Unresolved("passive_branch_change")
            previous_sign = sign
            result, loads = equilibrium(req, joints, i, columns, passive, state, digest)
            report["frames"].append(result)
            if not result["balance"]["passed"]:
                raise Unresolved("balance_residual")
        except Unresolved as exc:
            report["diagnostics"].append(dict(index=i, time_s=frame["time_s"], **exc.details))
            return report
        records.extend(loads)
        for j in moving:
            speed = abs(result["axes"][j["id"]]["speed"])
            if "max_speed" in j and speed > j["max_speed"]:
                report["diagnostics"].append(dict(reason="differentiated_speed", index=i,
                                                  joint=j["id"], actual=speed, limit=j["max_speed"]))
    report["loads"] = records
    report["drives"] = select(req["axes"], report["frames"])
    for name, choices in report["drives"].items():
        if choices["selected"] is None:
            report["diagnostics"].append(dict(reason="no_drive", joint=name))
    report["status"] = "FAIL" if report["diagnostics"] else "SOLVED"
    return report


def solve_request(request):
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise", under="ignore"):
            result = _solve(request)
            json.dumps(result, allow_nan=False)
            return result
    except (ArithmeticError, np.linalg.LinAlgError) as exc:
        raise ValueError("multibody request exceeds supported numerical range") from exc
