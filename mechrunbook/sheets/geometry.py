"""Build from the final B-rep and measure review references in millimetres."""
from math import dist, fsum, hypot, isclose, isfinite

from .. import machine, solid
from ..machine.graph import digest
from ..solid.spec import require

AXES = "XYZ"
PLANES = {"XY": (0, 1, 2), "XZ": (0, 2, 1), "YZ": (1, 2, 0)}
UNIT = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def extract(model):
    """Accept raw model arguments or a replayable machine.model result."""
    require(type(model) is dict, "expected a physical model")
    if model.keys() == {"arguments", "ledger"}:
        raw = model["arguments"]
        ledger = machine.model(raw)
        require(digest(model["ledger"]) == digest(ledger), "physical ledger differs from recalculation")
        return raw, ledger
    raw = model
    if "model_sha256" in model:
        raw = {k: model[k] for k in ("revision", "units", "frame", "parts", "nodes", "world_pose")}
        if digest(raw) != model["model_sha256"] and raw["frame"] == "world":
            del raw["world_pose"]
        require(digest(raw) == model["model_sha256"], "model argument digest mismatch")
    ledger = machine.model(raw)
    if raw is not model:
        require(digest(model) == digest(ledger), "physical ledger differs from recalculation")
    return raw, ledger


def _plane_survey(body, bounds):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Cylinder
    from OCP.TopoDS import TopoDS
    from ..solid import kernel as k
    levels, gaps = [[], [], []], []
    for element in k.subshapes(body, k.TopAbs_FACE):
        surface = BRepAdaptor_Surface(TopoDS.Face(element))
        if surface.GetType() == GeomAbs_Cylinder:
            continue
        if surface.GetType() != GeomAbs_Plane:
            gaps.append("nonplanar_surface")
            continue
        plane = surface.Plane()
        normal = plane.Axis().Direction().Coord()
        axis = max(range(3), key=lambda i: abs(normal[i]))
        if hypot(*(v for i, v in enumerate(normal) if i != axis)) > 1e-9:
            gaps.append("oblique_plane")
            continue
        level = plane.Location().Coord()[axis]
        if not any(abs(level-v) < 1e-7 for v in levels[axis]):
            levels[axis].append(level)
    return [sorted(row) for row in levels], gaps


