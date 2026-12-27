"""Compile a sequential single-body tree to shared, fully resolved sketch operations."""
from math import cos, hypot, pi, radians, sin

from ..solid.spec import fields, require
from .parameters import evaluate, identifier, parameter_graph


PLANES = {"XY": 2, "XZ": 1, "YZ": 0}  # remaining positive world axis
OPERATIONS = ("datum", "add", "cut", "rib", "hole", "shaft", "fillet", "chamfer")
BASE = {"id", "op", "plane"}
POSITION = {"offset", "pattern"}
MIN_LENGTH = 1e-5
MAX_STEPS = 256


class _Scalars:
    def __init__(self, parameters):
        self.parameters = parameters
        self.used = set()

    def __call__(self, x):
        return evaluate(x, self.parameters, self.used)

    def vector(self, values, n=2):
        require(type(values) is list and len(values) == n, f"expected a {n}-vector")
        return [self(x) for x in values]

    def length(self, x):
        value = self(x)
        require(value >= MIN_LENGTH, "expected a positive dimension of at least 1e-5 mm")
        return value

    def direction(self, x):
        value = self(x)
        require(value in (-1, 1), "direction must be +1 or -1")
        return value


def _profile(raw, scalar):
    require(type(raw) is dict, "expected a profile")
    if raw.get("kind") == "circle":
        fields(raw, {"kind", "center", "radius"})
        return dict(kind="circle", center=scalar.vector(raw["center"]), radius=scalar.length(raw["radius"]))
    fields(raw, {"kind", "points"})
    pts = raw["points"]
    require(raw["kind"] == "polygon" and type(pts) is list and 3 <= len(pts) <= 129,
            "expected a polygon with 3 to 128 vertices")
    points = [scalar.vector(p) for p in pts]
    if points[-1] == points[0]:
        points.pop()
    require(3 <= len(points) <= 128 and len(set(map(tuple, points))) == len(points),
            "expected 3 to 128 distinct polygon vertices")
    return dict(kind="polygon", points=points)


def _extent(raw, plane, offset, scalar):
    if "to_face" in raw:
        require("forward" not in raw and "reverse" not in raw, "to_face excludes explicit distances")
        point = scalar.vector(raw["to_face"], 3)
        depth = point[PLANES[plane]] - offset
        require(abs(depth) >= MIN_LENGTH, "to_face lies in sketch plane")
        return max(depth, 0.), max(-depth, 0.), dict(face_point=point)
    f, r = (scalar(raw.get(key, 0)) for key in ("forward", "reverse"))
    require(f >= 0 and r >= 0 and max(f, r) >= MIN_LENGTH and
            all(x == 0 or x >= MIN_LENGTH for x in (f, r)), "invalid extrusion distances")
    return f, r, {}


def _seed(raw, plane, offset, scalar):
    """Return ordered (operation, supplemental geometric checks) for one instance."""
    op = raw["op"]
    if op in ("add", "cut", "rib"):
        fields(raw, BASE | {"profile"}, POSITION | {"forward", "reverse", "to_face"})
        profile = _profile(raw["profile"], scalar)
        require(op != "rib" or profile["kind"] == "polygon", "rib requires a polygonal section")
        f, r, check = _extent(raw, plane, offset, scalar)
        return [(dict(op="cut" if op == "cut" else "add", profile=profile, plane=plane,
                      offset=offset, forward=f, reverse=r), check)]

    axial = BASE | {"direction", "center"}
    if op == "hole":
        fields(raw, axial | {"diameter", "depth"}, POSITION | {"counterbore"})
    else:
        fields(raw, axial | {"steps"}, {"offset"})
    sign = scalar.direction(raw["direction"])
    center = scalar.vector(raw["center"])

    def cylinder(op, start, radius, length):
        return dict(op=op, plane=plane, offset=scalar(start),
                    forward=length if sign > 0 else 0., reverse=length if sign < 0 else 0.,
                    profile=dict(kind="circle", center=center, radius=scalar.length(radius)))

    if op == "hole":
        radius, depth = scalar.length(raw["diameter"])/2, scalar.length(raw["depth"])
        hole = cylinder("cut", offset, radius, depth)
        steps = [(hole, dict(removal_mm3=pi*radius**2*depth))]
        if "counterbore" in raw:
            cb = raw["counterbore"]
            fields(cb, {"diameter", "depth"})
            outer, h = scalar.length(cb["diameter"])/2, scalar.length(cb["depth"])
            require(outer-radius >= MIN_LENGTH and depth-h >= MIN_LENGTH,
                    "counterbore must be wider and shallower than the pilot")
            step = cylinder("cut", offset, outer, h)
            steps.append((step, dict(removal_mm3=pi*(outer**2-radius**2)*h)))
        return steps

    stations = raw["steps"]
    require(type(stations) is list and 2 <= len(stations) <= MAX_STEPS,
            "shaft needs 2 to 256 contiguous steps")
    steps = []
    last = None
    for item in stations:
        fields(item, {"diameter", "length"})
        radius, length = scalar.length(item["diameter"])/2, scalar.length(item["length"])
        require(last is None or abs(last-radius) >= MIN_LENGTH, "redundant shaft shoulder")
        steps.append((cylinder("add", offset, radius, length), dict(addition_mm3=pi*radius**2*length)))
        last = radius
        offset += sign * length
    return steps


