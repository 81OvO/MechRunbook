"""Compile resolved operations into a self-contained C# SOLIDWORKS worker.

No host discovery, COM binding, subprocesses or optional CAD imports here.
Only closed operation tags, checked ASCII names and numeric literals cross
the code-generation boundary. Geometry is validated upstream by OCCT.
"""
from math import isfinite
from pathlib import Path
import re

from ..solid.spec import require


_COMMON = {"id", "op", "volume_mm3", "center_mm", "bounds_mm"}
_PROFILE = {"plane", "offset", "forward", "reverse", "profile"}
_AXIS = {"XY": 2, "XZ": 1, "YZ": 0}
_MARKER = "// __MECHRUNBOOK_OPERATIONS__"


def _number(value, limit=1e9):
    require(type(value) in (int, float) and abs(value) <= limit and isfinite(value),
            "expected a bounded finite number")
    return float(value)


def _vector(values, count):
    require(type(values) is list and len(values) == count, f"expected {count} coordinates")
    return [_number(v) for v in values]


def _points(raw, width, lo, hi):
    require(type(raw) is list and lo <= len(raw) <= hi, f"expected {lo} to {hi} points")
    points = [tuple(_vector(item, width)) for item in raw]
    require(len(set(points)) == len(points), "repeated point")
    return [v for point in points for v in point]


def _literal(value):
    # Always use a C# double, including for a large integral value.
    return repr(value if value else 0.0) + "d"


def _array(values):
    return "new double[]{" + ",".join(map(_literal, values)) + "}"


def _operation(item, index, names):
    require(type(item) is dict, "expected an operation object")
    name, op = item.get("id"), item.get("op")
    require(type(name) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,59}", name),
            "invalid native feature id")
    require(name.lower() not in names, "duplicate native feature id")
    names.add(name.lower())
    require(type(op) is str and op in ("add", "cut", "fillet", "chamfer"), "unknown operation")
    require(index > 0 or op == "add", "first operation must add material")
    extrusion = op in ("add", "cut")
    require(item.keys() == _COMMON | (_PROFILE if extrusion else {"points", "size"}),
            "unexpected or missing operation fields")
    volume = _number(item["volume_mm3"], 1e28)
    center = _vector(item["center_mm"], 3)
    bounds = _vector(item["bounds_mm"], 6)
    require(volume > 0 and all(bounds[i] < bounds[i + 3] and
            bounds[i] - 1e-6 <= center[i] <= bounds[i + 3] + 1e-6 for i in range(3)),
            "invalid solid measurements")
    if extrusion:
        plane = item["plane"]
        require(type(plane) is str and plane in _AXIS, "invalid native reference plane")
        axis = _AXIS[plane]
        offset, forward, reverse = (_number(item[k]) for k in ("offset", "forward", "reverse"))
        require(min(forward, reverse) >= 0 and max(forward, reverse) > 0, "invalid extrusion depths")
        profile = item["profile"]
        require(type(profile) is dict and type(profile.get("kind")) is str, "invalid native profile")
        if profile["kind"] == "circle":
            require(profile.keys() == {"kind", "center", "radius"}, "invalid circle fields")
            points = _vector(profile["center"], 2)
            size = _number(profile["radius"])
            require(size > 0, "invalid circle radius")
        else:
            require(profile["kind"] == "polygon" and profile.keys() == {"kind", "points"},
                    "invalid polygon fields")
            points = _points(profile["points"], 2, 3, 128)
            size = 0.0
    else:
        axis, offset, forward, reverse = -1, 0.0, 0.0, 0.0
        points = _points(item["points"], 3, 1, 64)
        size = _number(item["size"])
        require(size > 0, "invalid edge treatment size")
    return (f'new Op("{name}","{op}",{axis},{_literal(offset)},{_literal(forward)},'
            f'{_literal(reverse)},{_array(points)},{_literal(size)},{_literal(volume)},'
            f'{_array(center)},{_array(bounds)}),')


def render(operations):
    """Return UTF-8-ready C# source for the resolved, measured operation list."""
    require(type(operations) is list and 1 <= len(operations) <= 256,
            "expected 1 to 256 native operations")
    names, lines = set(), []
    for i, item in enumerate(operations):
        try:
            lines.append(_operation(item, i, names))
        except ValueError as exc:
            raise ValueError(f"native operations[{i}]: {exc}") from exc
    template = Path(__file__).with_name("FeatureTreeTemplate.cs").read_text(encoding="utf-8")
    require(template.count(_MARKER) == 1, "invalid native builder template")
    return template.replace(_MARKER, "\n                ".join(lines))
