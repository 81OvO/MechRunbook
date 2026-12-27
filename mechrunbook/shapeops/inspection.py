"""Directional and surface probes on reimported output and witness solids."""
from itertools import combinations
from math import atan2, degrees, dist, isfinite

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
from OCP.collections import List_TopoDS_Shape
from OCP.gp import gp_Dir, gp_Lin, gp_Pln, gp_Pnt, gp_Pnt2d, gp_Vec

from ..solid import kernel as k
from ..solid.spec import require
from .geometry import boolean


def pair_measurement(left, right):
    a, b = k.bounds(left), k.bounds(right)
    separate = any(a[i+3] < b[i]-1e-5 or b[i+3] < a[i]-1e-5 for i in range(3))
    volume = 0.0
    if not separate:
        overlap = boolean("common", left, right)
        for solid in k.subshapes(overlap, k.TopAbs_SOLID):
            require(k.BRepCheck_Analyzer(solid).IsValid(), "invalid intersection solid")
            volume += k.metrics(solid)["volume_mm3"]
    return dict(overlap_mm3=volume, broad_phase_disjoint=separate)


def chords(body, line, bounds):
    origin, axis = gp_Pnt(*line["through"]), gp_Dir(*line["direction"])
    length = dist(line["through"], bounds[:3]) + dist(bounds[:3], bounds[3:]) + 1
    hits = IntCurvesFace_ShapeIntersector()
    hits.Load(body, 1e-7)
    hits.Perform(gp_Lin(origin, axis), -length, length)
    if not hits.IsDone():
        return dict(status="UNVERIFIED", reason="intersection failed")
    positions = sorted(hits.WParameter(i+1) for i in range(hits.NbPnt()))
    points = []
    for t in positions:
        if not points or t - points[-1] > 1e-6:
            points.append(t)
    if not points or len(points) % 2:
        return dict(status="UNVERIFIED", crossings_mm=points, reason="missing or unpaired crossings")
    classifier = BRepClass3d_SolidClassifier(body)
    spans = []
    # Alternate material and void. A boundary-coincident line or a tangent is inconclusive.
    for i, (a, b) in enumerate(zip(points, points[1:])):
        midpoint = origin.Translated(gp_Vec(axis).Multiplied((a+b)/2))
        classifier.Perform(midpoint, 1e-7)
        if classifier.State() != (TopAbs_IN if i % 2 == 0 else TopAbs_OUT):
            return dict(status="UNVERIFIED", crossings_mm=points, reason="ambiguous chord")
        if i % 2 == 0:
            spans.append(b-a)
    return dict(status="MEASURED", crossings_mm=points, material_mm=spans)


def thickness(body, spec):
    bounds = k.bounds(body)
    samples = [chords(body, line, bounds) for line in spec["lines"]]
    value = min((v for row in samples for v in row.get("material_mm", [])), default=None)
    status = "UNVERIFIED" if any(row["status"] != "MEASURED" for row in samples) else "PASS"
    if value is not None and value + 1e-7 < spec["min_mm"]:
        status = "FAIL"
    return dict(status=status, minimum_chord_mm=value, samples=samples)


def surface(body, spec):
    n = spec["grid"]
    counts, singular, peak, location, sine = [], 0, 0.0, None, None
    for raw in k.subshapes(body, k.TopAbs_FACE):
        face = k.TopoDS.Face(raw)
        adaptor = BRepAdaptor_Surface(face)
        u0, u1 = adaptor.FirstUParameter(), adaptor.LastUParameter()
        v0, v1 = adaptor.FirstVParameter(), adaptor.LastVParameter()
        counts.append(0)
        for i in range(n):
            u = u0 + (u1-u0)*(i+.5)/n
            for j in range(n):
                v = v0 + (v1-v0)*(j+.5)/n
                if BRepClass_FaceClassifier(face, gp_Pnt2d(u, v), 1e-8).State() != TopAbs_IN:
                    continue
                props = BRepLProp_SLProps(adaptor, u, v, 2, 1e-9)
                if not props.IsNormalDefined() or not props.IsCurvatureDefined():
                    singular += 1
                    continue
                du, dv = props.D1U(), props.D1V()
                conditioning = du.Crossed(dv).Magnitude() / (du.Magnitude()*dv.Magnitude())
                curvature = max(abs(props.MaxCurvature()), abs(props.MinCurvature()))
                if not isfinite(curvature) or not isfinite(conditioning) or conditioning < 1e-7:
                    singular += 1
                    continue
                counts[-1] += 1
                sine = conditioning if sine is None else min(sine, conditioning)
                if curvature > peak:
                    peak, location = curvature, list(props.Value().Coord())
    radius = 1/peak if peak > 0 else None
    status = "UNVERIFIED" if singular or 0 in counts else "PASS"
    if radius is not None and radius + 1e-7 < spec["min_radius_mm"]:
        status = "FAIL"
    return dict(status=status, samples_per_face=counts, undefined_samples=singular,
                min_tangent_sine=sine, max_abs_curvature_per_mm=peak, minimum_radius_mm=radius,
                peak_location_mm=location)


