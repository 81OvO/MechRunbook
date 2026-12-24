"""Recognize a square flange and single-flat drive in one solid STEP motor.

Uses analytic faces and their shared edges. All distances are millimetres.
Requires the optional cadquery-ocp-novtk 8 bindings, no CAD application.
"""
import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from math import acos, dist, hypot, isclose, pi, sqrt, tau
from pathlib import Path
from tempfile import TemporaryDirectory

import OCP
from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.GProp import GProp_GProps
from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Cylinder, GeomAbs_Plane
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID, TopAbs_VERTEX, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

EPS = 1e-5
ANGLE = 1e-7


class Rejected(ValueError):
    """A feature contract could not be established."""


def need(condition, reason):
    if not condition:
        raise Rejected(reason)


def subshapes(shape, kind):
    it = TopExp_Explorer(shape, kind)
    while it.More():
        yield it.Current()
        it.Next()


def volume(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return props.Mass()


def bounds(shape):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    return (*coords(box.CornerMin()), *coords(box.CornerMax()))


def coords(point):
    return point.X(), point.Y(), point.Z()


def one_solid(shape):
    solids = list(subshapes(shape, TopAbs_SOLID))
    need(len(solids) <= 1, "ambiguous input: multiple solids")
    need(solids and BRepCheck_Analyzer(shape).IsValid(), "missing or invalid solid")
    solid = solids[0]
    need(volume(solid) > 0 and all(
        sum(1 for _ in subshapes(shape, kind)) == sum(1 for _ in subshapes(solid, kind))
        for kind in (TopAbs_FACE, TopAbs_EDGE, TopAbs_VERTEX)), "loose geometry or non-positive solid")
    return solid


def read_step(path):
    reader = STEPControl_Reader()
    need(reader.ReadFile(str(path)) == IFSelect_RetDone, "STEP read failed")
    roots = reader.NbRootsForTransfer()
    need(roots and reader.TransferRoots() == roots, "incomplete STEP transfer")
    return one_solid(reader.OneShape())


def write_step(path, shape):
    writer = STEPControl_Writer()
    need(writer.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone and
         writer.Write(str(path)) == IFSelect_RetDone, "STEP export failed")


def faces(solid):
    for index, shape in enumerate(subshapes(solid, TopAbs_FACE), 1):
        face = TopoDS.Face(shape)
        yield index, face, BRepAdaptor_Surface(face)


def normal(face, surface):
    n = surface.Plane().Axis().Direction()
    if face.Orientation() == TopAbs_REVERSED:
        n.Reverse()
    return n


def transform(solid, frame):
    move = gp_Trsf()
    move.SetTransformation(frame)
    return BRepBuilderAPI_Transform(solid, move, True).Shape()


@dataclass
class Bore:
    face_id: int
    centre: gp_Pnt
    radius: float
    depth: float


def bore_rims(face, n, bores):
    for rim in subshapes(face, TopAbs_EDGE):
        curve = BRepAdaptor_Curve(TopoDS.Edge(rim))
        if curve.GetType() != GeomAbs_Circle or abs(
                curve.LastParameter() - curve.FirstParameter() - tau) > ANGLE:
            continue
        for idx, wall, surf in bores:
            if not any(rim.IsSame(edge) for edge in subshapes(wall, TopAbs_EDGE)):
                continue
            axis = surf.Cylinder().Axis().Direction()
            if n.IsParallel(axis, ANGLE) and abs(
                    surf.LastUParameter() - surf.FirstUParameter() - tau) < ANGLE:
                ring = curve.Circle()
                yield Bore(idx, ring.Location(), ring.Radius(),
                           surf.LastVParameter() - surf.FirstVParameter())


def square(holes):
    need(len(holes) == 4, "expected four circular bores on one face")
    first = holes[0]
    need(all(abs(h.radius - first.radius) < EPS and abs(h.depth - first.depth) < EPS
             for h in holes), "unequal bore radius or depth")
    centre = gp_Pnt(*(sum(q) / 4 for q in zip(*(coords(h.centre) for h in holes))))
    lengths = sorted(a.centre.Distance(b.centre) for i, a in enumerate(holes) for b in holes[:i])
    pitch = lengths[0]
    need(pitch > 2 * first.radius and all(abs(x - y) < EPS for x, y in zip(
        lengths, [pitch] * 4 + [pitch * sqrt(2)] * 2)), "non-square hole pattern")
    return centre, pitch


def match(solid, plane_id, plane, holes, n):
    # A pilot recess contributes one extra, larger concave rim at the centre.
    recess = max(holes, key=lambda hole: hole.radius) if len(holes) == 5 else None
    if recess:
        holes = [h for h in holes if h is not recess]
    origin, pitch = square(holes)
    if recess:
        need(recess.centre.Distance(origin) < EPS and recess.radius > holes[0].radius,
             "unexpected extra bore")
    # One perimeter, one central register and four fastener openings.
    need(sum(1 for _ in subshapes(plane, TopAbs_WIRE)) == 6,
         "unexpected mounting-face openings")
    # A square alone leaves four possible clockings. Only the flat resolves them.
    radial = gp_Dir(gp_Vec(origin, holes[0].centre))
    frame = gp_Ax3(origin, n, radial)
    tmp = transform(solid, frame)
    end = bounds(tmp)[5]
    bosses, shafts, flats = [], [], []
    for idx, face, surface in faces(tmp):
        if surface.GetType() == GeomAbs_Cylinder and face.Orientation() != TopAbs_REVERSED:
            cyl = surface.Cylinder()
            p = cyl.Location()
            if not cyl.Axis().Direction().IsParallel(gp_Dir(0, 0, 1), ANGLE) or hypot(p.X(), p.Y()) > EPS:
                continue
            radius = cyl.Radius()
            _, _, z0, _, _, z1 = bounds(face)
            if (z0 <= EPS < z1 and radius < pitch / sqrt(2) - holes[0].radius
                    and abs(surface.LastUParameter() - surface.FirstUParameter() - tau) < ANGLE):
                bosses.append((idx, radius, z1))
            if z0 > EPS and abs(z1 - end) <= EPS:
                shafts.append((idx, radius, z0))
        elif surface.GetType() == GeomAbs_Plane:
            flat = normal(face, surface)
            _, _, z0, _, _, z1 = bounds(face)
            if abs(flat.Z()) < ANGLE and abs(z1 - end) < EPS and z0 > EPS:
                flats.append((idx, flat, z0))
    need(len(bosses) == 1, "missing or ambiguous locating boss")
    need(len(shafts) == 1, "missing or ambiguous projecting shaft")
    need(len(flats) == 1, "missing or ambiguous shaft flat")
    boss_id, boss_r, height = bosses[0]
    shaft_id, radius, start = shafts[0]
    flat_id, direction, flat_start = flats[0]
    need(abs(start - height) <= EPS and radius < boss_r and
         start <= flat_start + EPS < end, "incompatible shaft shoulder")
    # Convert the normal back to the input frame before aligning the whole solid.
    inverse = gp_Trsf()
    inverse.SetTransformation(frame)
    x = direction.Transformed(inverse.Inverted())
    aligned = gp_Ax3(origin, n, x)
    move = gp_Trsf()
    move.SetTransformation(aligned)
    points = sorted((list(coords(h.centre.Transformed(move))[:2]) for h in holes),
                    key=lambda xy: (xy[0] > 0, xy[1] > 0))
    want = [(a, b) for a in (-pitch / 2, pitch / 2) for b in (-pitch / 2, pitch / 2)]
    need(all(dist(a, b) < EPS for a, b in zip(points, want)), "flat misaligned with square flange")
    result = transform(solid, aligned)
    flat = next(face for idx, face, _ in faces(result) if idx == flat_id)
    offset, ymin, _, xmax, ymax, _ = bounds(flat)
    need(0 < offset < radius and abs(offset - xmax) < EPS, "invalid flat depth")
    chord = sqrt(radius**2 - offset**2)
    need(abs(ymin + chord) < EPS and abs(ymax - chord) < EPS, "invalid shaft chord")
    x0, y0, z0, x1, y1, _ = bounds(result)
    return result, dict(
        shaft_radius=radius, shaft_start=start, shaft_end=end, shaft_flat_x=offset,
        shaft_flat_start=flat_start, boss_radius=boss_r, boss_height=height,
        body_depth=-z0, half_width=max(-x0, x1), half_height=max(-y0, y1),
        hole_pitch=pitch, hole_radius=holes[0].radius, hole_depth=holes[0].depth,
        holes_xy=points, origin=coords(origin), z_axis=coords(n), x_axis=coords(x),
        faces=dict(mount=plane_id, bores=[b.face_id for b in holes],
                   boss=boss_id, shaft=shaft_id, flat=flat_id))


def recognize(solid):
    topology = list(faces(solid))
    bores = [(i, f, s) for i, f, s in topology if s.GetType() == GeomAbs_Cylinder
             and f.Orientation() == TopAbs_REVERSED]
    matches, failures = [], []
    for idx, face, surface in topology:
        if surface.GetType() != GeomAbs_Plane:
            continue
        n = normal(face, surface)
        holes = list(bore_rims(face, n, bores))
        if len(holes) >= 3:
            try:
                matches.append(match(solid, idx, face, holes, n))
            except Rejected as exc:
                failures.append(f"face {idx}: {exc}")
    need(matches, "no matching flange: " + (", ".join(failures) or "missing bore rims"))
    need(len(matches) == 1, "ambiguous flange candidates")
    return matches[0]


def split(solid, fit):
    size = max(fit["half_width"], fit["half_height"]) + 1
    tool = BRepPrimAPI_MakeBox(gp_Pnt(-size, -size, fit["shaft_start"]),
                               gp_Pnt(size, size, fit["shaft_end"] + 1)).Shape()
    housing = one_solid(BRepAlgoAPI_Cut(solid, tool).Shape())
    rotor = one_solid(BRepAlgoAPI_Common(solid, tool).Shape())
    r, x = fit["shaft_radius"], fit["shaft_flat_x"]
    segment = r**2 * acos(x/r) - x * sqrt(r**2 - x**2)
    expected = (pi * r**2 * (fit["shaft_end"] - fit["shaft_start"]) -
                segment * (fit["shaft_end"] - fit["shaft_flat_start"]))
    need(isclose(volume(rotor), expected, rel_tol=1e-7), "rotor volume disagrees with D-profile")
    need(isclose(volume(housing) + volume(rotor), volume(solid), rel_tol=1e-8),
         "split changed the volume")
    return housing, rotor


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def clean(value):
    if isinstance(value, float):
        return round(value, 10) or 0.0
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, dict):
        return {key: clean(v) for key, v in value.items()}
    return value


