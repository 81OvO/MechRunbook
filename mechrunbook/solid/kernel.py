"""Optional Open CASCADE operations. All geometry uses millimetres."""
from io import BytesIO
from math import dist, isclose, isfinite, radians
from threading import RLock

import OCP
from OCP.Bnd import Bnd_Box
from OCP.BRepAlgoAPI import BRepAlgoAPI_Check, BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
                                BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder,
                            BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol)
from OCP.GC import GC_MakeArcOfCircle
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.Message import Message, Message_Fail, Message_PrinterOStream
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Ax1, gp_Ax2, gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

from .spec import require

BOOLEAN = {"cut": BRepAlgoAPI_Cut, "fuse": BRepAlgoAPI_Fuse, "common": BRepAlgoAPI_Common}
STEP_LOCK = RLock()


def subshapes(body, kind):
    explorer = TopExp_Explorer(body, kind)
    while explorer.More():
        yield explorer.Current()
        explorer.Next()


def valid(item):
    require(not item.IsNull() and BRepCheck_Analyzer(item).IsValid(), "invalid topology")
    check = BRepAlgoAPI_Check(item)
    require(check.IsValid() and not check.HasErrors(), "short edges or self-intersection")


def one_solid(body):
    solids = list(subshapes(body, TopAbs_SOLID))
    require(len(solids) == 1, f"expected one connected solid, found {len(solids)}")
    result = TopoDS.Solid(solids[0])
    valid(result)
    for kind in (TopAbs_VERTEX, TopAbs_EDGE, TopAbs_FACE):
        require(sum(1 for _ in subshapes(result, kind)) == sum(1 for _ in subshapes(body, kind)),
                "loose geometry outside solid")
    return result


def bounds(body):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(body, box, False, False)
    return [*box.CornerMin().Coord(), *box.CornerMax().Coord()]


def metrics(body):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(body, props, 1e-10, True)
    volume, center, box = props.Mass(), list(props.CentreOfMass().Coord()), bounds(body)
    require(volume > 1e-12 and all(map(isfinite, [volume, *center, *box])), "non-positive or invalid volume")
    return dict(volume_mm3=volume, centroid_mm=center, bounds_mm=box, faces=sum(1 for _ in subshapes(body, TopAbs_FACE)))


def sketch(profile):
    """Line and three-point arc wire, fully checked in its local XY plane."""
    wire = BRepBuilderAPI_MakeWire()
    first = previous = gp_Pnt(*profile[0], 0)
    for index, entry in enumerate(profile[1:] + [profile[0]], 1):
        arc = type(entry) is dict
        end = gp_Pnt(*(entry["to"] if arc else entry), 0)
        if index == len(profile) and previous.IsEqual(first, 0.0):
            break
        require(previous.Distance(end) >= 1e-5, f"profile[{index}] coincident endpoints")
        if arc:
            mid = gp_Pnt(*entry["via"], 0)
            curve = GC_MakeArcOfCircle(previous, mid, end)
            require(curve.IsDone(), f"profile[{index}] invalid three-point arc")
            edge = BRepBuilderAPI_MakeEdge(curve.Value())
        else:
            edge = BRepBuilderAPI_MakeEdge(previous, end)
        require(edge.IsDone(), f"profile[{index}] invalid edge")
        wire.Add(edge.Edge())
        require(wire.IsDone(), f"profile[{index}] disconnected wire")
        previous = end
    require(wire.Wire().Closed(), "open profile")
    face = BRepBuilderAPI_MakeFace(wire.Wire(), True)
    require(face.IsDone(), "cannot form a planar face")
    result = face.Face()
    valid(result)
    return result


def fillet(base, radius, points):
    edges = []
    for edge in subshapes(base, TopAbs_EDGE):
        if not any(edge.IsSame(other) for other in edges):
            edges.append(TopoDS.Edge(edge))
    maker = BRepFilletAPI_MakeFillet(base)
    selected = set()
    for i, point in enumerate(points):
        vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*point)).Vertex()
        matches = []
        for j, edge in enumerate(edges):
            probe = BRepExtrema_DistShapeShape(vertex, edge)
            require(probe.IsDone(), "edge projection failed")
            if probe.Value() <= 1e-6:
                matches.append(j)
        require(len(matches) == 1, f"points[{i}] matched {len(matches)} edges, expected one")
        index = matches[0]
        require(index not in selected, "duplicate edge")
        selected.add(index)
        maker.Add(radius, edges[index])
        require(maker.Contour(edges[index]) > 0, f"points[{i}] cannot seed a fillet")
    maker.Build()
    require(maker.IsDone(), "fillet failed, check radius and selected edges")
    return maker.Shape()


