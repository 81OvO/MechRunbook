"""Resolve a bounded graph of scalar-driven features without executing user code."""
from math import hypot
import re

from ..machine.expressions import FUNC, _formula, number


FRAME = {"axis", "origin", "x_dir"}
OPS = {
    "extrude": ({"profile", "height"}, FRAME),
    "revolve": ({"profile"}, FRAME | {"angle"}),
    "box": ({"size"}, FRAME),
    "cylinder": ({"radius", "height"}, {"origin", "axis"}),
    "transform": ({"base"}, {"origin", "axis", "angle", "shift"}),
    "fillet": ({"base", "radius", "points"}, set()),
    **{op: ({"base", "tool"}, set()) for op in ("cut", "fuse", "common")},
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def fields(obj, required, optional=()):
    require(type(obj) is dict, "expected object")
    missing = required.difference(obj)
    extra = obj.keys() - required - set(optional)
    require(not missing and not extra, f"missing {sorted(missing)}, unknown {sorted(extra)}")


def identifier(value):
    require(type(value) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", value),
            "expected an ASCII identifier starting with a letter, up to 64 characters")
    return value


def scalar(value):
    require(abs(number(value)) <= 1e7, "scalar magnitude exceeds 1e7")
    return value


def feature(raw, params, used):
    op = raw.get("op")
    require(type(op) is str and op in OPS, "unknown operation")
    required, optional = OPS[op]
    fields(raw, required | {"id", "op"}, optional)
    obj = {k: raw[k] for k in ("op", "id", "base", "tool") if k in raw}

    def expr(x):
        if type(x) is str:
            require("$" not in x and len(x) <= 512, "invalid parameter expression")

            def substitute(match):
                name = match[0]
                if name in params:
                    used.add(name)
                    return "$" + name
                if name == "pi" or name in FUNC:
                    return name
                raise ValueError("unknown parameter " + name)

            x = _formula(re.sub(r"\b[A-Za-z][A-Za-z0-9_]*\b", substitute, x), params)
        return scalar(x)

    def vector(x, n=3):
        require(type(x) is list and len(x) == n, f"expected a {n}-vector")
        return [expr(v) for v in x]

    for key in ("origin", "axis", "x_dir", "shift", "size"):
        if key in raw:
            obj[key] = vector(raw[key])
    for key in ("axis", "x_dir"):
        if key in obj:
            require(hypot(*obj[key]) > 1e-10, key + " cannot be zero")
    for key in ("height", "angle", "radius"):
        if key in raw:
            obj[key] = expr(raw[key])
    dimensions = obj.get("size", []) + [obj[k] for k in ("radius", "height") if k in obj]
    require(all(x >= 1e-5 for x in dimensions), "dimensions must be at least 1e-5 mm")
    if op == "revolve":
        require(0 < obj.get("angle", 360) <= 360, "expected 0 < angle <= 360 degrees")
    if op == "transform":
        require(obj.get("angle") or any(obj.get("shift", [])), "empty transform")
    if "points" in raw:
        pts = raw["points"]
        require(type(pts) is list and 1 <= len(pts) <= 128, "expected 1 to 128 edge points")
        obj["points"] = [vector(x) for x in pts]
    if "profile" in raw:
        path = raw["profile"]
        require(type(path) is list and 2 <= len(path) <= 512, "expected 2 to 512 profile entries")
        profile = [vector(path[0], 2)]
        for point in path[1:]:
            if type(point) is dict:
                fields(point, {"via", "to"})
                profile.append({k: vector(point[k], 2) for k in ("via", "to")})
            else:
                profile.append(vector(point, 2))
        obj["profile"] = profile
    return obj


def resolve(spec):
    fields(spec, {"schema", "features", "result"}, {"parameters"})
    require(type(spec["schema"]) is int and spec["schema"] == 1, "expected schema 1")
    params = spec.get("parameters", {})
    require(type(params) is dict and len(params) <= 256, "expected up to 256 named parameters")
    for name, value in params.items():
        require(identifier(name) != "pi" and name not in FUNC, "reserved parameter " + name)
        scalar(value)
    rows = spec["features"]
    require(type(rows) is list and 1 <= len(rows) <= 256, "expected 1 to 256 features")
    ids, consumed, used = set(), set(), set()
    features = []
    for index, raw in enumerate(rows):
        name = raw.get("id") if type(raw) is dict else None
        try:
            require(identifier(name) not in ids, "duplicate id")
            item = feature(raw, params, used)
            for key in ("base", "tool"):
                if key in item:
                    require(identifier(item[key]) in ids, key + " must name an earlier feature")
                    consumed.add(item[key])
            ids.add(name)
            features.append(item)
        except (ValueError, ArithmeticError, TypeError, RecursionError) as exc:
            raise ValueError(f"features[{index}] {name!r}: {exc}") from exc
    require(ids - consumed == {identifier(spec["result"])}, "all features must feed the named result")
    require(used == params.keys(), "unused parameters " + str(sorted(params.keys() - used)))
    return features
