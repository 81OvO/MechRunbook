"""Planar kinematics. Motion acts only on the crank. A distance constraint
represents the rigid pin-ended rod, with its spin and inertia eliminated.
"""
from math import sqrt, tau

from .. import api
from ..mechanisms.common import resolution
from ..sw.validation import fields, number, require

SLIDER = {"id": "slider", "mechanism": "slider_crank", "steps": 360, "period_s": 2,
          "parameters": {"crank": [25, "mm"], "rod": [100, "mm"]}}
ROCKER = {"id": "rocker", "mechanism": "four_bar", "steps": 360, "period_s": 1.5,
          "parameters": {"ground": [100, "mm"], "crank": [20, "mm"],
                         "coupler": [85, "mm"], "rocker": [70, "mm"]}}


def parameters(case):
    fields(case, "id", "mechanism", "steps", "period_s", "parameters")
    period = number(case["period_s"], "period_s", 0.001, 86400)
    source = {k: v for k, v in case.items() if k != "period_s"}
    _, _, p = api._jobs({"schema": 1, "cases": [source]}, api.DEFAULTS)[0]
    require("bias" not in case["parameters"], "Adams accepts only physical lengths")
    p.pop("bias", None)
    guard = resolution(p.values())
    if "rod" in p:
        require(p["rod"] - p["crank"] > guard, "rod must exceed crank, away from toggle")
    else:
        d, a, b, c = (p[k] for k in ("ground", "crank", "coupler", "rocker"))
        require(min(d - a - abs(b - c), b + c - d - a) > guard,
                "four-bar requires full rotation without toggle")
    return p, period


def decks(case):
    p, period = parameters(case)
    r = p["crank"]
    # A is marker 21, B is 31. The guide's local z axis points along global x.
    if "rod" in p:
        length = p["rod"]
        origin = r + length
        x = y = 0.0
        joint = "TRANSLATIONAL"
        orientation = ", REULER=90D,90D,0D"
        x_request = "DX(103,31)"
    else:
        length = p["coupler"]
        origin, rocker = p["ground"], p["rocker"]
        # Upper initial assembly only. The solver finds all subsequent positions.
        s = origin - r
        x = ((length - rocker) * (length + rocker) - s * s) / (2 * s)
        y = sqrt((rocker - x) * (rocker + x))
        joint = "REVOLUTE"
        orientation = ""
        x_request = "DX(31,103)"
    title = "mr_" + api.digest(case)[:16]
    adm = f"""Adams View model name: {title}
UNITS/FORCE=NEWTON,MASS=KILOGRAM,LENGTH=MILLIMETER,TIME=SECOND
PART/1, GROUND
PART/2, QG=0,0,0, MASS=1, CM=2, IP=100,100,100
MARKER/2, PART=2
MARKER/102, PART=1, QP=0,0,0
MARKER/21, PART=2, QP={r},0,0
JOINT/2, REVOLUTE, I=2, J=102
MOTION/1, JOINT=2, ROTATIONAL, FUNCTION={tau/period}*TIME
PART/3, QG={origin},0,0, MASS=1, CM=3, IP=100,100,100
MARKER/3, PART=3
MARKER/103, PART=1, QP={origin},0,0{orientation}
MARKER/203, PART=3{orientation}
JOINT/3, {joint}, I=203, J=103
MARKER/31, PART=3, QP={x},{y},0
GCON/1, FUNCTION=DM(31,21)-{length}
REQUEST/1, F2=DX(21), F3=DY(21), F4={x_request}, F6=DY(31), F7=DX(31,21), F8=DY(31,21)
KINEMATICS/ERROR=1E-9,AERROR=1E-9
OUTPUT/REQSAVE
END
"""
    acf = f"model.adm\nmodel\nSIMULATE/KINEMATICS,END={period},STEPS={case['steps']}\nSTOP\n"
    return {"model.adm": adm.encode("ascii"), "model.acf": acf.encode("ascii")}