def make(row, shapes):
    op = row["op"]
    if op in BOOLEAN:
        operation = BOOLEAN[op](shapes[row["base"]], shapes[row["tool"]])
        require(operation.IsDone(), "boolean operation failed")
        return operation.Shape()
    if op == "fillet":
        return fillet(shapes[row["base"]], row["radius"], row["points"])
    origin = gp_Pnt(*row.get("origin", [0, 0, 0]))
    axis = gp_Dir(*row.get("axis", [0, 0, 1]))
    if op == "transform":
        rot = gp_Trsf()
        rot.SetRotation(gp_Ax1(origin, axis), radians(row.get("angle", 0)))
        move = gp_Trsf()
        move.SetTranslation(gp_Vec(*row.get("shift", [0, 0, 0])))
        return BRepBuilderAPI_Transform(shapes[row["base"]], move.Multiplied(rot), True).Shape()
    if op == "cylinder":
        return BRepPrimAPI_MakeCylinder(gp_Ax2(origin, axis), row["radius"], row["height"]).Shape()

    x = gp_Dir(*row.get("x_dir", [1, 0, 0]))
    require(abs(x.Dot(axis)) <= 1e-10, "x_dir must be perpendicular to axis")
    if op == "box":
        return BRepPrimAPI_MakeBox(gp_Ax2(origin, axis, x), *row["size"]).Shape()

    face = sketch(row["profile"])
    placement = gp_Trsf()
    if op == "extrude":
        placement.SetDisplacement(gp_Ax3(), gp_Ax3(origin, axis, x))
        shape = BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, row["height"])).Shape()
    else:
        require(bounds(face)[0] >= -1e-9, "profile crosses the axis of revolution")
        placement.SetDisplacement(gp_Ax3(), gp_Ax3(origin, x.Crossed(axis), x))
        spin = gp_Ax1(gp_Pnt(), gp_Dir(0, 1, 0))
        shape = BRepPrimAPI_MakeRevol(face, spin, radians(row.get("angle", 360))).Shape()
    return BRepBuilderAPI_Transform(shape, placement, True).Shape()


def construct(rows):
    shapes, history = {}, []
    for i, row in enumerate(rows):
        name, op = row["id"], row["op"]
        try:
            body = one_solid(make(row, shapes))
            info = metrics(body)
            if op in BOOLEAN:
                before = metrics(shapes[row["base"]])["volume_mm3"]
                change = info["volume_mm3"] - before
                delta = change if op == "fuse" else -change
                require(delta > max(1e-12, 1e-11 * before), "no measurable boolean change to base")
            shapes[name] = body
            history.append(dict(resolved=row, **info))
        except Exception as exc:
            raise ValueError(f"features[{i}] {name!r} ({op}): {exc}") from exc
    return body, history


def step_bytes(body):
    # OCCT sends transfer statistics to its default console. Keep the CLI's
    # stdout a single JSON document. Restore every printer even on failure.
    with STEP_LOCK:
        printers = [(p, p.GetTraceLevel()) for p in Message.DefaultMessenger_s().Printers()
                    if isinstance(p, Message_PrinterOStream)]
        try:
            for printer, _ in printers:
                printer.SetTraceLevel(Message_Fail)
            out = BytesIO()
            writer = STEPControl_Writer()
            require(writer.Transfer(body, STEPControl_AsIs) == IFSelect_RetDone and
                    writer.WriteStream(out) == IFSelect_RetDone, "STEP transfer failed")
            return out.getvalue()
        finally:
            for printer, level in printers:
                printer.SetTraceLevel(level)


def round_trip(body, data):
    reader = STEPControl_Reader()
    require(reader.ReadStream("model.step", BytesIO(data)) == IFSelect_RetDone and
            reader.NbRootsForTransfer() == 1 and reader.TransferRoots() == 1, "incomplete STEP readback")
    restored = one_solid(reader.OneShape())
    common = BRepAlgoAPI_Common(body, restored)
    require(common.IsDone(), "STEP intersection failed")
    original, readback, overlap = metrics(body), metrics(restored), metrics(one_solid(common.Shape()))
    for measurement in (readback, overlap):
        require(isclose(original["volume_mm3"], measurement["volume_mm3"], rel_tol=1e-7, abs_tol=1e-12)
                and dist(original["bounds_mm"], measurement["bounds_mm"]) <= 1e-5
                and dist(original["centroid_mm"], measurement["centroid_mm"]) <= 1e-5,
                "STEP round-trip mismatch")
    return dict(**readback, intersection_mm3=overlap["volume_mm3"])
