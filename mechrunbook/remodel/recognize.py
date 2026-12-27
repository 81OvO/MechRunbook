"""Analytic wall, trimmed plane and occurrence recognition on imported topology."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
import math

from ..agent.cli import _digest, _json
from .brep import (ANG, EPS, canonical, close, dot, inside, k, outside, parallel,
                   plus, rnd, scale, station, sub, unit, xyz)
from .spec import check, require

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.TopAbs import TopAbs_IN, TopAbs_REVERSED


def _ref(*values):
    return _digest(_json(values))


def _orient(face, surface):
    u, v = ((surface.FirstUParameter()+surface.LastUParameter())/2,
            (surface.FirstVParameter()+surface.LastVParameter())/2)
    p, du, dv = k.gp_Pnt(), k.gp_Vec(), k.gp_Vec()
    surface.D1(u, v, p, du, dv)
    normal = du.Crossed(dv).Normalized().Coord()
    return p.Coord(), scale(normal, -1) if face.Orientation() == TopAbs_REVERSED else normal


def _edges(face):
    return frozenset(hash(e) for e in k.subshapes(face, k.TopAbs_EDGE))


@dataclass(eq=False)
class Feature:
    kind: str
    center: tuple
    axis: tuple
    depth: float = 0
    width: float = 0
    length: float = 0
    direction: tuple = ()
    opening: str = ""
    face: object = None
    area: float = 0
    edges: frozenset = frozenset()
    ref: str = ""

    def end(self, sign):
        return plus(self.center, self.axis, sign*self.depth/2)

    def key(self):
        # Infinite support is only a search key, never proof of correspondence.
        if self.kind == "plane":
            return _ref(self.kind, xyz(self.axis), rnd(dot(self.center, self.axis)))
        return _ref(self.kind, xyz(self.axis), xyz(station(self.center, self.axis)), xyz(self.direction))

    def finite_key(self):
        if self.kind == "plane":
            # Standalone selectors must distinguish translated, coplanar pads.
            # Retain the entire trimmed boundary, independent of edge order.
            curves = []
            for edge in k.subshapes(self.face, k.TopAbs_EDGE):
                props = k.GProp_GProps()
                k.BRepGProp.LinearProperties_s(edge, props)
                curves.append((xyz(k.bounds(edge)), xyz(props.CentreOfMass().Coord()), rnd(props.Mass())))
            return _ref(self.key(), xyz(self.center), rnd(self.area), sorted(curves))
        # Pin the entry end of a blind bore and the base of a boss. An
        # intended change in their depth or diameter preserves that location.
        return _ref(self.key(), self.opening, xyz(self.end(1 if self.opening == "blind" else -1)))

    def shared_extent(self, other):
        """Area of common trimmed material or length of common finite axis."""
        if self.key() != other.key():
            return 0.0
        if self.kind == "plane":
            operation = k.BRepAlgoAPI_Common(self.face, other.face)
            check(operation.IsDone() and not operation.Shape().IsNull(), "INTERSECTION_UNCERTAIN")
            props = k.GProp_GProps()
            k.BRepGProp.SurfaceProperties_s(operation.Shape(), props)
            return props.Mass()
        offset = dot(sub(other.center, self.center), self.axis)
        near = max(-self.depth/2, offset-other.depth/2)
        far = min(self.depth/2, offset+other.depth/2)
        return max(0.0, far-near)

    def at(self, point):
        delta = sub(point, self.center)
        d = dot(delta, self.axis)
        if self.kind == "plane":
            return abs(d) <= EPS and BRepClass_FaceClassifier(
                self.face, k.gp_Pnt(*point), 1e-7).State() == TopAbs_IN
        return abs(d) <= self.depth/2 + EPS and math.hypot(*plus(delta, self.axis, -d)) <= EPS

    def row(self):
        row = dict(kind=self.kind, ref=self.ref, center_mm=xyz(self.center), axis=xyz(self.axis))
        if self.kind == "plane":
            row.update(area_mm2=rnd(self.area), bbox_mm=xyz(k.bounds(self.face)))
        else:
            row.update(depth_mm=rnd(self.depth), ends_mm=[xyz(self.end(s)) for s in (-1, 1)],
                       opening=self.opening)
            if self.kind == "slot":
                row.update(width_mm=rnd(self.width), length_mm=rnd(self.length), direction=xyz(self.direction))
            else:
                row["diameter_mm"] = rnd(self.width)
        return row


def _opening(body, feature, planes):
    """Classify the material at axial ends and require actual flat junctions."""
    support = []
    for sign in (-1, 1):
        end = feature.end(sign)
        has_face = any(feature.edges & pl.edges and parallel(pl.axis, feature.axis)
                       and abs(dot(sub(pl.center, end), feature.axis)) <= EPS for pl in planes)
        sample = plus(end, feature.axis, sign*0.0001)
        if not has_face:
            return "unsupported"
        if inside(body, sample):
            support.append(sign)
        elif not outside(body, sample):
            return "unsupported"
    if feature.kind == "cylinder":
        if len(support) == 1:
            feature.kind = "boss"
            if support[0] == 1:
                feature.axis = scale(feature.axis, -1)
            return "base_to_tip"
        return "external"
    if len(support) == 1:
        # Blind feature axis always points from the floor to the opening.
        if support[0] == 1:
            feature.axis = scale(feature.axis, -1)
        return "blind"
    return "through" if not support else "unsupported"


def _walls(body, planes, groups):
    complete, halves = [], []
    cylinders = defaultdict(list)
    for items in groups.values():
        arc = sum(a[0] for a in items)
        _, f, _ = items[0]
        f.edges = frozenset().union(*(a[1].edges for a in items))
        if abs(arc - math.tau) <= 1e-6:
            # Imported cylinders can also be split axially. A shared seam
            # of equal radius is not a counterbore shoulder.
            key = _ref(f.kind, xyz(f.axis), xyz(station(f.center, f.axis)), rnd(f.width))
            cylinders[key].append(f)
        elif f.kind == "hole" and abs(arc - math.pi) <= 1e-6:
            # A cylinder seam can split one end into two quarter faces.
            # Integrate the outward radial direction along every arc. Only
            # a contiguous semicircle has half-integral of unit magnitude.
            mid = (0, 0, 0)
            for span, _, radial in items:
                mid = plus(mid, radial, math.sin(span/2))
            if abs(math.hypot(*mid)-1) < ANG:
                halves.append((f, unit(mid)))
    for sections in cylinders.values():
        chain = []
        for f in sorted(sections, key=lambda item: dot(item.center, item.axis)):
            if chain and chain[-1].edges & f.edges and math.dist(chain[-1].end(1), f.end(-1)) < EPS:
                previous = chain[-1]
                previous.center = scale(plus(previous.end(-1), f.end(1)), 0.5)
                previous.depth += f.depth
                previous.edges |= f.edges
            else:
                chain.append(f)
        for f in chain:
            f.opening = _opening(body, f, planes)
            complete.append(f)
    # A capsule needs two opposed concave half-walls and both common tangent
    # walls. A pair of unrelated edge rounds is not an obround.
    require(len(halves) <= 512, "too many potential slots")
    for (a, ma), (b, mb) in combinations(halves, 2):
        gap = math.dist(a.center, b.center)
        if (gap < EPS or not parallel(a.axis, b.axis) or abs(a.width-b.width) > EPS
                or abs(a.depth-b.depth) > EPS):
            continue
        direction = unit(sub(a.center, b.center))
        if (abs(dot(a.axis, direction)) > ANG or math.dist(ma, direction) > ANG
                or math.dist(mb, scale(direction, -1)) > ANG):
            continue
        tangents = [pl for pl in planes if pl.edges & a.edges and pl.edges & b.edges
                    and abs(dot(pl.axis, a.axis)) < ANG and abs(dot(pl.axis, direction)) < ANG
                    and close(pl.area, gap*a.depth)]
        if len(tangents) != 2 or dot(tangents[0].axis, tangents[1].axis) > -1 + ANG:
            continue
        f = Feature("slot", scale(plus(a.center, b.center), 0.5), a.axis, a.depth,
                    a.width, gap+a.width, canonical(direction), edges=a.edges | b.edges)
        f.opening = _opening(body, f, planes)
        complete.append(f)
    return complete


def features(body):
    groups, planes = defaultdict(list), []
    for face in k.subshapes(body, k.TopAbs_FACE):
        face = k.TopoDS.Face(face)
        surface = BRepAdaptor_Surface(face)
        kind = surface.GetType()
        if kind not in (GeomAbs_Cylinder, GeomAbs_Plane):
            continue
        props = k.GProp_GProps()
        k.BRepGProp.SurfaceProperties_s(face, props)
        area = props.Mass()
        p, n = _orient(face, surface)
        if kind == GeomAbs_Plane:
            planes.append(Feature("plane", props.CentreOfMass().Coord(), n, face=face,
                                  area=area, edges=_edges(face)))
            continue
        cyl = surface.Cylinder()
        axis = cyl.Axis().Direction().Coord()
        lower, upper = surface.FirstVParameter(), surface.LastVParameter()
        arc = surface.LastUParameter()-surface.FirstUParameter()
        depth = upper-lower
        center = plus(cyl.Location().Coord(), axis, (lower+upper)/2)
        # Trimmed or cross-drilled walls are intentionally not editable cylinders.
        if depth <= EPS or not close(area, arc*cyl.Radius()*depth):
            continue
        radial = unit(sub(p, center))
        name = "hole" if dot(n, radial) < 0 else "cylinder"
        f = Feature(name, center, canonical(axis), depth, 2*cyl.Radius(), edges=_edges(face))
        groups[_ref(f.kind, xyz(center), xyz(f.axis), rnd(depth), rnd(f.width))].append((arc, f, radial))
    walls = _walls(body, planes, groups)
    # Cylindrical segments on both sides of a shoulder can each have an
    # empty centre at their ends. Neither describes a single through bore.
    bores = defaultdict(list)
    for f in walls:
        if f.kind == "hole":
            axis = canonical(f.axis)
            bores[_ref(xyz(axis), xyz(station(f.center, axis)))].append(f)
    for chain in bores.values():
        for a, b in combinations(chain, 2):
            if any(math.dist(a.end(i), b.end(j)) < EPS for i in (-1, 1) for j in (-1, 1)):
                a.opening = b.opening = "stepped"
    all_features = planes + walls
    for f in all_features:
        f.ref = f.finite_key()
    counts = Counter(f.ref for f in all_features)
    for f in all_features:
        if counts[f.ref] > 1:
            f.ref = _ref(f.ref, xyz(f.center), rnd(f.depth), rnd(f.area), rnd(f.width))
    return sorted(all_features, key=lambda f: (f.kind, f.ref))


class Body:
    def __init__(self, shape):
        self.shape = shape
        m = k.metrics(shape)
        self.box, self.center, self.volume = m["bounds_mm"], m["centroid_mm"], m["volume_mm3"]
        self.faces = m["faces"]
        self.features = features(shape)
        self.aliases, self.alias_origins = {}, {}
        self.ref = _ref("body", xyz(self.box), xyz(self.center), rnd(self.volume),
                        sorted(f.ref for f in self.features))

    def row(self):
        groups = defaultdict(list)
        for f in self.features:
            if f.kind == "hole" and f.opening == "through":
                groups[_ref(xyz(f.axis), rnd(dot(f.center, f.axis)), rnd(f.width), rnd(f.depth))].append(f.ref)
        return dict(ref=self.ref, bbox_mm=xyz(self.box), centroid_mm=xyz(self.center),
                    volume_mm3=rnd(self.volume), faces=self.faces, features=[f.row() for f in self.features],
                    through_groups=[sorted(g) for g in groups.values() if len(g) > 1])

    def select(self, sel, kinds=None):
        if "ref" in sel:
            if sel["ref"] in self.aliases:
                resolved = self.aliases[sel["ref"]]
                matches = [resolved] if resolved is not None else []
            else:
                matches = [f for f in self.features if sel["ref"] == f.ref]
        else:
            matches = [f for f in self.features if f.kind == sel["kind"]]
            if "at_mm" in sel:
                matches = [f for f in matches if f.at(sel["at_mm"])]
            if "axis" in sel:
                axis = sel["axis"]
                aligned = [f for f in matches if (math.dist(f.axis, axis) < ANG if f.kind == "plane"
                                                     else parallel(f.axis, axis))]
                check(not matches or aligned, "WRONG_AXIS", requested=sel)
                matches = aligned
            for field in ("diameter_mm", "width_mm"):
                if field in sel:
                    matches = [f for f in matches if abs(f.width - sel[field]) <= EPS]
        check(len(matches) == 1, "AMBIGUOUS_FEATURE" if matches else "MISSING_FEATURE",
              requested=sel, matches=len(matches))
        result = matches[0]
        check(not kinds or result.kind in kinds, "WRONG_FEATURE_KIND", actual=result.kind)
        return result
