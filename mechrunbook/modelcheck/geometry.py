"""OCCT measurement of unlabelled STEP bodies. Loaded only for actual geometry."""
from collections import Counter
from io import BytesIO
from itertools import count
from math import dist, hypot, isfinite, pi
import re

from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher, List_TopoDS_Shape
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.TopAbs import (TopAbs_COMPOUND, TopAbs_COMPSOLID, TopAbs_FORWARD, TopAbs_REVERSED,
                        TopAbs_SHELL, TopAbs_WIRE)
from OCP.TopExp import TopExp
from OCP.TopoDS import TopoDS_Compound, TopoDS_Iterator

from ..solid import kernel as k
from .spec import (IDENTITY, LENGTH, LIMITS, MAX_BODIES, MAX_STEP, ZERO, cross, dot, require, sub)


class Pending(Exception):
    """The requested inference could not be made within the computational scope."""


class Budget:
    def __init__(self, override):
        self.limits = {**LIMITS, **override}
        self.used = dict.fromkeys(self.limits, 0)

    def charge(self, key, n=1):
        if self.used[key]+n > self.limits[key]:
            raise Pending("BUDGET_" + key.upper())
        self.used[key] += n


def group(bodies):
    if len(bodies) == 1:
        return bodies[0]
    builder, obj = BRep_Builder(), TopoDS_Compound()
    builder.MakeCompound(obj)
    for shape in bodies:
        builder.Add(obj, shape)
    return obj


def transform(body, instance, *, inverse=False):
    tr = k.gp_Trsf()
    xyz = instance.get("xyz_mm", ZERO)
    rot = instance.get("rotation", IDENTITY)
    tr.SetValues(*(v for row, t in zip(rot, xyz) for v in (*row, t)))
    if inverse:
        tr.Invert()
    return k.BRepBuilderAPI_Transform(body, tr, True).Shape()


