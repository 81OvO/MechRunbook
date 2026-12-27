"""Nominal inspection of finite cylindrical and planar faces on the actual B-rep."""

from io import BytesIO
from math import dist, hypot, isclose, pi

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.TopAbs import TopAbs_IN, TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location
from OCP.collections import List_TopoDS_Shape

from ..agent.cli import _digest
from ..solid import kernel as k
from ..solid.spec import require
from .model import vector


LENGTH_TOL = 1e-6
DIRECTION_TOL = 1e-8
VOLUME_TOL = 1e-7


def delta(a, b):
    return [x - y for x, y in zip(a, b)]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def scaled(v, scale):
    return [scale * x for x in v]


def intersection(a, b):
    # Preserve the exact same pre-boolean geometry for subsequent pairs, exports and revisions.
    left, right = List_TopoDS_Shape(), List_TopoDS_Shape()
    left.Append(a)
    right.Append(b)
    op = k.BRepAlgoAPI_Common()
    op.SetNonDestructive(True)
    op.SetRunParallel(False)
    op.SetArguments(left)
    op.SetTools(right)
    op.Build()
    require(op.IsDone() and not op.Shape().IsNull(), "intersection failed")
    return op.Shape()


def volume(body):
    return sum(k.metrics(s)["volume_mm3"] for s in k.subshapes(body, k.TopAbs_SOLID))


def area(face):
    p = k.GProp_GProps()
    k.BRepGProp.SurfaceProperties_s(face, p)
    return p.Mass()


def locate(shape, pose):
    return shape.Moved(TopLoc_Location(pose))


def match(face, selector):
    s = BRepAdaptor_Surface(face)
    inside = face.Orientation() == TopAbs_REVERSED
    kind = selector["kind"]
    if kind == "plane":
        if s.GetType() != GeomAbs_Plane:
            return
        plane = s.Plane()
        normal = scaled(plane.Axis().Direction().Coord(), -1 if inside else 1)
        point = k.gp_Pnt(*selector["point_mm"])
        if (dist(normal, vector(selector["normal"], True)) <= DIRECTION_TOL and
                plane.Distance(point) <= LENGTH_TOL and
                BRepClass_FaceClassifier(face, point, LENGTH_TOL).State() == TopAbs_IN):
            base = plane.Location().Coord()
            actual = delta(point.Coord(), scaled(normal, dot(normal, delta(point.Coord(), base))))
            return dict(kind=kind, point_mm=actual, normal=normal, area_mm2=area(face))
        return
    if s.GetType() != GeomAbs_Cylinder or inside != (kind == "bore"):
        return
    cylinder = s.Cylinder()
    diameter = 2 * cylinder.Radius()
    axis = list(cylinder.Axis().Direction().Coord())
    first, last = s.FirstVParameter(), s.LastVParameter()
    center = delta(cylinder.Location().Coord(), scaled(axis, -(first + last) / 2))
    direction = vector(selector["axis"], True)
    if dot(direction, axis) < 0:
        axis = scaled(axis, -1)
    if (dist(axis, direction) <= DIRECTION_TOL and dist(center, selector["center_mm"]) <= LENGTH_TOL and
            abs(diameter - selector["diameter_mm"]) <= LENGTH_TOL and
            isclose(s.LastUParameter() - s.FirstUParameter(), 2 * pi, abs_tol=1e-8) and
            isclose(area(face), pi * diameter * (last - first), rel_tol=1e-8)):
        return dict(kind=kind, center_mm=center, axis=axis, diameter_mm=diameter, length_mm=last - first)


def inspect(body, selectors):
    faces, records = {}, {}
    candidates = [k.TopoDS.Face(f) for f in k.subshapes(body, k.TopAbs_FACE)]
    for name, selector in selectors.items():
        found = [(f, match(f, selector)) for f in candidates]
        hits = [(f, data) for f, data in found if data]
        if len(hits) == 1:
            faces[name], records[name] = hits[0]
        else:
            records[name] = dict(issue="DATUM_MISSING" if not hits else "DATUM_AMBIGUOUS", hits=len(hits))
    return records, faces