def measure(body):
    """Recover independent spans, planar levels, bores and cylinders from topology."""
    from ..drawing.projection import _cylinders
    from ..solid import kernel as k
    metrics = k.metrics(body)
    bounds = metrics["bounds_mm"]
    size = [b-a for a, b in zip(bounds, bounds[3:])]
    levels, gaps = _plane_survey(body, bounds)
    cylinders = _cylinders(body)
    refs, faces = {}, {}

    def add(key, value, description, driving=True):
        refs[key] = dict(mm=value, description=description, driving=driving)

    for i, values in enumerate(levels):
        for j, value in enumerate(values, 1):
            suffix = "-" if abs(value-bounds[i]) < 1e-7 else "+" if abs(value-bounds[i+3]) < 1e-7 else str(j-1)
            key = AXES[i]+suffix
            faces[key] = dict(kind="plane", axis=AXES[i], coordinate_mm=value)
            if suffix not in ("-", "+"):
                add(key, value-bounds[i], f"{AXES[i]}- to {key}")
    for index, row in enumerate(cylinders, 1):
        key = f"C{index}"
        if row["axis"] is None or abs(row["angle_span_deg"]-360) > 1e-5:
            gaps.append("partial_or_oblique_cylinder."+key)
            continue
        i = AXES.index(row["axis"])
        a, b = row["axis_endpoints_mm"]
        faces[key] = dict(kind="cylinder", axis=row["axis"], side=row["side"],
                          center_mm=[(x+y)/2 for x, y in zip(a, b)],
                          interval_mm=sorted([a[i], b[i]]), diameter_mm=row["diameter_mm"])
    circular = {key: f for key, f in faces.items() if f["kind"] == "cylinder"}
    # A round stock OD already controls both perpendicular bounding spans.
    round_axis = None
    for row in circular.values():
        i = AXES.index(row["axis"])
        if row["side"] == "external" and all(
                abs(size[j]-row["diameter_mm"]) < 1e-7 and
                abs((bounds[j]+bounds[j+3])/2-row["center_mm"][j]) < 1e-7
                for j in range(3) if j != i):
            round_axis = i
    for i, value in enumerate(size):
        if round_axis is None or i == round_axis:
            add(AXES[i], value, "Overall "+AXES[i])
    centers = []
    for label, row in circular.items():
        i = AXES.index(row["axis"])
        point = row["center_mm"]
        add(label+".D", row["diameter_mm"], label+" "+("bore" if row["side"] == "internal" else "OD"))
        in_plane = [j for j in range(3) if j != i]
        previous = next((k for k, f in centers if f["axis"] == row["axis"] and
                         all(abs(f["center_mm"][j]-point[j]) <= 1e-7 for j in in_plane)), None)
        if previous is None:
            if i != round_axis or any(abs(point[j]-(bounds[j]+bounds[j+3])/2) > 1e-7 for j in in_plane):
                for j in in_plane:
                    add(label+"."+AXES[j], point[j]-bounds[j], f"{AXES[j]}- to {label}")
            centers.append((label, row))
        for t in row["interval_mm"]:
            if not any(abs(t-z) <= 1e-6 for z in levels[i]):
                gaps.append("unresolved_cylinder_end."+label)
    if len(centers) == 2:
        (a, x), (b, y) = centers
        if x["axis"] == y["axis"]:
            d = hypot(*(u-v for j, (u, v) in enumerate(zip(x["center_mm"], y["center_mm"]))
                        if AXES[j] != x["axis"]))
            add("PITCH", d, a+" to "+b, False)
    primary = max(PLANES, key=lambda code: (
        sum(row["axis"] == AXES[PLANES[code][2]] for row in circular.values()),
        size[PLANES[code][0]]*size[PLANES[code][1]]))
    metrics["face_count"] = metrics.pop("faces")
    return dict(**metrics, size_mm=size, references=refs, faces=faces, primary=primary,
                round_axis=None if round_axis is None else AXES[round_axis], unresolved=sorted(set(gaps)))


def recommend(measures):
    code, bounds = measures["primary"], measures["bounds_mm"]
    u, v, w = PLANES[code]
    sizes = measures["size_mm"]
    centers = [f for f in measures["faces"].values() if f["kind"] == "cylinder" and f["axis"] == AXES[w]]
    if centers:
        point = centers[0]["center_mm"]
        center = [point[u]+centers[0]["diameter_mm"]/2, point[v]]
        section = point[v]
        radius = min(centers[0]["diameter_mm"]*.65, min(sizes[u], sizes[v])*.22)
    else:
        section = (bounds[v]+bounds[v+3])/2
        center, radius = [bounds[u+3], bounds[v+3]], min(sizes[u], sizes[v])*.28
    return dict(primary=code, section_mm=section, detail=dict(center_mm=center, radius_mm=radius))


