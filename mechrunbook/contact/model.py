"""Rigid tree, state-specific attachments and solid geometry in local mm."""
from dataclasses import dataclass
from itertools import combinations
from math import dist, hypot, isfinite, prod

from ..api import digest
from ..solid import shape
from ..sweep import (FACES, I, ZERO, add, apply, count, fields, frames, name, require,
                     scalar, scale, seq, sub, vec)


def unit(data):
    axis = vec(data)
    length = hypot(*axis)
    require(abs(length - 1) <= 1e-9, "expected a unit axis")
    return scale(axis, 1 / length)


def rotate(axis, angle):
    return frames([(ZERO, axis)], [angle])[1][1]


def compose(parent, local):
    p, r = parent
    offset, axes = local
    return add(p, apply(r, offset)), tuple(apply(r, e) for e in axes)


@dataclass(frozen=True)
class Joint:
    key: str
    parent: int
    offset: tuple
    axis: tuple
    rotary: bool
    limits: tuple

    @property
    def unit(self):
        return "deg" if self.rotary else "mm"


def joint(row, index):
    fields(row, "id parent offset_mm axis", "limits_deg limits_mm")
    rotary = "limits_deg" in row
    require(rotary != ("limits_mm" in row), "choose limits_deg or limits_mm")
    low, high = vec(row["limits_deg" if rotary else "limits_mm"], 2, 3600 if rotary else 1e5)
    require(low < high, "empty joint range")
    return Joint(name(row["id"]), count(row["parent"], 0, index), vec(row["offset_mm"]),
                 unit(row["axis"]), rotary, (low, high))


def transforms(joints, q):
    result = [(ZERO, I)]
    axes = []
    for j, u in zip(joints, q, strict=True):
        base = result[j.parent]
        axes.append(apply(base[1], j.axis))
        step = ((j.offset, rotate(j.axis, u)) if j.rotary else
                (add(j.offset, scale(j.axis, u)), I))
        result.append(compose(base, step))
    return result, axes


@dataclass(frozen=True)
class Geometry:
    key: str
    role: str
    body: object
    center: tuple
    half: tuple
    tolerance: float
    info: dict


def geometry(row):
    """The user supplies no bounding box. Derive it from the rebuilt solid."""
    fields(row, "id role solid", "mount mounts")
    key, role = name(row["id"]), row["role"]
    require(role in ("part", "fixture", "payload", "tool", "access"), "invalid body role")
    body = shape(row["solid"])
    from OCP.BRep import BRep_Tool
    from ..solid import kernel as k
    info = k.metrics(body)
    lo, hi = info["bounds_mm"][:3], info["bounds_mm"][3:]
    center, half = scale(add(lo, hi), .5), scale(sub(hi, lo), .5)
    require(max(map(abs, lo + hi)) <= 1e5 and min(half) >= 1e-5, "invalid solid extents")
    tol = max(BRep_Tool.Tolerance_s(cast(item))
              for kind, cast in ((k.TopAbs_VERTEX, k.TopoDS.Vertex), (k.TopAbs_EDGE, k.TopoDS.Edge),
                                 (k.TopAbs_FACE, k.TopoDS.Face))
              for item in k.subshapes(body, kind))
    require(isfinite(tol) and 0 <= tol <= 1e-4, "excessive topology tolerance")
    info.update(id=key, role=role, solid_sha256=digest(row["solid"]), tolerance_mm=tol)
    return Geometry(key, role, body, center, half, tol, info)


