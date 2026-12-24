"""Audit a strict position run, then sweep the nominal ServoAxis analytic solids."""
from argparse import ArgumentParser
from fractions import Fraction as Q
from hashlib import sha256
from itertools import combinations, product
import json
import math
from pathlib import Path
import runpy
import sys
from typing import NamedTuple

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from mechrunbook.agent.cli import _read
from mechrunbook.verification import clearance

position = runpy.run_path(str(Path(__file__).with_name("position.py")))
ax, need = position["ax"], position["need"]


class Prism(NamedTuple):
    z0: int
    z1: int
    speed: int             # dz/dq, q in mm
    vertices: tuple = ()   # CCW convex polygon, or empty for a disk/annulus
    bore: Q = 0
    radius: Q = 0


def box(x0, x1, y0, y1, z0, z1, speed=0, bore=0):
    return Prism(z0, z1, speed, ((x0,y0),(x1,y0),(x1,y1),(x0,y1)), bore)


# Axis.cs and AxisAssembly.cs. Each tuple is a union of interior-disjoint
# extrusions. Circular sections below all share the world Z axis.
def body(stem, x, z):
    if stem == "GuideRail":
        return [box(x-7, x+7, -33, -20, z, z+220)]
    if stem == "Slider":
        return [box(x-11, x+11, -20, 16, z, z+48, 1),
                box(x-11, x-7, -26, -20, z, z+48, 1),
                box(x+7, x+11, -26, -20, z, z+48, 1)]
    need(x == 0, "unexpected axis offset")
    if stem == "Table":
        return [box(-55, 55, 16, 26, z, z+60, 1)]
    if stem == "BallNut":
        return [box(-16, 16, -14, 16, z, z+26, 1, Q(81,10))]
    if stem == "BasePlate":
        return [box(-60, 60, -43, -33, z, z+318)]
    if stem in ("DriveBearing", "EndBearing"):
        return [box(-22, 22, -33, 18, z, z+12, bore=8)]
    if stem == "ServoMotor":
        return [Prism(z, z+60, 0, ((-30,-33),(30,-33),(30,26),(26,30),(-26,30),(-30,26)), 8)]
    if stem == "MotorShaft":
        return [Prism(z, z+72, 0, radius=8)]
    if stem == "Coupling":
        return [Prism(z, z+20, 0, bore=8, radius=14)]
    need(stem == "BallScrew", "unsupported solid")
    return [Prism(z-26,z,0,radius=8), Prism(z,z+4,0,radius=12), Prism(z+4,z+220,0,radius=8)]


def edges(poly):
    return zip(poly, poly[1:] + poly[:1])


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1]


def sub(a, b):
    return a[0]-b[0], a[1]-b[1]


def dist2(p, a, b):
    """Squared point-to-segment distance with clamped projection."""
    v, w = sub(b,a), sub(p,a)
    u = min(1, max(0, Q(dot(w,v), dot(v,v))))
    return (w[0]-u*v[0])**2 + (w[1]-u*v[1])**2


def supports(poly, points):
    for a, b in edges(poly):
        n = b[1]-a[1], a[0]-b[0]
        yield min(dot(sub(p,a), n) for p in points)


def radial(p):
    """Squared radial interval of material. Bores must be strictly internal."""
    if not p.vertices:
        need(0 <= p.bore < p.radius, "invalid annulus")
        return p.bore**2, p.radius**2
    poly = p.vertices
    inside = max(supports(poly, [(0,0)])) <= 0
    edge = min(dist2((0,0),a,b) for a,b in edges(poly))
    need(not p.bore or inside and edge > p.bore**2, "invalid bore")
    return p.bore**2 if inside else edge, max(dot(v,v) for v in poly)


