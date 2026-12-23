"""Plan a single hand-drivable, fixed-axis mechanism. No model or CAD session is touched."""
from collections import deque
from copy import deepcopy
from fractions import Fraction
from math import hypot, isfinite

from ..api import digest
from .validation import fields, identifier, require


def _scalar(value, label):
    require(type(value) in (float, int), f"{label} must be numeric")
    try:
        valid = isfinite(value)
    except OverflowError:
        valid = False
    require(valid, f"{label} must be finite")
    # Use the decimal spelling for exact transmission and stroke boundary checks.
    return Fraction(str(value))


def _float(value, label):
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError(f"{label} outside numeric range") from exc
    require(isfinite(result) and (result or not value), f"{label} outside numeric range")
    return result


def _bounds(pair, label):
    require(type(pair) is list and len(pair) == 2, f"{label} requires [minimum, maximum]")
    lo, hi = (_scalar(v, label) for v in pair)
    require(lo < hi and lo <= 0 <= hi, f"{label} must include zero and allow motion")
    return lo, hi


def _axis(values):
    require(type(values) is list and len(values) == 3, "axis requires three world coordinates")
    for v in values:
        _scalar(v, "axis")
    require(abs(hypot(*values) - 1) <= 1e-9, "axis must be a unit direction")


def _parts(items, base, driver):
    """Sort the rooted attachment tree. Each non-input has one incoming edge."""
    require(type(items) is list and 1 <= len(items) <= 256, "expected 1 to 256 parts")
    nodes, children, names = {}, {}, {base.casefold()}
    for p in items:
        require(type(p) is dict, "part must be an object")
        key = identifier(p.get("id"))
        require(key.casefold() not in names, "duplicate component or base id")
        names.add(key.casefold())
        nodes[key] = p
        kind = p.get("kind")
        if key == driver:
            fields(p, "id", "kind", "axis")
            require(kind == "revolute", "input must be one free revolute joint")
        else:
            if kind == "revolute":
                fields(p, "id", "kind", "axis", "parent", "ratio")
                require(_scalar(p["ratio"], "ratio") != 0, "gear ratio cannot be zero")
            elif kind in ("prismatic", "screw"):
                field = "lead_mm_per_rev" if kind == "screw" else "pitch_mm_per_rev"
                fields(p, "id", "kind", "axis", "parent", field, "limits_mm")
                require(_scalar(p[field], field) != 0, "travel per revolution cannot be zero")
                _bounds(p["limits_mm"], "limits_mm")
            else:
                require(kind == "rigid", "expected revolute, prismatic, screw or rigid")
                fields(p, "id", "kind", "parent")
            parent = identifier(p["parent"])
            children.setdefault(parent, []).append(key)
        if kind != "rigid":
            _axis(p["axis"])
    require(driver in nodes, "input must identify a part")
    for parent, group in children.items():
        require(parent == base or parent in nodes, f"unknown parent {parent}")
        for child in group:
            p = nodes[child]
            if p["kind"] != "rigid":
                require(parent != base and nodes[parent]["kind"] == "revolute",
                        "transmission parent must rotate")
            if p["kind"] == "prismatic":
                dot = sum(x*y for x, y in zip(nodes[parent]["axis"], p["axis"]))
                require(abs(dot) <= 1e-9, "rack travel must be perpendicular to pinion axis")
            elif p["kind"] == "screw":
                require(hypot(*(a-b for a,b in zip(nodes[parent]["axis"], p["axis"]))) <= 1e-9,
                        "nut travel axis must match the screw direction, sign the lead for reverse travel")
    order = []
    remaining = deque([driver, *children.get(base, [])])
    while remaining:
        key = remaining.popleft()
        order.append(nodes[key])
        remaining.extend(children.get(key, []))
    require(len(order) == len(nodes), "disconnected components or cyclic constraints")
    return order


