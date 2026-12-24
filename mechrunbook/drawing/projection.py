"""Orthographic HLR on the finished B-rep. OCP is imported only for actual work."""
import math

from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepLib import BRepLib
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS


def _xyz(point):
    return (point.X(), point.Y(), point.Z())


def _elements(body, kind):
    ex = TopExp_Explorer(body, kind)
    while ex.More():
        yield ex.Current()
        ex.Next()


def _cylinders(model):
    """Report cylindrical faces, not inferred fastening features or drill depths."""
    found = []
    for element in _elements(model, TopAbs_FACE):
        face = TopoDS.Face(element)
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surf.Cylinder()
        direction = _xyz(cyl.Axis().Direction())
        origin = _xyz(cyl.Location())
        ends = (surf.FirstVParameter(), surf.LastVParameter())
        points = [[o+t*d for o, d in zip(origin, direction)] for t in ends]
        axis = next((a for i, a in enumerate("XYZ") if
                     all(abs(d) < 1e-10 for j, d in enumerate(direction) if j != i)), None)
        inside = (face.Orientation() == TopAbs_REVERSED) == cyl.Direct()
        found.append(dict(axis=axis, diameter_mm=2*cyl.Radius(), axis_endpoints_mm=points,
                          side="internal" if inside else "external",
                          angle_span_deg=math.degrees(surf.LastUParameter()-surf.FirstUParameter())))
    return sorted(found, key=lambda c: (c["side"] != "internal", c["axis"] or "", c["axis_endpoints_mm"]))


def _lines(model, normal, xdir, deflection, iso):
    algo = HLRBRep_Algo()
    algo.Add(model)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(), gp_Dir(*normal), gp_Dir(*xdir))))
    algo.Update()
    algo.Hide()
    edges = HLRBRep_HLRToShape(algo)
    sets = {"visible": [], "hidden": []}
    for code, kind in (("V", "visible"), ("H", "hidden")):
        if iso and kind == "hidden":
            continue
        for prefix in ("", "OutLine", "Rg1Line"):
            compound = getattr(edges, prefix+code+"Compound")()
            if compound.IsNull():
                continue
            BRepLib.BuildCurves3d_s(compound)
            for raw in _elements(compound, TopAbs_EDGE):
                curve = BRepAdaptor_Curve(TopoDS.Edge(raw))
                line = GCPnts_QuasiUniformDeflection(curve, deflection)
                if not line.IsDone() or line.NbPoints() < 2:
                    raise ValueError("cannot discretize an edge")
                points = [_xyz(line.Value(i))[:2] for i in range(1, line.NbPoints()+1)]
                if not all(math.isfinite(v) for pt in points for v in pt):
                    raise ValueError("invalid projected coordinate")
                sets[kind].append(points)
    if not sets["visible"]:
        raise ValueError("empty view")
    return sets


def _scale(limit):
    step = 10.0 ** math.floor(math.log10(limit))
    return max(a*step for a in (1, 1.25, 2, 2.5, 4, 5, 8) if a*step <= limit*(1+1e-12))


def project(model):
    bounds = Bnd_Box()
    BRepBndLib.AddOptimal_s(model, bounds, False, False)
    low, high = _xyz(bounds.CornerMin()), _xyz(bounds.CornerMax())
    size = [b-a for a, b in zip(low, high)]
    if not all(math.isfinite(s) and s > 0 for s in size):
        raise ValueError("invalid solid bounds")
    x, y, z = size
    scale = _scale(min(124/x, 84/y, 84/z))
    deflection = max(1e-7, 0.025/scale)
    views, info = {}, {}
    for name, normal, right, axes in (
            ("top", (0, 0, 1), (1, 0, 0), (0, 1)),
            ("front", (0, -1, 0), (1, 0, 0), (0, 2)),
            ("right", (1, 0, 0), (0, 1, 0), (1, 2)),
            ("iso", (1, -1, 1), (1, 1, 0), None)):
        paths = _lines(model, normal, right, deflection, axes is None)
        coords = list(zip(*(point for line in paths["visible"] for point in line)))
        spans = [(min(values), max(values)) for values in coords]
        if axes:
            for i, (a, b) in zip(axes, spans):
                if max(abs(a-low[i]), abs(b-high[i])) > 4*deflection:
                    raise ValueError(f"{name} visible projection disagrees with solid bounds")
            spans = [(low[i], high[i]) for i in axes]
            ratio = scale
        else:
            ratio = _scale(min(limit/(b-a) for limit, (a, b) in zip([124, 84], spans)))
        views[name] = (paths, spans, ratio, axes)
        info[name] = dict(scale=ratio, visible=len(paths["visible"]), hidden=len(paths["hidden"]),
                          u_mm=spans[0], v_mm=spans[1])
    return views, dict(size_mm=size, min_mm=low, max_mm=high, cylinders=_cylinders(model),
                       views=info, curve_deflection_mm=deflection)
