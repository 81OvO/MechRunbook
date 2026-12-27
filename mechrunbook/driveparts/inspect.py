"""Measure the native STEP readback, not the feature arguments."""
from math import acos, atan, atan2, degrees, dist, hypot, isclose, pi, radians, remainder, tan

from ..solid.spec import require

TOL = 1e-5


def _flanks(surfaces, d):
    """Recover all pitch crossings, face twist and sampled involute residuals."""
    n, width = d["teeth"], d["width_mm"]
    r, base = d["pitch_diameter_mm"]/2, d["base_diameter_mm"]/2
    root, tip = d["root_diameter_mm"]/2, d["tip_diameter_mm"]/2
    pitch, phase, twist = 2*pi/n, radians(d["phase_deg"]), radians(d["twist_deg"])
    alpha = acos(base/r)
    angle0 = d["pitch_thickness_mm"]/(2*r) + tan(alpha)-alpha
    crossings, turns = {}, []
    residual, samples, radii = 0., 0, []

    def radius(p):
        return hypot(p.X(), p.Y())

    def angle(p):
        return atan2(p.Y(), p.X())

    for s in surfaces:
        u, U = s.FirstUParameter(), s.LastUParameter()
        v, V = s.FirstVParameter(), s.LastVParameter()
        m = (v+V)/2
        start, stop = radius(s.Value(u, m)), radius(s.Value(U, m))
        radii.extend([start, stop])
        if not min(start, stop) < r < max(start, stop):
            continue
        # A radial bisection uses the exchanged surface, independent of its roll parameterization.
        lo, hi = (u, U) if start < stop else (U, u)
        side = -1 if start < stop else 1
        for _ in range(44):
            mid = (lo+hi)/2
            if radius(s.Value(mid, m)) < r:
                lo = mid
            else:
                hi = mid
        point = s.Value(mid, m)
        require(abs(radius(point)-r) < TOL and abs(point.Z()-width/2) < TOL, "pitch crossing")
        theta = angle(point)
        tooth = round((theta-phase)/pitch)
        key = tooth % n, side
        require(key not in crossings, "duplicate flank at pitch")
        crossings[key] = theta
        turn = remainder(angle(s.Value(mid, V))-angle(s.Value(mid, v)), 2*pi)
        require(abs(turn-twist)*r < TOL, "incorrect helical twist")
        turns.append(turn)
        for i in (0, .25, .5, .75, 1):
            for j in (0, .25, .5, .75, 1):
                p = s.Value(u+(U-u)*i, v+(V-v)*j)
                rp = radius(p)
                require(base-TOL <= rp <= tip+TOL and abs(p.Z()-width*j) < TOL, "invalid flank range")
                a = acos(min(1, base/rp))
                nominal = phase + pitch*tooth + twist*(p.Z()/width-.5) + side*(angle0-tan(a)+a)
                residual = max(residual, abs(remainder(angle(p)-nominal, 2*pi))*rp)
                samples += 1
    require(len(crossings) == 2*n and residual < TOL, "STEP involute residual or flank count")
    require(max(abs(min(radii)-root), abs(max(radii)-tip)) < TOL, "root or tip diameter mismatch")
    measured = [r*remainder(crossings[t, 1]-crossings[t, -1], 2*pi) for t in range(n)]
    require(max(abs(v-d["pitch_thickness_mm"]) for v in measured) < TOL, "pitch thickness mismatch")
    mean_turn = sum(turns)/len(turns)
    return dict(teeth=len(crossings)//2, flanks=len(crossings), samples=samples,
                max_tangential_error_mm=residual, pitch_thickness_range_mm=[min(measured), max(measured)],
                twist_deg=degrees(mean_turn), signed_helix_deg=degrees(atan(r*mean_turn/width)),
                root_diameter_mm=2*min(radii), tip_diameter_mm=2*max(radii))


