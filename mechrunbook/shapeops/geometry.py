"""Open CASCADE geometry, loaded only for build and replay."""
from itertools import chain
from math import dist, isclose, isfinite

from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAlgoAPI import BRepAlgoAPI_Splitter
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepLib import BRepLib
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell, BRepOffsetAPI_ThruSections
from OCP.BRepTools import BRepTools
from OCP.Geom import Geom_Plane
from OCP.GeomAPI import GeomAPI_IntCS, GeomAPI_Interpolate
from OCP.TopAbs import TopAbs_ON
from OCP.TopoDS import TopoDS_Compound
from OCP.collections import HArray1_gp_Pnt, List_TopoDS_Shape
from OCP.gp import gp_Ax2, gp_Ax3, gp_Dir, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec

from ..agent.cli import _digest
from ..seat.geometry import _export
from ..solid import kernel as k
from ..solid.spec import require


def boolean(op, base, tool):
    builder = BRepAlgoAPI_Splitter() if op == "split" else k.BOOLEAN[op]()
    args, tools = List_TopoDS_Shape(), List_TopoDS_Shape()
    args.Append(base)
    tools.Append(tool)
    builder.SetArguments(args)
    builder.SetTools(tools)
    builder.SetNonDestructive(True)
    builder.SetRunParallel(False)
    builder.Build()
    require(builder.IsDone(), op + " failed")
    return builder.Shape()


def split(row, base):
    origin, axis = gp_Pnt(*row["origin"]), gp_Dir(*row["axis"])
    plane = k.BRepBuilderAPI_MakeFace(gp_Pln(origin, axis)).Face()
    parts = list(k.subshapes(boolean("split", base, plane), k.TopAbs_SOLID))
    require(len(parts) == 2, "split plane must produce exactly two connected solids")
    sides = {}
    volumes = []
    for body in parts:
        info = k.metrics(body)
        signed = gp_Vec(origin, gp_Pnt(*info["centroid_mm"])).Dot(gp_Vec(axis))
        require(abs(signed) > 1e-7, "indeterminate split side")
        name = row["id" if signed < 0 else "positive"]
        require(name not in sides, "both split halves on the same side")
        sides[name] = body
        volumes.append(info["volume_mm3"])
    require(isclose(sum(volumes), k.metrics(base)["volume_mm3"], rel_tol=1e-6), "split volume loss")
    return sides


def wire(profile, origin, axis, x):
    require(abs(x.Dot(axis)) <= 1e-9, "profile x_dir must be perpendicular to axis")
    trsf = gp_Trsf()
    trsf.SetDisplacement(gp_Ax3(), gp_Ax3(origin, axis, x))
    face = k.BRepBuilderAPI_Transform(k.sketch(profile), trsf, True).Shape()
    return BRepTools.OuterWire_s(k.TopoDS.Face(face))


def loft(row):
    maker = BRepOffsetAPI_ThruSections(True, row.get("ruled", False), 1e-7)
    maker.SetMutableInput(False)
    maker.CheckCompatibility(True)
    for sec in row["sections"]:
        maker.AddWire(wire(sec["profile"], gp_Pnt(*sec["origin"]),
                           gp_Dir(*sec.get("axis", [0, 0, 1])), gp_Dir(*sec.get("x_dir", [1, 0, 0]))))
    maker.Build()
    require(maker.IsDone(), "cannot loft the sections")
    return maker.Shape()


def curve(points):
    data = HArray1_gp_Pnt(1, len(points))
    for i, point in enumerate(points, 1):
        data.SetValue(i, gp_Pnt(*point))
    spline = GeomAPI_Interpolate(data, False, 1e-7)
    spline.Perform()
    require(spline.IsDone(), "curve interpolation failed")
    path = spline.Curve()
    edge = k.BRepBuilderAPI_MakeEdge(path).Edge()
    spine = k.BRepBuilderAPI_MakeWire(edge).Wire()
    k.valid(spine)
    p, tangent = gp_Pnt(), gp_Vec()
    path.D1(path.FirstParameter(), p, tangent)
    require(tangent.Magnitude() > 1e-8, "singular path start")
    return spine, p, gp_Dir(tangent), path


def rail_direction(path, guide):
    previous = None
    for i in range(17):
        p, tangent = gp_Pnt(), gp_Vec()
        path.D1(path.FirstParameter() + (path.LastParameter()-path.FirstParameter())*i/16, p, tangent)
        require(tangent.Magnitude() > 1e-8, "singular path tangent")
        intersection = GeomAPI_IntCS(guide, Geom_Plane(p, gp_Dir(tangent)))
        require(intersection.IsDone() and intersection.NbPoints() == 1 and intersection.NbSegments() == 0,
                "guide must cross each sampled normal plane exactly once")
        position = intersection.Parameters(1)[2]
        require(previous is None or position > previous, "reversed or ambiguous guide")
        if previous is None:
            start = gp_Vec(p, intersection.Point(1))
        previous = position
    return start


