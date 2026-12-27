"""STEP in, geometry out. Import only after the optional OCCT kernel is available."""
from collections import Counter
from io import BytesIO
from math import dist, fsum, isclose, pi

from OCP.BRep import BRep_Builder
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeVertex
from OCP.BRepLib import BRepLib
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.gp import gp_Ax2, gp_Dir, gp_Pln, gp_Pnt
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.TopAbs import TopAbs_REVERSED, TopAbs_WIRE
from OCP.TopoDS import TopoDS, TopoDS_Compound

from ..assembly.collision import place
from ..solid import kernel as k
from ..solid.spec import require

AXES = "XYZ"
VECTORS = ((1,0,0), (0,1,0), (0,0,1))
# Horizontal and vertical coordinates in a right-handed third-angle projection.
PLANES = {"XY": (0,1,2), "XZ": (0,2,1), "YZ": (1,2,0)}
TOL = 1e-6


def load(data, *, named=False):
    """Use the STEP file's own units and OCCT's mm target. Never open external paths."""
    reader = k.STEPControl_Reader()
    require(data.lstrip().upper().startswith(b"ISO-10303-21;"),"expected a STEP Part 21 file")
    with k.STEP_LOCK:
        messenger=k.Message.DefaultMessenger_s()
        printers=[p for p in messenger.Printers() if isinstance(p,k.Message_PrinterOStream)]
        try:
            for printer in printers:
                messenger.RemovePrinter(printer)
            require(reader.ReadStream("part.step", BytesIO(data)) == k.IFSelect_RetDone, "invalid STEP")
            roots = reader.NbRootsForTransfer()
            require(roots > 0 and reader.TransferRoots() == roots, "incomplete STEP transfer")
            body = reader.OneShape()
        finally:
            for printer in printers:
                messenger.AddPrinter(printer)
    require(not body.IsNull(), "null STEP")
    solids = list(k.subshapes(body, k.TopAbs_SOLID))
    require(1 <= len(solids) <= 512, "expected 1 to 512 solids")
    for s in solids:
        require(k.BRepCheck_Analyzer(s).IsValid(), "invalid solid topology")
    for kind in (k.TopAbs_VERTEX, k.TopAbs_EDGE, k.TopAbs_FACE):
        require(sum(1 for _ in k.subshapes(body, kind)) ==
                sum(1 for s in solids for _ in k.subshapes(s, kind)), "loose STEP geometry")
    if named:
        transfer=reader.WS().TransferReader()
        occurrences=[]
        for body_part in solids:
            link=transfer.EntityFromShapeResult(body_part,1)
            name,occurrence=None,None
            if link is not None and hasattr(link,"RelatedProductDefinition"):
                product=link.RelatedProductDefinition().Formation().OfProduct()
                if product.Name() is not None:
                    name=product.Name().ToCString()
                if link.Id() is not None:
                    occurrence=link.Id().ToCString()
            occurrences.append((name,occurrence,body_part))
        counts=Counter(name for name,_,_ in occurrences)
        # A shared product can appear under multiple STEP occurrence identifiers.
        return body,[(name+"#"+occ if name and occ and counts[name]>1 else name,s)
                     for name,occ,s in occurrences]
    return body


def stock(body):
    rows = [k.metrics(s) for s in k.subshapes(body, k.TopAbs_SOLID)]
    bounds = k.bounds(body)
    require(all(1e-5 <= b-a <= 1e7 for a,b in zip(bounds,bounds[3:])), "invalid solid bounds")
    return dict(bounds_mm=bounds, solids=len(rows), faces=sum(r["faces"] for r in rows),
                volume_mm3=fsum(r["volume_mm3"] for r in rows), bodies=rows)


def surfaces(body):
    """Return measured face properties and actual faces, without guessing design intent."""
    for raw in k.subshapes(body, k.TopAbs_FACE):
        face = TopoDS.Face(raw)
        surface = BRepAdaptor_Surface(face)
        props = k.GProp_GProps()
        k.BRepGProp.SurfaceProperties_s(face, props)
        area = props.Mass()
        row = dict(kind="other", area_mm2=area, bounds_mm=k.bounds(face))
        cylinder = surface.GetType() == GeomAbs_Cylinder
        if cylinder or surface.GetType() == GeomAbs_Plane:
            obj = surface.Cylinder() if cylinder else surface.Plane()
            d = obj.Axis().Direction().Coord()
            axis = next((i for i in range(3) if all(abs(d[j]) < 1e-9 for j in range(3) if j != i)), None)
            pos = list(obj.Location().Coord())
            row.update(axis=None if axis is None else AXES[axis], direction=list(d))
            if cylinder:
                inside = (face.Orientation() == TopAbs_REVERSED) == obj.Direct()
                dia = 2 * obj.Radius()
                depth = surface.LastVParameter() - surface.FirstVParameter()
                mid = (surface.FirstVParameter() + surface.LastVParameter())/2
                full = (abs(surface.LastUParameter()-surface.FirstUParameter()-2*pi) < 1e-7
                        and isclose(area, pi*dia*depth, rel_tol=1e-7, abs_tol=1e-8))
                row.update(kind="cylinder", side="internal" if inside else "external",
                           center_mm=[x+v*mid for x,v in zip(pos,d)], diameter_mm=dia,
                           length_mm=depth, full=full)
            else:
                row.update(kind="plane", coordinate_mm=None if axis is None else pos[axis])
        yield row, face