def derive(source):
    sha = digest(source)
    solid = read_step(source)
    aligned, fit = recognize(solid)
    parts = split(aligned, fit)
    fit.update(source_sha256=sha, source_volume_mm3=volume(solid),
               source_faces=len(list(faces(solid))), ocp=OCP.__version__, units="mm")
    return fit, dict(zip(("housing", "rotor"), parts))


def check_parts(source, folder, fit, parts):
    for name, part in parts.items():
        target = folder / (name + ".step")
        before = digest(target)
        restored = read_step(target)
        common = BRepAlgoAPI_Common(part, restored)
        need(common.IsDone() and isclose(volume(common.Shape()), volume(part), rel_tol=1e-8)
             and isclose(volume(restored), volume(part), rel_tol=1e-8)
             and dist(bounds(restored), bounds(part)) < EPS, "STEP round-trip mismatch")
        need(before == digest(target), "STEP changed during check")
        fit[name + "_sha256"] = before
        fit[name + "_volume_mm3"] = volume(restored)
        fit[name + "_faces"] = len(list(faces(restored)))
    need(digest(source) == fit["source_sha256"], "source changed during matching")
    return clean(fit)


def encode(fit):
    return json.dumps(fit, indent=2, allow_nan=False) + "\n"


def verify(source, destination):
    """Independently derive the split and check both STEP files against it."""
    fit = check_parts(source, destination, *derive(source))
    need((destination / "fit.json").read_text(encoding="utf-8") == encode(fit),
         "feature record, hashes or kernel version changed")
    return fit


def prepare(source, destination):
    need(not destination.exists(), "output must be a new directory")
    fit, parts = derive(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "stage"
        stage.mkdir()
        for name, part in parts.items():
            write_step(stage / (name + ".step"), part)
        fit = check_parts(source, stage, fit, parts)
        (stage / "fit.json").write_text(encode(fit), encoding="utf-8")
        stage.rename(destination)
    return fit


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true",
                        help="check existing files using the original STEP, without writing")
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        receipt = (verify if args.verify else prepare)(args.source, args.destination)
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(1, f"REJECTED {error}\n")
    print("PASS", receipt["source_sha256"])