def exterior(g, label):
    """Require a planar face with the requested outward normal on a support plane."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.TopAbs import TopAbs_REVERSED
    from ..solid import kernel as k
    index, sign = FACES[label]
    position = g.center[index] + sign * g.half[index]
    matching = []
    for item in k.subshapes(g.body, k.TopAbs_FACE):
        face = k.TopoDS.Face(item)
        surface = BRepAdaptor_Surface(face, True)
        if surface.GetType() != GeomAbs_Plane:
            continue
        plane = surface.Plane()
        normal = plane.Axis().Direction().Coord()
        if face.Orientation() == TopAbs_REVERSED:
            normal = scale(normal, -1)
        if (dist(normal, scale(I[index], sign)) <= 1e-10 and
                abs(plane.Location().Coord()[index] - position) <= 2e-7):
            matching.append(face)
    require(matching, f"{g.key} has no planar exterior face at {label}")
    return matching


@dataclass(frozen=True)
class Mount:
    geo: Geometry
    frame: int
    local: tuple
    reach: dict
    radius: float

    def locate(self, tf):
        pose = compose(tf[self.frame], self.local)
        box = add(pose[0], apply(pose[1], self.geo.center)), pose[1], self.geo.half
        return pose, box


def mount(g, record, joints):
    fields(record, "frame origin_mm", "axis angle_deg")
    frame = count(record["frame"], 0, len(joints))
    origin = vec(record["origin_mm"])
    require(("axis" in record) == ("angle_deg" in record), "rotation needs axis and angle_deg")
    rotation = rotate(unit(record["axis"]), scalar(record["angle_deg"], 3600)) if "axis" in record else I
    # Working backwards, include the whole stroke of every downstream slide.
    radius = hypot(*g.center) + hypot(*g.half)
    length, k, reach = hypot(*origin) + radius, frame, {}
    while k:
        j = joints[k-1]
        reach[k-1] = length
        length += hypot(*j.offset) + (0 if j.rotary else max(map(abs, j.limits)))
        k = j.parent
    return Mount(g, frame, (origin, rotation), reach, radius)


class Model:
    def __init__(self, data):
        require(type(data) is dict, "expected contact request")
        self.mode = data.get("mode")
        require(self.mode in ("path", "domain", "route"), "invalid contact mode")
        specific = {"path": "path time_s", "domain": "", "route": "operation grid waypoints"}
        fields(data, "schema revision world_frame mode joints bodies states clearance_mm budget "
               + specific[self.mode], "contacts")
        count(data["schema"], 1, 1)
        self.revision, self.world = name(data["revision"]), name(data["world_frame"])
        self.clearance = scalar(data["clearance_mm"])
        require(self.clearance >= 0, "negative clearance")
        self.budget = count(data["budget"], 1, 1_000_000)
        self.joints = [joint(r, i) for i, r in enumerate(seq(data["joints"], 1, 16))]
        n = len(self.joints)
        require(len({j.key for j in self.joints}) == n, "duplicate joint id")
        self.states = [name(s) for s in seq(data["states"], 1, 2000)]
        states = set(self.states)
        require(len(states) <= 32, "too many distinct states")
        if self.mode == "domain":
            require(len(states) == len(self.states), "duplicate domain state")
        else:
            route = self.mode == "route"
            self.path = [vec(q, n) for q in seq(data["waypoints" if route else "path"],
                                                 2, 33 if route else 2001)]
            require(len(self.path) == len(self.states) + 1, "need a state for each leg")
            if route:
                self.operation = data["operation"]
                require(self.operation in ("install", "remove", "service"), "unknown operation")
                self.grid = []
                for j, coordinates in zip(self.joints, seq(data["grid"], n, n)):
                    values = [scalar(x) for x in seq(coordinates, 1, 256)]
                    require(sorted(set(values)) == values and j.limits[0] <= values[0]
                            and values[-1] <= j.limits[1], "invalid grid coordinates")
                    self.grid.append(values)
                require(prod(map(len, self.grid)) <= 100_000, "grid exceeds 100000 vertices")
                require(all(x in v for q in self.path for x, v in zip(q, self.grid)),
                        "waypoint outside grid")
                require(all(x != y for x, y in zip(self.path, self.path[1:])), "empty route leg")
            else:
                self.times = [scalar(t, 1e8) for t in seq(data["time_s"], len(self.path), len(self.path))]
                require(self.times[0] >= 0 and all(b > a for a, b in zip(self.times, self.times[1:])),
                        "expected nonnegative increasing time_s")
        self.geometries = {}
        self.mounts = {s: {} for s in sorted(states)}
        for row in seq(data["bodies"], 2, 64):
            g = geometry(row)
            require(g.key not in self.geometries, "duplicate body id")
            self.geometries[g.key] = g
            require(("mount" in row) != ("mounts" in row), "choose mount or mounts")
            mounts = row.get("mounts", dict.fromkeys(states, row.get("mount")))
            require(type(mounts) is dict and mounts.keys() == states, "mounts must cover exactly the states")
            for s in self.mounts:
                self.mounts[s][g.key] = mount(g, mounts[s], self.joints)
        self.pairs = list(combinations(self.geometries, 2))
        self.seats = {}
        self.touches = []
        for row in seq(data.get("contacts", []), 0, 2048):
            fields(row, "state pair faces", "touch_at minimum_area_mm2")
            state = name(row["state"])
            a, b = (name(x) for x in seq(row["pair"], 2, 2))
            f, g = (name(x) for x in seq(row["faces"], 2, 2))
            require(state in states and a != b and {a, b} <= self.geometries.keys()
                    and f in FACES and g in FACES, "invalid designated contact")
            require((state, a, b) not in self.seats, "duplicate designated contact")
            left, right = exterior(self.geometries[a], f), exterior(self.geometries[b], g)
            self.seats[state, a, b] = (f, g)
            self.seats[state, b, a] = (g, f)
            require(("touch_at" in row) == ("minimum_area_mm2" in row), "touch_at needs minimum_area_mm2")
            if "touch_at" in row:
                require(self.mode != "domain", "contact area needs path vertices")
                minimum = scalar(row["minimum_area_mm2"], 1e10)
                require(minimum >= 1e-5, "minimum_area_mm2 must be at least 1e-5")
                vertices = [count(v, 0, len(self.states)) for v in seq(row["touch_at"], 1, len(self.path))]
                require(len(set(vertices)) == len(vertices), "duplicate touch vertex")
                for v in vertices:
                    require(state in self.states[max(0, v-1):v+1], "touch vertex outside state")
                    self.touches.append((state, (a, b), v, minimum, left, right))
                    require(len(self.touches) <= 4096, "too many contact measurements")
        if self.mode == "route":
            roles = ("access", "tool") if self.operation == "service" else ("part", "payload")
            for state, p, q in zip(self.states, self.path, self.path[1:]):
                require(any(m.geo.role in roles and any(p[k] != q[k] for k in m.reach)
                            for m in self.mounts[state].values()), "route leg has no relevant moving group")

    def preflight(self):
        if self.mode == "domain":
            return [], None
        for i, point in enumerate(self.path):
            for j, x in zip(self.joints, point):
                if not j.limits[0] <= x <= j.limits[1]:
                    return [], dict(status="FAIL", reason="limit", vertex=i, joint=j.key,
                                    value=x, unit=j.unit, limits=list(j.limits))
        switches = []
        for i, (a, b) in enumerate(zip(self.states, self.states[1:]), 1):
            if a == b:
                continue
            tf, _ = transforms(self.joints, self.path[i])
            for key, first in self.mounts[a].items():
                second = self.mounts[b][key]
                if (first.frame, first.local) == (second.frame, second.local):
                    continue
                p, r = first.locate(tf)[0]
                q, s = second.locate(tf)[0]
                # Frobenius norm bounds displacement for *every* local point.
                angle_error = hypot(*(dist(u, v) for u, v in zip(r, s)))
                bound = dist(p, q) + angle_error * first.radius
                row = dict(vertex=i, states=[a, b], body=key, origin_error_mm=dist(p, q),
                           rotation_residual=angle_error, displacement_bound_mm=bound)
                switches.append(row)
                if bound > 1e-6 or angle_error > 1e-9:
                    return switches, dict(status="FAIL", reason="discontinuous_mount", witness=row)
        return switches, None