def _pattern(raw, scalar):
    """Affine transforms for copies only. Index zero always denotes the original."""
    require(type(raw) is dict, "expected a pattern")
    kind = raw.get("kind")
    if kind == "mirror":
        fields(raw, {"kind", "axis"}, {"at"})
        axis, at = raw["axis"], scalar(raw.get("at", 0))
        require(axis in ("u", "v"), "mirror axis must name the coordinate to reflect, u or v")
        if axis == "u":
            return [(-1, 0, 0, 1, 2*at, 0)]
        return [(1, 0, 0, -1, 0, 2*at)]

    require(kind in ("circular", "linear"), "unknown pattern")
    fields(raw, {"kind", "count", "delta"} if kind == "linear" else {"kind", "count", "center"})
    n = scalar(raw["count"])
    require(n.is_integer() and 2 <= n <= MAX_STEPS, "expected integer pattern count 2 to 256")
    if kind == "linear":
        du, dv = scalar.vector(raw["delta"])
        require(hypot(du, dv) >= MIN_LENGTH, "zero linear pitch")
        return [(1, 0, 0, 1, i*du, i*dv) for i in range(1, int(n))]
    u, v = scalar.vector(raw["center"])
    copies = []
    for i in range(1, int(n)):
        angle = radians(360*i/n)
        c, s = cos(angle), sin(angle)
        c, s = (0. if abs(x) < 1e-15 else x for x in (c, s))
        copies.append((c, -s, s, c, u-u*c+v*s, v-u*s-v*c))
    return copies


def _copy(row, transform):
    a, b, c, d, x, y = transform

    def move(pt):
        u, v = pt
        result = [a*u+b*v+x, c*u+d*v+y]
        require(max(map(abs, result)) <= 1e7, "pattern coordinates exceed 1e7")
        return result

    item = row["profile"]
    if item["kind"] == "circle":
        profile = dict(item, center=move(item["center"]))
    else:
        profile = dict(item, points=[move(p) for p in item["points"]])
    return dict(row, profile=profile)


def _compile(raw, scalar, datums, used_datums, remaining):
    op = raw.get("op")
    require(op in OPERATIONS, "unknown operation")
    if op in ("fillet", "chamfer"):
        fields(raw, {"id", "op", "points", "size"})
        points = raw["points"]
        require(type(points) is list and 1 <= len(points) <= 64, "expected 1 to 64 edge seeds")
        return [(dict(op=op, size=scalar.length(raw["size"]),
                      points=[scalar.vector(p, 3) for p in points]), {})]
    ref = identifier(raw.get("plane"))
    require(ref in datums, "missing or forward plane reference " + ref)
    used_datums.add(ref)
    plane, base = datums[ref]
    offset = scalar(base + scalar(raw.get("offset", 0)))
    if op == "datum":
        fields(raw, BASE | {"offset"})
        datums[raw["id"]] = (plane, offset)
        return []
    seeds = _seed(raw, plane, offset, scalar)
    if "pattern" in raw:
        patterns = raw["pattern"] if type(raw["pattern"]) is list else [raw["pattern"]]
        require(1 <= len(patterns) <= 8, "expected one to eight pattern definitions")
        for pattern in patterns:
            transforms = _pattern(pattern, scalar)
            require(len(seeds)*(1+len(transforms)) <= remaining, "more than 256 expanded operations")
            seeds += [(_copy(row, m), check) for m in transforms for row, check in seeds]
    return seeds


def compile_tree(request):
    fields(request, {"schema", "units", "id", "features"}, {"parameters"})
    require(request["schema"] == "featuretree/1" and request["units"] == "mm",
            "expected featuretree/1 and mm")
    identifier(request["id"])
    parameters, graph = parameter_graph(request.get("parameters", {}))
    items = request["features"]
    require(type(items) is list and 1 <= len(items) <= MAX_STEPS, "expected 1 to 256 features")
    datums = {name: (name, 0.) for name in PLANES}
    ids, used, references = set(PLANES), set(), set(PLANES)
    features, operations, checks = [], [], {}
    for index, raw in enumerate(items):
        name = raw.get("id") if type(raw) is dict else None
        try:
            require(identifier(name) not in ids, "duplicate or reserved feature id")
            scalar = _Scalars(parameters)
            seeds = _compile(raw, scalar, datums, references, MAX_STEPS-len(operations))
            require(len(operations)+len(seeds) <= MAX_STEPS, "more than 256 expanded operations")
            ids.add(name)
            used.update(scalar.used)
            row = dict(id=name, op=raw["op"], parameters=sorted(scalar.used), operations=[])
            if "plane" in raw:
                row["plane_reference"] = raw["plane"]
            if name in datums:
                row["plane"], row["offset"] = datums[name]
            for step, check in seeds:
                require(operations or step["op"] == "add", "a tree must start by adding material")
                step_id = f"F{len(operations)+1:03d}_{name}"
                row["operations"].append(step_id)
                operations.append(dict(id=step_id, **step))
                if check:
                    checks[step_id] = check
            features.append(row)
        except (TypeError, ValueError, ArithmeticError, RecursionError) as exc:
            raise ValueError(f"features[{index}] {name!r}: {exc}") from exc
    require(operations, "no material features")
    require(references == datums.keys(), "unused datums " + str(sorted(datums.keys()-references)))
    for name in reversed(parameters):
        if name in used:
            used.update(graph[name])
    require(used == parameters.keys(), "unused parameters " + str(sorted(parameters.keys()-used)))
    return dict(parameters=parameters, dependencies=graph, features=features,
                operations=operations, checks=checks)
