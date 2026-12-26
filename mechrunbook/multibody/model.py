"""Strict SI input checks for the physical model and candidate ratings."""
from fractions import Fraction

import numpy as np


UNITS = dict(length="m", angle="rad", time="s", mass="kg", force="N", moment="N*m",
             inertia="kg*m^2")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _fields(data, keys, name):
    require(type(data) is dict and data.keys() == set(keys), f"invalid fields in {name}")


def _number(x, name, lo=0, hi=1e12):
    require(type(x) in (float, int) and lo <= x <= hi, f"{name} outside [{lo}, {hi}]")


def _vec3(v, name):
    require(type(v) is list and len(v) == 3, f"expected 3-vector {name}")
    for x in v:
        _number(x, name, -1e12, 1e12)


def _rows(rows, name):
    require(type(rows) is list, f"expected list for {name}")
    seen = set()
    for row in rows:
        require(type(row) is dict, f"expected object in {name}")
        key = row.get("id")
        require(type(key) is str and key.isprintable() and 1 <= len(key) <= 128
                and key == key.strip() and key not in seen, f"invalid or repeated id in {name}")
        seen.add(key)
    return rows


def guard(req):
    _fields(req, ("schema", "units", "motion", "bodies", "gravity_m_s2", "external", "axes"),
            "multibody")
    require(type(req["schema"]) is int and req["schema"] == 1, "expected schema 1")
    require(type(req["units"]) is dict and req["units"] == UNITS, "expected SI units")
    _vec3(req["gravity_m_s2"], "gravity_m_s2")
    motion = req["motion"]
    require(type(motion) is dict, "expected spatial request")
    frames, joints = motion.get("frames"), motion.get("joints")
    require(type(frames) is list and 3 <= len(frames) <= 4096, "expected 3..4096 motion frames")
    require(type(joints) is list and 1 <= len(joints) <= 64 and
            len(frames)*len(joints) <= 40000, "body or total frame budget exceeded")


def _body(body):
    _fields(body, ("mass_kg", "com_m", "inertia_kg_m2"), "body")
    _number(body["mass_kg"], "mass_kg", 1e-9)
    _vec3(body["com_m"], "com_m")
    tensor = body["inertia_kg_m2"]
    require(type(tensor) is list and len(tensor) == 3, "expected 3x3 inertia tensor")
    for row in tensor:
        _vec3(row, "inertia_kg_m2 row")
    inertia = np.asarray(tensor, dtype=float)
    require(np.array_equal(inertia, inertia.T), "inertia must be symmetric about COM")
    a, b, c = np.linalg.eigvalsh(inertia)
    require(a > max(1e-18, 1e-12*c) and c <= a+b+1e-12*c,
            "invalid inertia, check positive principal values and triangle inequality")


def _candidate(candidate, kind):
    common = ("id", "ratio", "efficiency", "motor_inertia_kg_m2", "gear_input_inertia_kg_m2",
              "motor", "reducer")
    screw = ("lead_m_per_rev", "screw_efficiency", "screw_inertia_kg_m2") if kind == "P" else ()
    _fields(candidate, common + screw, "candidate")
    _number(candidate["ratio"], "ratio", 1e-6, 1e6)
    _number(candidate["efficiency"], "efficiency", 1e-6, 1)
    _number(candidate["motor_inertia_kg_m2"], "motor inertia", 1e-15)
    _number(candidate["gear_input_inertia_kg_m2"], "gear input inertia")
    if screw:
        _number(candidate["lead_m_per_rev"], "screw lead", 1e-9, 1e6)
        _number(candidate["screw_efficiency"], "screw efficiency", 1e-6, 1)
        _number(candidate["screw_inertia_kg_m2"], "screw inertia")
    common_limits = ("continuous_Nm", "peak_Nm", "hold_Nm", "max_rad_s")
    for name in ("motor", "reducer"):
        ratings = candidate[name]
        extra = ("max_inertia_ratio",) if name == "motor" else ()
        _fields(ratings, common_limits + extra, name)
        for key, value in ratings.items():
            _number(value, key, 0 if key == "hold_Nm" else 1e-12)
        require(ratings["peak_Nm"] >= max(ratings["continuous_Nm"], ratings["hold_Nm"]),
                f"inconsistent {name} ratings")


def validate(req):
    """Called after spatial validation, including the joints, closures and times."""
    motion = req["motion"]
    joints = motion["joints"]
    frames = motion["frames"]
    count = len(frames)
    times = [Fraction(str(frame["time_s"])) for frame in frames]
    require(all(b-a >= Fraction(1, 10**6) for a, b in zip(times, times[1:])),
            "time increments must be at least 1e-6 s")
    closures = motion.get("constraints", [])
    require(not {j["id"] for j in joints}.intersection(c["id"] for c in closures),
            "joint and closure interface ids overlap")
    _fields(req["bodies"], (j["child"] for j in joints), "bodies")
    for body in req["bodies"].values():
        _body(body)
    moving = [j for j in joints if j["type"] != "fixed"]
    _fields(req["axes"], (j["id"] for j in moving), "axes")
    external = _rows(req["external"], "external")
    budget = len(external)
    for j in moving:
        axis = req["axes"][j["id"]]
        _fields(axis, ("coulomb", "viscous", "candidates"), "axis")
        for key in ("coulomb", "viscous"):
            _number(axis[key], key)
        candidates = _rows(axis["candidates"], "candidates")
        budget += len(candidates)
        for candidate in candidates:
            _candidate(candidate, j["type"])
    require(count*budget <= 50000, "total external or drive history budget exceeded")
    for load in external:
        _fields(load, ("id", "body", "frame", "point_body_m", "force_N", "moment_Nm"), "load")
        require(type(load["body"]) is str and load["body"] in req["bodies"],
                "unknown external load body")
        require(load["frame"] in ("world", "body"), "unknown external vector frame")
        _vec3(load["point_body_m"], "point_body_m")
        for key in ("force_N", "moment_Nm"):
            v = load[key]
            if type(v) is list and v and type(v[0]) is list:
                require(len(v) == count, "expected one external vector per frame")
                for sample in v:
                    _vec3(sample, key)
            else:
                _vec3(v, key)


def ordered(joints):
    """Topological order of the validated tree, retaining sibling input order."""
    pending = list(joints)
    order = []
    placed = {"world"}
    while pending:
        ready = [j for j in pending if j["parent"] in placed]
        require(ready, "disconnected joint tree")
        pending = [j for j in pending if j["parent"] not in placed]
        placed.update(j["child"] for j in ready)
        order.extend(ready)
    return order