def export(bodies):
    data = k.step_bytes(group(bodies))
    require(len(data) <= MAX_STEP, "composed file exceeds size limit")
    # Normalize only the writer's timestamp and per-process serials on *new* output.
    data, n = re.subn(rb"(?<=FILE_NAME\('Open CASCADE Shape Model',')"
                      rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?=')", b"2000-01-01T00:00:00", data)
    require(n == 1, "unsupported STEP writer header")
    data = re.sub(rb"('Open CASCADE STEP translator [0-9.]+ )\d+((?:\.\d+)*')", rb"\g<1>1\2", data)
    serial = count(1)
    return re.sub(rb"(?<=NEXT_ASSEMBLY_USAGE_OCCURRENCE\(')\d+(?=')",
                  lambda _: str(next(serial)).encode(), data)


def _leaves(shape, level=0):
    require(level <= 32 and not shape.IsNull(), "invalid assembly nesting")
    kind = shape.ShapeType()
    if kind == k.TopAbs_SOLID:
        yield shape
        return
    require(kind in (TopAbs_COMPOUND, TopAbs_COMPSOLID), "loose geometry outside solids")
    it = TopoDS_Iterator(shape)
    require(it.More(), "empty STEP component")
    while it.More():
        yield from _leaves(it.Value(), level+1)
        it.Next()


def read_step(data, budget):
    require(0 < len(data) <= MAX_STEP and data.lstrip().startswith(b"ISO-10303-21;") and
            data.rstrip().endswith(b"END-ISO-10303-21;") and data.count(b"END-ISO-10303-21;") == 1,
            "expected one complete STEP exchange file")
    with k.STEP_LOCK:
        # Invalid files can send diagnostics even at Message_Fail level.
        # Preserve a single JSON result on stdout and restore local printers.
        messenger = k.Message.DefaultMessenger_s()
        writers = [p for p in messenger.Printers() if isinstance(p, k.Message_PrinterOStream)]
        try:
            for p in writers:
                messenger.RemovePrinter(p)
            rd = k.STEPControl_Reader()
            require(rd.ReadStream("input.step", BytesIO(data)) == k.IFSelect_RetDone, "STEP read failed")
            require(rd.WS().ModelCheckList(True).IsEmpty(True), "STEP model errors")
            rd.SetSystemLengthUnit(1.0)
            roots = rd.NbRootsForTransfer()
            require(0 < roots <= MAX_BODIES and rd.TransferRoots() == roots, "incomplete STEP transfer")
            require(rd.WS().TransferReader().LastCheckList().IsEmpty(True), "STEP transfer errors")
            tree = rd.OneShape()
        finally:
            for p in writers:
                messenger.AddPrinter(p)
    return inspect(_leaves(tree), budget)


def _map(shape, kind):
    unique = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapes_s(shape, kind, unique)
    return unique


def topology(body):
    shells = list(k.subshapes(body, TopAbs_SHELL))
    require(shells and all(BRep_Tool.IsClosed_s(s) for s in shells), "open or absent shell")
    v = _map(body, k.TopAbs_VERTEX).Extent()
    edges = _map(body, k.TopAbs_EDGE)
    e = edges.Extent()
    degenerate = sum(BRep_Tool.Degenerated_s(k.TopoDS.Edge(edges.FindKey(i))) for i in range(1, e+1))
    f = _map(body, k.TopAbs_FACE).Extent()
    w = _map(body, TopAbs_WIRE).Extent()
    # A face with n inner wires contributes 1-n. Collapsed edges do not count.
    return dict(shells=len(shells), vertices=v, edges=e, collapsed_edges=degenerate,
                faces=f, wires=w, euler=v-(e-degenerate)+2*f-w)


def surface_data(shape):
    props = k.GProp_GProps()
    k.BRepGProp.SurfaceProperties_s(shape, props, 1e-9)
    require(props.Mass() > 0 and isfinite(props.Mass()), "invalid surface area")
    return props


def describe_faces(body):
    kinds, cylinders, planes = Counter(), [], []
    for idx, f in enumerate(k.subshapes(body, k.TopAbs_FACE), 1):
        face = k.TopoDS.Face(f)
        require(face.Orientation() in (TopAbs_FORWARD, TopAbs_REVERSED), "unsupported internal face")
        s = BRepAdaptor_Surface(face)
        kind = s.GetType()
        kinds[kind.name.removeprefix("GeomAbs_")] += 1
        if kind not in (GeomAbs_Cylinder, GeomAbs_Plane):
            continue
        prop = surface_data(face)
        area = prop.Mass()
        surf = s.Cylinder() if kind == GeomAbs_Cylinder else s.Plane()
        sign = (1 if surf.Position().Direct() else -1) * (1 if face.Orientation() == TopAbs_FORWARD else -1)
        axis = surf.Axis()
        direction = axis.Direction().Coord()
        if kind == GeomAbs_Cylinder:
            origin = axis.Location().Coord()
            a, b = s.FirstVParameter(), s.LastVParameter()
            ends = [[x+t*y for x, y in zip(origin, direction)] for t in (a, b)]
            full_area = 2*pi*surf.Radius()*(b-a)
            full = (s.LastUParameter()-s.FirstUParameter() >= 2*pi-1e-8 and
                    abs(area-full_area) <= 1e-8*full_area and _map(face, TopAbs_WIRE).Extent() == 1)
            cylinders.append(dict(face=idx, role="shaft" if sign > 0 else "bore", diameter_mm=2*surf.Radius(),
                                  start_mm=ends[0], end_mm=ends[1], area_mm2=area, complete=full))
        else:
            planes.append(dict(face=idx, normal=[sign*x for x in direction],
                               centroid_mm=list(prop.CentreOfMass().Coord()), area_mm2=area))
    return dict(surface_types=dict(kinds), cylinders=cylinders, planes=planes)


def inspect(shapes, budget):
    result = []
    for raw in shapes:
        require(len(result) < MAX_BODIES, "too many solids")
        faces = sum(1 for _ in k.subshapes(raw, k.TopAbs_FACE))
        require(0 < faces <= 4096, "unsupported face count")
        budget.charge("faces", faces)
        body = k.one_solid(raw)
        m = k.metrics(body)
        require(max(map(abs, m["bounds_mm"])) <= 1e6, "geometry outside supported coordinates")
        m.update(topology=topology(body), area_mm2=surface_data(body).Mass(), **describe_faces(body))
        result.append((body, m))
    require(result, "no solid bodies")
    return result


def orientation_witness(shapes):
    """Two noncollinear intrinsic vectors preclude proper rotational symmetry.

    A rotation preserving the body fixes both centroids and commutes with the
    central inertia tensor. The area-centroid offset and its inertia image
    therefore give a sufficient, deliberately conservative uniqueness test.
    """
    shape = group(shapes)
    p = k.GProp_GProps()
    k.BRepGProp.VolumeProperties_s(shape, p, 1e-10, True)
    offset = sub(surface_data(shape).CentreOfMass().Coord(), p.CentreOfMass().Coord())
    matrix = p.MatrixOfInertia()
    trace = sum(matrix.Value(i, i) for i in range(1, 4))
    require(trace > 0, "invalid inertia")
    image = [dot([matrix.Value(i, j) for j in range(1, 4)], offset)/trace for i in range(1, 4)]
    length = hypot(*offset)
    span = k.bounds(shape)
    threshold = max(10*LENGTH, dist(span[:3], span[3:])*1e-6)
    altitude = hypot(*cross(offset, image))/length if length else 0
    return dict(offset_mm=length, transverse_mm=altitude, threshold_mm=threshold,
                status="OK" if min(length, altitude) > threshold else "UNVERIFIED")


def _arg(shape):
    seq = List_TopoDS_Shape()
    seq.Append(shape)
    return seq


def possible_overlap(a, b):
    """Only a positive intersection of the two bounds can enclose a volume."""
    return all(min(a[i+3], b[i+3]) > max(a[i], b[i]) for i in range(3))


def boolean(kind, a, b, budget):
    budget.charge("booleans")
    try:
        op = k.BOOLEAN[kind]()
        op.SetArguments(_arg(a))
        op.SetTools(_arg(b))
        op.SetNonDestructive(True)
        op.SetRunParallel(False)
        op.Build()
        if not op.IsDone() or op.Shape().IsNull() or not k.BRepCheck_Analyzer(op.Shape()).IsValid():
            raise Pending("BOOLEAN_UNRESOLVED")
        pieces = list(k.subshapes(op.Shape(), k.TopAbs_SOLID))
        volume = sum(k.metrics(piece)["volume_mm3"] for piece in pieces)
        return pieces, volume
    except Exception as exc:
        raise Pending("BOOLEAN_UNRESOLVED") from exc


def distance(a, b, budget):
    budget.charge("distances")
    probe = k.BRepExtrema_DistShapeShape(a, b)
    if not probe.IsDone() or not isfinite(probe.Value()):
        raise Pending("DISTANCE_UNRESOLVED")
    return probe.Value()
