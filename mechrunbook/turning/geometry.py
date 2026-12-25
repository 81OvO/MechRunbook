"""Exact revolution and STEP face checks, loaded on demand."""
from io import BytesIO
from math import degrees, dist, fsum, hypot, isclose, pi

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_VERTEX
from OCP.TopoDS import TopoDS

from ..agent.cli import _digest
from ..solid import kernel
from ..solid.bundle import _signature
from ..solid.spec import require


def _surface(face):
    """Recover x and actual radii independently of edge order and seam placement."""
    adapter = BRepAdaptor_Surface(face)
    vertices = set()
    for item in kernel.subshapes(face, TopAbs_VERTEX):
        x, y, z = BRep_Tool.Pnt_s(TopoDS.Vertex(item)).Coord()
        vertices.add((x, hypot(y, z)))
    kind = adapter.GetType()
    if kind == GeomAbs_Plane:
        direction = adapter.Plane().Axis().Direction()
        require(abs(direction.X()) > 1-1e-10, "inclined STEP plane")
        if len(vertices) == 1:  # a disc has a circular boundary, no vertex at its centre
            vertices.add((next(iter(vertices))[0], 0.0))
        detail = dict(kind="plane")
    else:
        require(abs(adapter.LastUParameter()-adapter.FirstUParameter()-2*pi) < 1e-8,
                "partial STEP surface of revolution")
        if kind == GeomAbs_Cone:
            surface = adapter.Cone()
            angle = abs(degrees(surface.SemiAngle()))
            require(abs(angle-45) < 1e-7, "wrong STEP chamfer angle")
            detail = dict(kind="cone", angle_deg=round(angle, 8))
        else:
            require(kind == GeomAbs_Cylinder, "unexpected STEP surface type")
            surface = adapter.Cylinder()
            detail = dict(kind="cylinder", diameter_mm=round(2*surface.Radius(), 8))
        axis = surface.Axis()
        require(abs(axis.Direction().X()) > 1-1e-10 and
                hypot(axis.Location().Y(), axis.Location().Z()) < 1e-6, "off-axis STEP feature")
    require(len(vertices) == 2, "unexpected STEP face boundaries")
    return dict(detail, endpoints_xr_mm=[list(point) for point in sorted(vertices)])


def _readback(step, profile, tags):
    reader = STEPControl_Reader()
    require(reader.ReadStream("part.step", BytesIO(step)) == IFSelect_RetDone and
            reader.NbRootsForTransfer() == 1 and reader.TransferRoots() == 1, "STEP readback failed")
    restored = kernel.one_solid(reader.OneShape())
    faces = [_surface(TopoDS.Face(f)) for f in kernel.subshapes(restored, TopAbs_FACE)]
    records, volumes = {}, []
    for tag, a, b in zip(tags, profile, profile[1:]+profile[:1], strict=True):
        if tag is None:
            continue
        (x0, r0), (x1, r1) = a, b
        volumes.append(pi*(x1-x0)*(r0*r0+r0*r1+r1*r1)/3)
        kind = "plane" if x0 == x1 else "cylinder" if r0 == r1 else "cone"
        matches = [face for face in faces if face["kind"] == kind and all(
            dist(p, q) <= 1e-6 for p, q in zip(sorted([a, b]), face["endpoints_xr_mm"], strict=True))]
        require(len(matches) == 1, f"missing or ambiguous STEP feature {tag}")
        face = matches[0]
        if kind == "cylinder":
            require(abs(face["diameter_mm"]-2*r0) <= 1e-6, f"incorrect STEP diameter {tag}")
        faces.remove(face)
        records[tag] = face
    require(not faces, "unaccounted STEP faces")
    return records, fsum(volumes)


def construct(report, stored=None):
    profile = report["profile"]
    axis = gp_Ax1(gp_Pnt(), gp_Dir(1, 0, 0))
    body = kernel.one_solid(BRepPrimAPI_MakeRevol(kernel.sketch(profile), axis).Shape())
    step = kernel.step_bytes(body)
    if stored is not None:
        require(abs(stored.stat().st_size - len(step)) < 64, "STEP length mismatch")
        old = stored.read_bytes()
        require(_signature(old) == _signature(step), "STEP differs from reconstructed part")
        step = old
    restored = kernel.round_trip(body, step)
    features, volume = _readback(step, profile, report["edge_features"])
    require(isclose(volume, restored["volume_mm3"], rel_tol=1e-7, abs_tol=1e-10),
            "STEP volume differs from integrated meridian")
    return step, dict(ocp=kernel.OCP.__version__, readback=restored, step_sha256=_digest(step),
                      axis="+X", features=features, integrated_volume_mm3=volume)