def _section(body, code, at, deflection):
    """Intersect a finite plane with the solid. Preserve holes and disconnected islands."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepTools import BRepTools_WireExplorer
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    from OCP.gp import gp_Pln, gp_Pnt, gp_Dir
    from OCP.TopAbs import TopAbs_WIRE, TopAbs_REVERSED
    from OCP.TopoDS import TopoDS
    from ..solid import kernel as k
    u, v, w = PLANES[code]
    origin = [0.,0.,0.]
    origin[v] = at
    radius = max(abs(x) for x in k.bounds(body))*3+1
    plane = gp_Pln(gp_Pnt(*origin), gp_Dir(*UNIT[v]))
    face = BRepBuilderAPI_MakeFace(plane, -radius, radius, -radius, radius).Face()
    operation = BRepAlgoAPI_Common(body, face)
    require(operation.IsDone(), "section intersection failed")
    loops, areas, face_count = [], [], 0
    for f in k.subshapes(operation.Shape(), k.TopAbs_FACE):
        props = k.GProp_GProps()
        k.BRepGProp.SurfaceProperties_s(f, props)
        areas.append(props.Mass())
        face_count += 1
        for wire in k.subshapes(f, TopAbs_WIRE):
            cursor, points = BRepTools_WireExplorer(TopoDS.Wire(wire)), []
            while cursor.More():
                edge = cursor.Current()
                line = GCPnts_QuasiUniformDeflection(BRepAdaptor_Curve(edge), deflection)
                require(line.IsDone() and line.NbPoints() >= 2, "section discretisation failed")
                seq = [line.Value(i).Coord() for i in range(1, line.NbPoints()+1)]
                if edge.Orientation() == TopAbs_REVERSED:
                    seq.reverse()
                poly = [(p[u],p[w]) for p in seq]
                require(not points or dist(points[-1], poly[0]) <= 1e-5, "disconnected section edges")
                points.extend(poly)
                cursor.Next()
            require(len(points) >= 3 and dist(points[-1], points[0]) <= 1e-5, "open section contour")
            loops.append(points)
    return loops, dict(axis=AXES[v], at_mm=at, area_mm2=fsum(areas), regions=face_count, contours=len(loops))


def _projection(body, code, deflection):
    from ..drawing.projection import _lines
    if code == "iso":
        return _lines(body, (1,-1,1), (1,1,0), deflection, True)
    u, v, w = PLANES[code]
    normal = (0,-1,0) if code == "XZ" else UNIT[w]
    return _lines(body,normal,UNIT[u],deflection,False)


def extent(paths):
    points = [pt for line in paths["visible"] for pt in line]
    uu, vv = zip(*points)
    return [min(uu), min(vv), max(uu), max(vv)]


def views(body, measured, selection):
    code = selection["primary"]
    u, v, w = PLANES[code]
    bounds = measured["bounds_mm"]
    radius = selection["detail"]["radius_mm"]
    deflection = max(1e-7, min(max(measured["size_mm"])*1e-4, radius*.00065))
    front = _projection(body, code, deflection)
    actual = extent(front)
    wanted = [bounds[i] for i in (u,v,u+3,v+3)]
    require(dist(actual,wanted) <= deflection*5+1e-6,"projection disagrees with B-rep bounds")
    cut = selection["section_mm"]
    loops, info = _section(body, code, cut, deflection)
    info["interior"] = bounds[v]+1e-7 < cut < bounds[v+3]-1e-7
    return dict(primary=front, iso=_projection(body,"iso",deflection),
                section=dict(visible=loops,hidden=[])), info


def assembly(ledger, shapes):
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    from ..assembly.collision import place
    from ..assembly.engine import _export
    from ..solid import kernel as k
    group, maker, poses, bodies = TopoDS_Compound(), BRep_Builder(), {}, {}
    maker.MakeCompound(group)
    for key, item in sorted(ledger["instances"].items()):
        body = shapes[item["part"]]
        pose = [item["xyz_mm"], item["basis"]]
        placed = place(body, pose)
        check = k.metrics(placed)
        require(isclose(check["volume_mm3"],item["volume_mm3"],rel_tol=1e-8) and
                dist(check["centroid_mm"],item["centroid_mm"]) < 1e-6, "occurrence placement changed")
        maker.Add(group, placed)
        poses[key], bodies[key] = pose, body
    bounds = k.bounds(group)
    sizes = [b-a for a,b in zip(bounds,bounds[3:])]
    code = max(PLANES,key=lambda c:sizes[PLANES[c][0]]*sizes[PLANES[c][1]])
    projections = {key:_projection(group,key,max(sizes)*.00015) for key in (code,"iso")}
    return dict(primary=code, size_mm=sizes, bounds_mm=bounds), projections, _export(bodies, poses, None)