def lateral(a, b):
    """Return sign (-1 overlap, 0 touch, +1 apart) and nonnegative distance."""
    if not a.vertices or not b.vertices:
        lo, hi = radial(a)
        l, h = radial(b)
        inner, outer = max(lo,l), min(hi,h)
        if inner <= outer:
            return (-1 if inner < outer else 0), 0
        return 1, float(inner-outer)/(math.sqrt(inner)+math.sqrt(outer))
    # For this family only, both bored polygons contain a complete common ring,
    # and every unbored prism avoids the bore. Therefore SAT on outer edges
    # gives both the correct sign and the correct boundary for the distance.
    if a.bore and b.bore:
        radial(a)
        radial(b)
        r = max(a.bore,b.bore)
        need(all(dist2((0,0),u,v) > r*r for p in (a,b) for u,v in edges(p.vertices)),
             "unsupported bore overlap")
        return -1, 0
    if a.bore or b.bore:
        drilled, solid = (a,b) if a.bore else (b,a)
        radial(drilled)
        need(radial(solid)[0] > drilled.bore**2, "unresolved material inside a bore")
    u, v = a.vertices, b.vertices
    sep = max(max(supports(u,v)), max(supports(v,u)))
    if sep <= 0:
        return (-1 if sep < 0 else 0), 0
    return 1, math.sqrt(min(dist2(p,s,t) for x,y in ((u,v),(v,u)) for p in x for s,t in edges(y)))


def pair(a, b, lower, upper):
    """Closest approach and one witness over a closed travel interval."""
    need(lower <= upper and a.z0 < a.z1 and b.z0 < b.z1, "invalid extrusion or stroke")
    sign, xy = lateral(a,b)
    # Axial interiors intersect iff u < (va-vb)*q < v.
    u, v = b.z0-a.z1, b.z1-a.z0
    speed = a.speed-b.speed
    if speed:
        first,last = sorted([Q(u,speed),Q(v,speed)])
        lo,hi = max(lower,first),min(upper,last)
        q = Q(lo+hi,2) if lo <= hi else (upper if upper < first else lower)
    else:
        q = lo = lower
        hi = upper
    dz = max(u-speed*q, speed*q-v)
    kind = "SEPARATE" if sign > 0 or dz > 0 else (
        "PENETRATION" if sign < 0 and dz < 0 else "CONTACT")
    row = dict(kind=kind, q_mm=float(q), gap_mm=math.hypot(xy,max(0,dz)))
    if kind == "CONTACT":
        row["contact_mm"] = [float(lo),float(hi)]
    if kind == "PENETRATION":
        row["axial_overlap_mm"] = float(min(a.z1+speed*q,b.z1)-max(a.z0+speed*q,b.z0))
    return row


def sweep(solids, lower, upper):
    pairs = []
    count = 0
    for a,b in combinations(sorted(solids), 2):
        witnesses = []
        for (i,x),(j,y) in product(enumerate(solids[a]),enumerate(solids[b])):
            witnesses.append(dict(pair(x,y,lower,upper), pieces=[i,j]))
        count += len(witnesses)
        worst = min(witnesses, key=lambda r: (r["kind"] != "PENETRATION", r["kind"] == "SEPARATE", r["gap_mm"]))
        pairs.append(dict(worst, ids=[a,b]))
    counts = {k:sum(p["kind"] == k for p in pairs) for k in ("PENETRATION","CONTACT","SEPARATE")}
    return dict(status="FAIL" if counts["PENETRATION"] else "PASS", stroke_mm=[lower,upper],
                occurrences=len(solids), piece_pairs=count, pair_count=len(pairs),
                counts=counts, pairs=pairs, min_gap_mm=min(p["gap_mm"] for p in pairs),
                min_separated_gap_mm=min((p["gap_mm"] for p in pairs if p["kind"]=="SEPARATE"), default=None),
                isolated_contacts=[p for p in pairs if p["kind"] == "CONTACT"
                                   and p["contact_mm"][0] == p["contact_mm"][1]])


def properties(shapes):
    """Independent world-space centroid and volume from the actual sweep primitives."""
    moments = [0.0]*3
    volume = 0
    for p in shapes:
        mx = my = area = 0
        if p.vertices:
            for (x,y),(u,v) in edges(p.vertices):
                cross = x*v-u*y
                area += cross/2
                mx += (x+u)*cross/6
                my += (y+v)*cross/6
        else:
            area = math.pi*p.radius**2
        area -= math.pi*p.bore**2
        h = p.z1-p.z0
        volume += area*h
        moments[0] += mx*h
        moments[1] += my*h
        moments[2] += area*h*(p.z0+p.z1)/2
    return volume, [m/volume for m in moments]


FEATURES = {"BallScrew":["Shoulder","Spindle","Journal"], "MotorShaft":["Rotor"],
            "BallNut":["Nut"], "DriveBearing":["Bearing"], "EndBearing":["Bearing"],
            "ServoMotor":["ServoHousing"], "BasePlate":["BasePlate"], "GuideRail":["Guide"],
            "Slider":["Saddle"], "Table":["Table"], "Coupling":["RigidCoupling"]}