def construct(part):
    body, _ = k.construct(part["features"])
    measured, faces = inspect(body, part["datums"])
    stream = BytesIO()
    BRepTools.Write_s(body, stream)
    data = k.metrics(body)
    data.update(brep_sha256=_digest(stream.getvalue()), datums=measured,
                mass_kg=data["volume_mm3"] * part["density_kg_m3"] * 1e-9)
    return dict(body=body, faces=faces, data=data)


def place(product, pose):
    body = locate(product["body"], pose)
    records = {}
    for name, datum in product["data"]["datums"].items():
        if "issue" in datum:
            continue
        row = datum.copy()
        point, direction = ("point_mm", "normal") if row["kind"] == "plane" else ("center_mm", "axis")
        row[point] = list(k.gp_Pnt(*datum[point]).Transformed(pose).Coord())
        row[direction] = list(k.gp_Dir(*datum[direction]).Transformed(pose).Coord())
        records[name] = row
    return dict(body=body, faces={key: locate(f, pose) for key, f in product["faces"].items()},
                data=dict(bounds_mm=k.bounds(body), datums=records))


def fit(spec, a, b):
    if a["kind"] != "shaft" or b["kind"] != "bore":
        return dict(issues=["DATUM_TYPE"])
    shaft, bore = a["axis"], b["axis"]
    p = delta(a["center_mm"], b["center_mm"])
    error = min(dist(shaft, bore), dist(shaft, scaled(bore, -1)))
    axis_error = delta(shaft, scaled(bore, dot(shaft, bore)))
    radial = delta(p, scaled(bore, dot(p, bore)))
    offset = max(hypot(*delta(radial, scaled(axis_error, t * a["length_mm"] / 2))) for t in (-1, 1))
    radius = a["length_mm"] * abs(dot(shaft, bore)) / 2
    near, far = dot(p, bore) - radius, dot(p, bore) + radius
    extent = b["length_mm"] / 2
    overlap = max(0, min(extent, far) - max(-extent, near))
    gap = b["diameter_mm"] - a["diameter_mm"]
    issues = []
    if error > DIRECTION_TOL or offset > LENGTH_TOL:
        issues.append("WRONG_AXIS")
    if overlap < spec["engagement_mm"] - LENGTH_TOL:
        issues.append("SHORT_ENGAGEMENT")
    lo, hi = spec["clearance_mm"]
    if not lo - LENGTH_TOL <= gap <= hi + LENGTH_TOL:
        issues.append("CLEARANCE")
    return dict(issues=issues, offset_mm=offset, direction_error=error,
                engagement_mm=overlap, diametral_clearance_mm=gap)


def evaluate(spec, left, right):
    x, y = (spec[s].split(".")[1] for s in ("a", "b"))
    a, b = left["data"]["datums"].get(x), right["data"]["datums"].get(y)
    if a is None or b is None:
        return dict(issues=["DATUM_MISSING"])
    if spec["kind"] == "fit":
        return fit(spec, a, b)
    if a["kind"] != "plane" or b["kind"] != "plane":
        return dict(issues=["DATUM_TYPE"])
    error = dist(a["normal"], scaled(b["normal"], -1))
    separation = abs(dot(a["normal"], delta(a["point_mm"], b["point_mm"])))
    issues, patch = [], 0.0
    if error > DIRECTION_TOL:
        issues.append("FACE_NORMAL")
    elif separation > LENGTH_TOL:
        issues.append("FACE_GAP")
    else:
        patch = area(intersection(left["faces"][x], right["faces"][y]))
        if patch <= 1e-8:
            issues.append("NO_CONTACT_PATCH")
    return dict(issues=issues, separation_mm=separation, direction_error=error, shared_mm2=patch)
