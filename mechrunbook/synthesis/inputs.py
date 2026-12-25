"""Five-bar design domain and workload limits."""
from copy import deepcopy
from math import prod

from ..verification.inputs import fields, model, number, rows


def _domain(values, name, low, high, integer=False):
    for value in rows(values, name, 1, 128):
        number(value, name, low, high, integer=integer)
    if len(set(values)) != len(values):
        raise ValueError(f"duplicate {name}")


def validate(request):
    if type(request) is not dict or request.get("mode") not in ("course", "engineering"):
        raise ValueError("expected course or engineering mode")
    if request["mode"] == "course":
        request = {k:v for k,v in request.items() if k != "prices"}
    fields(request, "fivebar", "schema", "model", "mode", "basis", "source", "points_mm", "durations_s",
           "steps", "geometry", "min_sine", "gears", "axes")
    model(request, "fivebar")
    source = request["source"]
    if (request["basis"] not in ("assumed", "documented") or type(source) is not str
            or not source.strip() or len(source) > 1024 or not source.isprintable()):
        raise ValueError("give basis assumed or documented and a printable source")

    points = rows(request["points_mm"], "points_mm", 2, 65)
    for p in points:
        for value in rows(p, "xy", 2, 2):
            number(value, "coordinate", -1e5, 1e5)
    if all(p == points[0] for p in points):
        raise ValueError("at least one nonstationary stroke required")
    n = len(points)-1
    for duration in rows(request["durations_s"], "durations_s", n, n):
        number(duration, "duration", .001, 1e4)
    steps = number(request["steps"], "steps", 2, 256, integer=True)
    number(request["min_sine"], "min_sine", .0001, 1)

    geo = request["geometry"]
    fields(geo, "geometry", "base_mm", "crank_mm", "rod_mm", "elbows")
    for key in ("base_mm", "crank_mm", "rod_mm"):
        _domain(geo[key], key, .01, 1e5)
    signs = set()
    for pair in rows(geo["elbows"], "elbows", 1, 4):
        for sign in rows(pair, "elbow pair", 2, 2):
            if type(sign) is not int or sign not in (-1, 1):
                raise ValueError("elbow sign must be integer 1 or -1")
        if tuple(pair) in signs:
            raise ValueError("duplicate elbow pair")
        signs.add(tuple(pair))

    gears = request["gears"]
    fields(gears, "gears", "module_mm", "pinion", "wheel", "efficiency")
    _domain(gears["module_mm"], "module_mm", .01, 100)
    for key in ("pinion", "wheel"):
        _domain(gears[key], key, 3, 1000, integer=True)
    number(gears["efficiency"], "efficiency", .001, 1)
    for axis in rows(request["axes"], "axes", 2, 2):
        fields(axis, "axis", "center_mm", "motor_rpm", "motor_Nm", "motor_travel_deg", "required_Nm")
        low, high = rows(axis["center_mm"], "center_mm", 2, 2)
        number(low, "minimum center distance", 0, 1e6)
        number(high, "maximum center distance", low, 1e6)
        for key in ("motor_rpm", "motor_Nm", "motor_travel_deg", "required_Nm"):
            number(axis[key], key, 1e-6, 1e9)

    count = prod(len(v) for v in geo.values())
    options = prod(len(gears[k]) for k in ("module_mm", "pinion", "wheel"))
    if count > 128 or options > 128 or count*options > 4096 or count*(1+n*steps) > 50000:
        raise ValueError("design domain or frame budget exceeded")
    return deepcopy(request)