def reconstruct(parts, travel):
    result = {}
    for row in parts:
        name = row["id"]
        stem = Path(row["file"]).stem
        need(row["features"] == ["MR_"+key for key in FEATURES[stem]], "wrong feature recipe "+name)
        angle,x,y,z = ax["pose"](row["pose"])
        z -= travel if row["motion"] == "linear" else 0
        need(max(abs(x-round(x)), abs(y), abs(z-round(z))) < 1e-6, "unexpected origin "+name)
        shapes = body(stem, round(x), round(z))
        need(all((p.speed == 1) == (row["motion"] == "linear") and
                 (not p.vertices) == (row["motion"] == "rotary") for p in shapes), "motion class")
        need(not shapes[0].vertices or abs(angle) < 1e-6, "unexpected section rotation")
        volume, center = properties(shapes)
        local = row["body_properties_si"]
        need(abs(volume-row["volume_mm3"]) < 1e-5 and
             all(abs(c-o-1000*ax["fnum"](v)) < 1e-6 for c,o,v in zip(center,(x,y,z),local[:3],strict=True)),
             "analytic volume or centroid mismatch "+name)
        result[name] = shapes
    need(len(result) == len(parts) == 13 and result.keys() == position["OCC"].keys()-{"AxisFrame-1"},
         "wrong occurrence set")
    return result


def end_clearance(solids, limits, budget):
    """Read the facing planes from the verified geometry. Accept only loss and gap data."""
    need(type(budget) is dict and budget.keys() <= {"schema", "lower", "upper"},
         "only schema, lower and upper are allowed in an axis budget")
    table, = solids["Table-1"]
    drive, = solids["AxisFrame-1/DriveBearing-1"]
    end, = solids["AxisFrame-1/EndBearing-1"]
    need(table.speed == 1 and drive.speed == end.speed == 0 and
         all(lateral(table, stop)[0] < 0 for stop in (drive, end)),
         "expected a translating table and two facing, fixed bearings")
    return clearance(dict(budget, moving_mm=[table.z0, table.z1],
                          stops_mm=[drive.z1, end.z0], travel_mm=limits))


def audit(root, *, parent=None, budget=None):
    root = Path(root)
    raw = (root/"lab/results.json").read_bytes()
    pin = sha256(raw).hexdigest()
    readback = position["audit"](root, parent)
    need(readback["strict_receipt"] is True and readback["sw_exit_code"] == 0 and
         readback["mates"] == 15 and readback["instances"] == 14 and
         position["decode"]((root/"checked.json").read_bytes())["evidence_sha256"] == pin,
         "missing or changed position evidence")
    pos = position["decode"](raw)["position"]
    need(pos["limits"] == [-65,65], "unexpected travel limits")
    solids = reconstruct(pos["parts"], readback["travel_mm"])
    result = sweep(solids,*pos["limits"])
    if parent is not None:
        result["parent_replayed"] = readback["parent_replayed"]
    if budget is not None:
        stops = end_clearance(solids, pos["limits"], budget)
        result.update(nominal_sweep_status=result["status"], axial_clearance=stops)
        if stops["status"] != "PASS":
            result["status"] = "FAIL"
    return dict(result, scope="nominal_axial_extrusions", continuous_nominal=True,
                continuous_native_cad=False, engineering_release=False, manual_drag_verified=False,
                strict_position_receipt=True, evidence_sha256=pin, operation=readback["operation"],
                saved_travel_mm=readback["travel_mm"], lead_mm_rev=readback["requested_mm_rev"],
                mate_count=readback["mates"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("site", type=Path)
    parser.add_argument("--parent", type=Path, help="recheck the explicit parent evidence")
    parser.add_argument("--clearance", metavar="BUDGET", help="also require non-contact at both ends (JSON or -)")
    args = parser.parse_args()
    try:
        budget = None
        if args.clearance is not None:
            budget = _read(args.clearance)
            need(type(budget) is dict, "expected a budget object")
        report = audit(args.site, parent=args.parent, budget=budget)
    except (ArithmeticError, ValueError, TypeError, LookupError, OSError, StopIteration, RuntimeError) as exc:
        report = dict(status="ERROR", error=str(exc), engineering_release=False)
    print(json.dumps(report, allow_nan=False, indent=2))
    raise SystemExit({"PASS":0,"FAIL":1,"ERROR":2}[report["status"]])