def section_centroid(body, origin, axis):
    plane = gp_Pln(origin, axis)
    # Build fitted intersection curves instead of long strings of linear segments.
    section = BRepAlgoAPI_Section(body, plane, False)
    section.Approximation(True)
    section.SetRunParallel(False)
    section.Build()
    if not section.IsDone():
        return None
    edges = List_TopoDS_Shape()
    for edge in k.subshapes(section.Shape(), k.TopAbs_EDGE):
        edges.Append(edge)
    if not edges.Size():
        return None
    wire = k.BRepBuilderAPI_MakeWire()
    wire.Add(edges)
    if (not wire.IsDone() or not wire.Wire().Closed()
            or sum(1 for _ in k.subshapes(wire.Wire(), k.TopAbs_EDGE)) != edges.Size()):
        return None
    cap = k.BRepBuilderAPI_MakeFace(plane, wire.Wire(), True)
    if not cap.IsDone() or not k.BRepCheck_Analyzer(cap.Face()).IsValid():
        return None
    props = k.GProp_GProps()
    k.BRepGProp.SurfaceProperties_s(cap.Face(), props, 1e-9, True)
    return props.CentreOfMass() if props.Mass() > 1e-8 else None


def turn(body, spec):
    axis, start = gp_Dir(*spec["axis"]), gp_Pnt(*spec["origin"])
    radial, points = [], []
    for position in spec["stations_mm"]:
        origin = start.Translated(gp_Vec(axis).Multiplied(position))
        center = section_centroid(body, origin, axis)
        if center is None:
            return dict(status="UNVERIFIED", reason="expected one closed section at each station")
        offset = gp_Vec(origin, center)
        offset.Subtract(gp_Vec(axis).Multiplied(offset.Dot(gp_Vec(axis))))
        if offset.Magnitude() < 1e-5:
            return dict(status="UNVERIFIED", reason="section centroid on axis")
        radial.append(offset)
        points.append(list(center.Coord()))
    a, b = radial
    angle = degrees(atan2(gp_Vec(axis).Dot(a.Crossed(b)), a.Dot(b)))
    if abs(abs(angle)-180) < 1e-6:
        return dict(status="UNVERIFIED", reason="ambiguous half turn", centroids_mm=points)
    within = spec["min_deg"]-1e-6 <= angle <= spec["max_deg"]+1e-6
    return dict(status="PASS" if within else "FAIL", angle_deg=angle, centroids_mm=points)


def inspect(bodies, outputs, checks):
    cache = {}

    def pair(a, b):
        key = tuple(sorted((a, b)))
        if key not in cache:
            cache[key] = pair_measurement(bodies[a], bodies[b])
        return cache[key]

    records, pairs = [], []
    for a, b in combinations(outputs, 2):
        info = pair(a, b)
        pairs.append(dict(a=a, b=b, status="FAIL" if info["overlap_mm3"] > 0 else "PASS", **info))
    for spec in checks:
        kind = spec["kind"]
        if kind in ("clearance", "overlap"):
            a, b = spec["a"], spec["b"]
            info = pair(a, b)
            if kind == "clearance":
                if "distance_mm" not in info:
                    distance = k.BRepExtrema_DistShapeShape(bodies[a], bodies[b])
                    require(distance.IsDone() and isfinite(distance.Value()), "clearance solver failed")
                    info["distance_mm"] = distance.Value()
                passed = info["overlap_mm3"] == 0 and info["distance_mm"] + 1e-7 >= spec["min_mm"]
            else:
                passed = info["overlap_mm3"] >= spec["min_mm3"]
            observation = dict(info, status="PASS" if passed else "FAIL")
        else:
            method = {"thickness": thickness, "surface": surface, "turn": turn}[kind]
            observation = method(bodies[spec["body"]], spec)
        records.append(dict(spec, **observation))
    return records, pairs