def sweep(row):
    spine, start, tangent, path = curve(row["path"])
    maker = BRepOffsetAPI_MakePipeShell(spine)
    maker.SetTolerance(1e-6, 1e-6, 1e-5)
    if "guide" in row:
        guide, _, _, rail = curve(row["guide"])
        gap = k.BRepExtrema_DistShapeShape(spine, guide)
        require(gap.IsDone() and gap.Value() > 1e-5, "guide touches the path")
        radial = rail_direction(path, rail)
        require(radial.Crossed(gp_Vec(tangent)).Magnitude() > 1e-6, "axial guide at path start")
        # The auxiliary rail must intersect the normal plane of each path station.
        maker.SetMode(guide, False)
    else:
        radial = gp_Vec(1, 0, 0) if abs(tangent.X()) < .99 else gp_Vec(0, 1, 0)
        maker.SetMode(False)
    if "x_dir" in row:
        radial = gp_Vec(*row["x_dir"])
    # Orthogonal projection keeps the first section normal to the interpolated path.
    axial = gp_Vec(tangent)
    x = axial.Crossed(radial).Crossed(axial)
    require(x.Magnitude() > 1e-8, "x_dir parallel to sweep tangent")
    profile = wire(row["profile"], start, tangent, gp_Dir(x))
    maker.Add(profile, False, False)
    maker.Build()
    require(maker.IsDone() and maker.MakeSolid(), "sweep did not close")
    error = maker.ErrorOnSurface()
    require(isfinite(error) and 0 <= error <= 1e-4, "sweep surface approximation error")
    return maker.Shape(), error


def derive(row, source):
    if row.get("mirror"):
        transform = gp_Trsf()
        transform.SetMirror(gp_Ax2(gp_Pnt(*row.get("origin", [0, 0, 0])),
                                   gp_Dir(*row.get("axis", [0, 0, 1]))))
        source = k.BRepBuilderAPI_Transform(source, transform, True).Shape()
    return k.make(dict(row, op="transform"), {row["base"]: source})


def construct(rows):
    bodies, history = {}, []
    for index, row in enumerate(rows):
        op, name = row["op"], row["id"]
        entry = dict(resolved=row, created={})
        try:
            if op == "split":
                fresh = split(row, bodies[row["base"]])
            elif op == "loft":
                fresh = {name: loft(row)}
            elif op == "sweep":
                body, entry["approximation_error_mm"] = sweep(row)
                fresh = {name: body}
            elif op == "derive":
                fresh = {name: derive(row, bodies[row["base"]])}
            elif op in k.BOOLEAN:
                fresh = {name: boolean(op, bodies[row["base"]], bodies[row["tool"]])}
            else:
                fresh = {name: k.make(row, bodies)}
            for key, raw in fresh.items():
                body = k.one_solid(raw)
                require(BRepLib.OrientClosedSolid_s(body), "open or non-orientable shell")
                info = k.metrics(body)
                if op in k.BOOLEAN:
                    before = k.metrics(bodies[row["base"]])["volume_mm3"]
                    delta = info["volume_mm3"] - before
                    require((delta if op == "fuse" else -delta) > max(1e-9, before * 1e-10),
                            "no measurable boolean change to base")
                    entry["volume_change_mm3"] = delta
                if op == "derive":
                    require(isclose(info["volume_mm3"], k.metrics(bodies[row["base"]])["volume_mm3"],
                                    rel_tol=1e-7), "derived solid volume changed")
                entry["created"][key] = info
                bodies[key] = body
            history.append(entry)
        except Exception as exc:
            raise ValueError(f"features[{index}] {name!r} ({op}): {exc}") from exc
    return bodies, history


def readback(data):
    reader = k.STEPControl_Reader()
    require(reader.ReadStream("model.step", k.BytesIO(data)) == k.IFSelect_RetDone
            and reader.NbRootsForTransfer() == 1 and reader.TransferRoots() == 1,
            "incomplete STEP import")
    return reader.OneShape()


def measure(body):
    info = k.metrics(body)
    props = k.GProp_GProps()
    k.BRepGProp.SurfaceProperties_s(body, props, 1e-9, True)
    require(isfinite(props.Mass()) and props.Mass() > 0, "invalid surface area")
    return dict(info, area_mm2=props.Mass())


def vertices_on(source, target):
    classifier = BRepClass3d_SolidClassifier(target)
    points = set()
    for v in k.subshapes(source, k.TopAbs_VERTEX):
        point = BRep_Tool.Pnt_s(k.TopoDS.Vertex(v))
        if point.Coord() not in points:
            classifier.Perform(point, 2e-4)
            require(classifier.State() == TopAbs_ON, "STEP vertex left the opposite boundary")
            points.add(point.Coord())
    return len(points)


def compare(original, recovered):
    before, after = measure(original), measure(recovered)
    require(all(isclose(before[key], after[key], rel_tol=2e-6) for key in ("volume_mm3", "area_mm2"))
            and all(dist(before[key], after[key]) <= 2e-4 for key in ("bounds_mm", "centroid_mm")),
            "STEP size or placement mismatch")
    return dict(after, boundary_vertices=[vertices_on(original, recovered), vertices_on(recovered, original)])


def exchange(bodies, outputs, checks, files):
    restored, evidence = {}, {}
    referenced = (c[key] for c in checks for key in ("body", "a", "b") if key in c)
    for name in dict.fromkeys(chain(outputs, referenced)):
        path = f"body-{name}.step"
        step = files[path] = _export(k, bodies[name], name)
        recovered = restored[name] = k.one_solid(readback(step))
        evidence[name] = dict(file=path, step_sha256=_digest(step), **compare(bodies[name], recovered))
    if len(outputs) == 1:
        files["model.step"] = files[evidence[outputs[0]]["file"]]
    else:
        builder, compound = BRep_Builder(), TopoDS_Compound()
        builder.MakeCompound(compound)
        for name in outputs:
            builder.Add(compound, bodies[name])
        step = files["model.step"] = _export(k, compound, "model")
        imported = list(k.subshapes(readback(step), k.TopAbs_SOLID))
        require(len(imported) == len(outputs), "wrong STEP solid count")
        for name, part in zip(outputs, imported, strict=True):
            # Preserve occurrence order and compare every placement, including repeated parts.
            restored[name] = k.one_solid(part)
            evidence[name]["in_model"] = compare(bodies[name], restored[name])
    return restored, evidence