def _features(k, body, record):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import (GeomAbs_BSplineSurface, GeomAbs_Cylinder, GeomAbs_Plane,
                             GeomAbs_Sphere, GeomAbs_Torus)

    d, a, kind = record["dimensions"], record["datums"], record["kind"]
    detailed = record["detail"] == "detailed"
    cylinders, y_holes, horizontal, balls, races, surfaces = [], [], [], [], [], []
    for shape in k.subshapes(body, k.TopAbs_FACE):
        face = k.TopoDS.Face(shape)
        s = BRepAdaptor_Surface(face)
        typ = s.GetType()
        if typ == GeomAbs_Cylinder:
            c, box = s.Cylinder(), k.bounds(face)
            x, y, z = c.Location().Coord()
            axis = c.Axis().Direction()
            if abs(axis.Z()) > 1-1e-10:
                require(hypot(x, y) < TOL, "off-axis journal or bore")
                cylinders.append([2*c.Radius(), box[2], box[5]])
            elif abs(axis.Y()) > 1-1e-10:
                y_holes.append([x, z, 2*c.Radius(), box[1], box[4]])
            else:
                raise ValueError("unexpected cylinder axis")
        elif typ == GeomAbs_Plane and abs(s.Plane().Axis().Direction().Y()) > 1-1e-10:
            horizontal.append(k.bounds(face))
        elif typ == GeomAbs_Sphere:
            p = s.Sphere()
            balls.append([*p.Location().Coord(), p.Radius()])
        elif typ == GeomAbs_Torus:
            torus = s.Torus()
            races.append([torus.MajorRadius(), torus.MinorRadius(), torus.Location().Z()])
        elif typ == GeomAbs_BSplineSurface:
            surfaces.append(s)
    out = dict(axial_cylinders_d_z0_z1_mm=sorted(cylinders))
    if d.get("bore_mm"):
        z = a.get("lip_z_mm") or [0, d["width_mm"]]
        require(any(dist([d["bore_mm"], *z], c) < TOL for c in cylinders), "bore dimensions")
    if "outer_mm" in d:
        require(any(dist([d["outer_mm"], 0, d["width_mm"]], c) < TOL for c in cylinders), "ring OD")
    if kind == "bolt":
        diameter, length = d["diameter_mm"], d["length_mm"]
        tip = min(.07*diameter, .2*length) if detailed else 0
        require(any(dist([diameter, 0, length-tip], c) < TOL for c in cylinders),
                "bolt shank diameter, seating plane or end chamfer")
    if kind == "gear":
        if detailed:
            out["gear"] = _flanks(surfaces, d)
        else:
            require(any(dist([d["pitch_diameter_mm"], 0, d["width_mm"]], c) < TOL for c in cylinders),
                    "compact pitch cylinder")
    if kind == "shaft":
        for journal in a["journals"]:
            lo, hi = journal["z_mm"]
            require(any(abs(c[0]-journal["diameter_mm"]) < TOL and c[1] <= lo+TOL and c[2] >= hi-TOL
                        for c in cylinders), "journal diameter or axial position")
    slots = [a["keyway"]] if "keyway" in a else a.get("keyways", [])
    if slots:
        out["keyway_faces_mm"] = []
        for slot in slots:
            x, X = slot["x_mm"]
            z, Z = slot["z_mm"]
            y = slot.get("floor_y_mm", slot.get("roof_y_mm"))
            expected = [x, y, z, X, y, Z]
            found = [box for box in horizontal if dist(box, expected) < TOL]
            require(len(found) == 1, "keyway floor or roof dimensions")
            out["keyway_faces_mm"].append(found[0])
    if kind == "support":
        h, pitch = d["height_mm"]/2, d["pitch_mm"]/2
        expected = [[x, d["width_mm"]/2, d["hole_mm"], -h, h] for x in (-pitch, pitch)]
        require(len(y_holes) == 2 and all(dist(l, r) < TOL for l, r in zip(sorted(y_holes), expected)),
                "support drill pattern")
        out["y_holes_x_z_d_y0_y1_mm"] = sorted(y_holes)
    if kind == "bearing" and detailed:
        count, mid = d["ball_count"], d["width_mm"]/2
        require(len(balls) == count and len(races) == 2, "race or ball count")
        for x, y, z, rad in balls:
            require(dist([hypot(x, y), z, rad], [d["ball_pitch_mm"]/2, mid, d["ball_radius_mm"]]) < TOL,
                    "ball radius or position")
        for row in races:
            require(dist(row, [d["ball_pitch_mm"]/2, d["groove_radius_mm"], mid]) < TOL, "race groove")
        out.update(balls_xyz_radius_mm=sorted(balls), races_major_minor_z_mm=sorted(races))
    return out


def readback(k, body, step, record):
    rd = k.STEPControl_Reader()
    require(rd.ReadStream("part.step", k.BytesIO(step)) == k.IFSelect_RetDone
            and rd.NbRootsForTransfer() == 1 and rd.TransferRoots() == 1, "incomplete STEP transfer")
    restored = rd.OneShape()
    expected = 2+record["dimensions"]["ball_count"] if "ball_count" in record["dimensions"] else 1
    for obj in (body, restored):
        require(len(list(k.subshapes(obj, k.TopAbs_SOLID))) == expected, "wrong solid count")
    require(k.BRepCheck_Analyzer(restored).IsValid(), "invalid readback topology")
    source, obs = k.metrics(body), k.metrics(restored)
    require(isclose(source["volume_mm3"], obs["volume_mm3"], rel_tol=1e-7)
            and dist(source["centroid_mm"], obs["centroid_mm"]) < TOL
            and dist(source["bounds_mm"], obs["bounds_mm"]) < TOL, "STEP geometry mismatch")
    x, y, z, X, Y, Z = obs["bounds_mm"]
    require(dist([z, Z], record["datums"]["end_planes_z_mm"]) < TOL, "wrong axial length")
    d = record["dimensions"]
    if record["kind"] == "key":
        require(dist([x, y, X, Y], [-d["width_mm"]/2, 0, d["width_mm"]/2, d["height_mm"]]) < TOL,
                "key dimensions")
    if record["kind"] == "support":
        half_span, half_height = d["span_mm"]/2, d["height_mm"]/2
        require(dist([x, y, X, Y], [-half_span, -half_height, half_span, half_height]) < TOL,
                "support seating dimensions")
    if record["kind"] in ("nut", "bolt"):
        height = d["across_flats_mm"] if record["detail"] == "detailed" else d["across_corners_mm"]
        require(dist([X-x, Y-y], [d["across_corners_mm"], height]) < TOL, "fastener head dimensions")
    return dict(source=source, step=obs, solids=expected, topology_valid=True,
                measurement_tolerance_mm=TOL, **_features(k, restored, record))