def locate(faces, feature):
    """Plane probes must hit the trimmed face. Cylinder probes lie on its bounded axis."""
    point = feature["point_mm"]
    idx = AXES.index(feature["axis"])
    vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*point)).Vertex()
    matches = []
    for j, (row, face) in enumerate(faces):
        if row["kind"] != feature["kind"] or row["axis"] != feature["axis"]:
            continue
        if row["kind"] == "plane":
            if abs(row["coordinate_mm"]-point[idx]) > TOL:
                continue
            test = k.BRepExtrema_DistShapeShape(vertex, face)
            if test.IsDone() and test.Value() <= TOL:
                matches.append((j, row))
        elif (row["side"] == feature["side"]
              and all(abs(a-b) <= TOL for i,(a,b) in enumerate(zip(point,row["center_mm"])) if i != idx)
              and abs(row["center_mm"][idx]-point[idx]) < row["length_mm"]/2-TOL):
            matches.append((j, row))
    require(len(matches) == 1, f"probe matched {len(matches)} faces, expected one")
    j, row = matches[0]
    return dict(row, face_index=j, point_mm=point)


def compose(parts, instances):
    if not instances:
        return parts
    result = {}
    for item in instances:
        pose = [item["xyz_mm"], item.get("basis",VECTORS)]
        result[item["id"]] = place(parts[item["part"]], pose)
    return result


def compound(shapes):
    builder = BRep_Builder()
    group = TopoDS_Compound()
    builder.MakeCompound(group)
    for obj in shapes:
        builder.Add(group, obj)
    return group


def sample(edge, deflection):
    line = GCPnts_QuasiUniformDeflection(BRepAdaptor_Curve(edge), deflection)
    require(line.IsDone() and 2 <= line.NbPoints() <= 20000, "edge discretisation failed")
    return [line.Value(i).Coord() for i in range(1, line.NbPoints()+1)]


def projection(bodies, code, bounds, deflection):
    """Hide all occurrences together, then recover visible edges *per occurrence*."""
    u,v,w = PLANES[code]
    normal = (0,-1,0) if w == 1 else VECTORS[w]
    algo = HLRBRep_Algo()
    for body in bodies.values():
        algo.Add(body)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(), gp_Dir(*normal), gp_Dir(*VECTORS[u]))))
    algo.Update()
    algo.Hide()
    tool = HLRBRep_HLRToShape(algo)
    paths = {"visible": {}, "hidden": {}}
    for name, obj in bodies.items():
        for layer, letter in (("visible","V"), ("hidden","H")):
            lines = paths[layer][name] = []
            for prefix in ("","OutLine","Rg1Line"):
                group = getattr(tool, prefix+letter+"Compound")(obj)
                if group.IsNull():
                    continue
                BRepLib.BuildCurves3d_s(group)
                for raw in k.subshapes(group,k.TopAbs_EDGE):
                    points = [p[:2] for p in sample(TopoDS.Edge(raw),deflection)]
                    if any(dist(points[0],p)>1e-8 for p in points[1:]):
                        lines.append(points)
    points = [p for paths_by_id in paths["visible"].values() for line in paths_by_id for p in line]
    require(points, "no visible STEP edges in "+code)
    xx,yy = zip(*points)
    box = [min(xx),min(yy),max(xx),max(yy)]
    expected = [bounds[i] for i in (u,v,u+3,v+3)]
    err = dist(box,expected)
    require(err < 6*deflection+1e-5, "visible projection does not cover measured stock in "+code)
    info = {key:{name:len(lines) for name,lines in layer.items()} for key,layer in paths.items()}
    info.update(bounds_error_mm=err, bounds_mm=box)
    return paths, info


def section(bodies, code, at, bounds, deflection):
    """Intersect each solid with the same plane. Recover oriented loops and true area."""
    u,v,w = PLANES[code]
    require(bounds[w]+TOL < at < bounds[w+3]-TOL, "section must be inside stock bounds")
    origin = [0.,0.,0.]
    origin[w] = at
    reach = max(abs(a) for a in bounds)*3+1
    plane = gp_Pln(gp_Pnt(*origin), gp_Dir(*VECTORS[w]))
    face = BRepBuilderAPI_MakeFace(plane,-reach,reach,-reach,reach).Face()
    contours, areas, omissions = {}, {}, []
    for name, body in bodies.items():
        loops, area = [], 0.
        for s in k.subshapes(body,k.TopAbs_SOLID):
            ext = k.bounds(s)
            if not ext[w]+TOL < at < ext[w+3]-TOL:
                if min(abs(ext[i]-at) for i in [w,w+3]) < TOL:
                    omissions.append(name)
                continue
            op = k.BRepAlgoAPI_Common(s, face)
            require(op.IsDone(), "plane intersection failed")
            for f in k.subshapes(op.Shape(), k.TopAbs_FACE):
                props = k.GProp_GProps()
                k.BRepGProp.SurfaceProperties_s(f,props)
                area += props.Mass()
                for raw in k.subshapes(f, TopAbs_WIRE):
                    cursor, loop = BRepTools_WireExplorer(TopoDS.Wire(raw)), []
                    while cursor.More():
                        edge = cursor.Current()
                        pts = [(p[u],p[v]) for p in sample(edge,deflection)]
                        if edge.Orientation() == TopAbs_REVERSED:
                            pts.reverse()
                        require(not loop or dist(loop[-1],pts[0])<1e-5, "disconnected cut")
                        loop.extend(pts[1:] if loop else pts)
                        cursor.Next()
                    require(len(loop)>2 and dist(loop[0],loop[-1])<1e-5, "open cut")
                    loop[-1] = loop[0]
                    loops.append(loop)
        if loops:
            contours[name], areas[name] = loops, area
    return contours, dict(axis=AXES[w], plane=code, at_mm=at, area_mm2=fsum(areas.values()),
                          by_instance_mm2=areas, loops=sum(map(len,contours.values())),
                          tangent_instances=omissions)

