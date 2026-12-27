"""World-space OCCT exchange, numerical predicates and direct topology checks."""
from contextlib import contextmanager
from io import BytesIO
import math
import re

from ..solid.bundle import _kernel
from .spec import check, require

k = _kernel()  # This module is imported only for an actual geometry request.

from OCP.BRep import BRep_Builder
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.collections import Sequence_TCollection_AsciiString
from OCP.StepData import StepData_UndefinedEntity
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
from OCP.TopoDS import TopoDS_Compound

EPS = 1e-5
ANG = 1e-7


def rnd(x):
    return round(x, 7) or 0.0


def xyz(v):
    return [rnd(x) for x in v]


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def plus(a, b, s=1):
    return tuple(x + s*y for x, y in zip(a, b, strict=True))


def scale(a, s):
    return tuple(s*x for x in a)


def sub(a, b):
    return plus(a, b, -1)


def unit(v):
    return scale(v, 1/math.hypot(*v))


def canonical(v):
    return v if next(x for x in v if abs(x) > 1e-8) > 0 else scale(v, -1)


def parallel(a, b):
    return min(math.dist(a, b), math.dist(a, scale(b, -1))) < ANG


def close(a, b):
    return math.isclose(a, b, abs_tol=1e-5, rel_tol=2e-8)


def station(p, a):
    return plus(p, a, -dot(p, a))


def state(body, p):
    return BRepClass3d_SolidClassifier(body, k.gp_Pnt(*p), 1e-7).State()


def _self_contained(data):
    require(data.lstrip().startswith(b"ISO-10303-21;") and data.rstrip().endswith(b"END-ISO-10303-21;")
            and b"\x00" not in data, "expected one text STEP Part 21 exchange")
    # STEPControl_Reader is fed a memory stream only. Reject separate references
    # even when a file also supplies enough local geometry for a partial import.
    tokens = re.sub(rb"/\*.*?\*/|'(?:''|[^']++)*'", b" ", data, flags=re.S).upper()
    require(not re.search(rb"\b(?:EXTERNAL_SOURCE|EXTERNALLY_DEFINED_[A-Z_]+|"
                          rb"DOCUMENT_FILE|APPLIED_EXTERNAL_IDENTIFICATION_ASSIGNMENT|"
                          rb"EXTERNAL_SOURCE_RELATIONSHIP|EXTERNAL_IDENTIFICATION_ASSIGNMENT|"
                          rb"DOCUMENT_REPRESENTATION_TYPE)\b", tokens + b" ")
            and not re.search(rb"\bREFERENCE\s*;", tokens)
            and tokens.count(b"ISO-10303-21;") == 2, "external or multiple STEP exchanges are unsupported")


@contextmanager
def _quiet_reader():
    """Message_Fail can still print on invalid input. Temporarily detach console sinks."""
    messenger = k.Message.DefaultMessenger_s()
    removed = []
    try:
        for printer in list(messenger.Printers()):
            if isinstance(printer, k.Message_PrinterOStream) and messenger.RemovePrinter(printer):
                removed.append(printer)
        yield
    finally:
        for printer in removed:
            messenger.AddPrinter(printer)


def read_solids(data):
    _self_contained(data)
    with k.STEP_LOCK, _quiet_reader():
        reader = k.STEPControl_Reader()
        require(reader.ReadStream("memory.step", BytesIO(data)) == k.IFSelect_RetDone, "invalid STEP stream")
        model = reader.StepModel()
        require(model is not None and model.NbEntities() > 0 and reader.WS().ModelCheckList().IsEmpty(True)
                and not any(isinstance(model.Entity(i+1), StepData_UndefinedEntity)
                            for i in range(model.NbEntities())), "incomplete or invalid STEP entities")
        length, angle, solid_angle = (Sequence_TCollection_AsciiString() for _ in range(3))
        reader.FileUnits(length, angle, solid_angle)
        units = {length.Value(i+1).ToCString().lower() for i in range(length.Length())}
        require(units and units <= {"millimetre", "millimeter", "mm"}, "millimetre STEP units required")
        roots = reader.NbRootsForTransfer()
        require(1 <= roots <= 256 and reader.TransferRoots() == roots, "incomplete STEP root transfer")
        process = reader.WS().TransferReader().TransientProcess()
        require(process.CheckList(True).IsEmpty(True), "STEP translation errors")
        group = reader.OneShape()
    require(not group.IsNull(), "empty STEP")
    for kind in (k.TopAbs_FACE, k.TopAbs_EDGE, k.TopAbs_VERTEX):
        require(not k.TopExp_Explorer(group, kind, k.TopAbs_SOLID).More(), "loose geometry outside solids")
    solids = [k.TopoDS.Solid(s) for s in k.subshapes(group, k.TopAbs_SOLID)]
    require(1 <= len(solids) <= 256, "expected 1..256 solid occurrences")
    require(sum(1 for _ in k.subshapes(group, k.TopAbs_FACE)) <= 12000, "too many faces")
    for solid in solids:
        k.valid(solid)
        require(max(map(abs, k.bounds(solid))) <= 1e6, "STEP coordinates out of range")
    return solids


def export(shapes):
    """Deterministic STEP bytes without a clock, global writer serial or occurrence serial."""
    if len(shapes) == 1:
        result = shapes[0]
    else:
        builder, result = BRep_Builder(), TopoDS_Compound()
        builder.MakeCompound(result)
        for shape in shapes:
            builder.Add(result, shape)
    data = k.step_bytes(result)
    data, n = re.subn(rb"(?<=FILE_NAME\('Open CASCADE Shape Model',')"
                      rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?=')", b"2000-01-01T00:00:00", data)
    require(n == 1, "unexpected OCCT STEP header")
    data = re.sub(rb"('Open CASCADE STEP translator [0-9.]+ )\d+(\.\d+)?'",
                  lambda m: m[1]+b"1"+(m[2] or b"")+b"'", data)
    numbers = iter(range(1, 10000))
    data = re.sub(rb"(?<=NEXT_ASSEMBLY_USAGE_OCCURRENCE\(')\d+(?=')",
                  lambda m: str(next(numbers)).encode(), data)
    # Writer wraps long product and occurrence records at a counter-dependent column.
    return re.sub(rb"(?m)^#\d+ = (?:NEXT_ASSEMBLY_USAGE_OCCURRENCE|PRODUCT)\([^;]+;",
                  lambda m: re.sub(rb"\s*\r?\n\s*", b"", m[0]), data)


def overlap(a, b):
    """Actual common volume. Face contact alone contributes zero."""
    op = k.BRepAlgoAPI_Common(a, b)
    check(op.IsDone() and not op.Shape().IsNull(), "INTERSECTION_UNCERTAIN")
    return sum(k.metrics(s)["volume_mm3"] for s in k.subshapes(op.Shape(), k.TopAbs_SOLID))


def boolean(base, tool, op):
    action = k.BOOLEAN[op](base, tool)
    check(action.IsDone() and not action.Shape().IsNull(), "BOOLEAN_FAILED")
    action.SimplifyResult(True, True)
    try:
        return k.one_solid(action.Shape())
    except (RuntimeError, ValueError):
        check(False, "TOPOLOGY_LOST")


def inside(body, point):
    return state(body, point) == TopAbs_IN


def outside(body, point):
    return state(body, point) == TopAbs_OUT