def _mechanism(order, req, travel, angle_tol, length_tol):
    base, driver = req["base"], req["input"]
    mates = [{"kind": "fixed", "part": base}]
    exact, rates = {}, {}
    for p in order:
        key, kind = p["id"], p["kind"]
        parent = p.get("parent")
        if kind == "rigid":
            mates.append(dict(kind="rigid", part=key, parent=parent))
            continue
        support = "prismatic" if kind == "screw" else kind
        mates.append(dict(kind=support, part=key, parent=base, axis=p["axis"].copy()))
        tolerance = angle_tol
        if key == driver:
            rate = Fraction(1)
            mates.append(dict(kind="limit_angle", part=key, parent=base,
                              limits_deg=req["travel_deg"].copy()))
        elif kind == "revolute":
            rate = exact[parent] * _scalar(p["ratio"], "ratio")
            mates.append(dict(kind="gear", part=key, parent=parent, ratio=p["ratio"]))
        else:
            coupling, field = (("screw", "lead_mm_per_rev") if kind == "screw"
                               else ("rack_pinion", "pitch_mm_per_rev"))
            rate = exact[parent] * _scalar(p[field], field) / 360
            tolerance = length_tol
            lo, hi = _bounds(p["limits_mm"], "limits_mm")
            require(all(lo <= rate*t <= hi for t in travel),
                    f"{key}: linear limits do not cover the requested travel")
            mates.append(dict(kind=coupling, part=key, parent=parent, **{field:p[field]}))
            mates.append(dict(kind="limit_distance", part=key, parent=base,
                              limits_mm=p["limits_mm"].copy()))
        # A drag reading must be distinguishable from the initial pose.
        require(abs(rate) * max(abs(t) for t in travel) > 2*tolerance,
                f"{key}: tolerance masks the available movement")
        for t in travel:
            _float(rate*t, f"{key} excursion")
        rates[key] = _float(rate, f"{key} rate")
        exact[key] = rate
    # Rigid attachments add no independent motion. Each transmission removes
    # one DOF from two supported joints. Limits apply only at stroke boundaries.
    dof = len(rates) - sum(m["kind"] in ("gear", "rack_pinion", "screw") for m in mates)
    require(dof == 1, "expected a single independent driver")
    return rates, mates, dof


def plan(request):
    """Return a JSON-compatible offline design. The digest covers all fields except itself."""
    require(type(request) is dict, "expected a motion plan object")
    req = {"mode": "movable", **request}
    fields(req, "schema", "name", "mode", "base", "input", "travel_deg",
           "angle_tol_deg", "length_tol_mm", "parts")
    require(type(req["schema"]) is int and req["schema"] == 1, "expected schema 1")
    mode = req["mode"]
    require(mode in ("movable", "snapshot"), "mode must be movable or snapshot")
    name, base, driver = (identifier(req[k]) for k in ("name", "base", "input"))
    require(name.casefold().endswith("_snapshot") == (mode == "snapshot"),
            "reserve the _snapshot name suffix for explicit snapshots")
    travel = _bounds(req["travel_deg"], "travel_deg")
    angle = _scalar(req["angle_tol_deg"], "angle_tol_deg")
    length = _scalar(req["length_tol_mm"], "length_tol_mm")
    require(angle > 0 and length > 0, "measurement tolerances must be positive")
    order = _parts(req["parts"], base, driver)
    rates, mates, dof = _mechanism(order, req, travel, angle, length)
    if mode == "snapshot":
        # Reference rates document the source design only. No drive or dynamic claim.
        mates = [{"kind": "fixed", "part": key} for key in [base] + [p["id"] for p in order]]
        dof = 0
    result = dict(deepcopy(req), tool="sw motion-plan", operation="motion-plan", status="PLANNED",
                  native_status="NOT_RUN", motion_verified=False, engineering_release=False,
                  rates=rates, mates=mates, design_dof=dof)
    result["plan_sha256"] = digest(result)
    return result
