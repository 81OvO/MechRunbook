"""World-frame, finite-face and finite-axis tests on the observed assembly."""
from math import dist, fsum, hypot, inf

from .geometry import Pending, boolean, distance, k, possible_overlap
from .spec import LENGTH, VOLUME, cross, dot, sub


def _faces(rows, kind):
    for index, _, props in rows:
        for face in props[kind]:
            yield dict(face, body=index)


def _select(rows, spec):
    a, b = spec["start_mm"], spec["end_mm"]
    matching = []
    for r in _faces(rows, "cylinders"):
        if r["role"] != spec.get("role", "bore") or abs(r["diameter_mm"]-spec["diameter_mm"]) > LENGTH:
            continue
        start, end = r["start_mm"], r["end_mm"]
        if min(max(dist(a, start), dist(b, end)), max(dist(a, end), dist(b, start))) <= LENGTH:
            matching.append(r)
    return matching


def _plane(rows, spec, budget):
    point = k.BRepBuilderAPI_MakeVertex(k.gp_Pnt(*spec["point_mm"])).Vertex()
    out = []
    for index, body, m in rows:
        faces = list(k.subshapes(body, k.TopAbs_FACE))
        for plane in m["planes"]:
            if dist(plane["normal"], spec["normal"]) > 1e-7:
                continue
            f = faces[plane["face"]-1]
            gap = distance(point, f, budget)
            if gap <= LENGTH:
                out.append(dict(plane, body=index, distance_mm=gap))
    return out


def _shaft_candidates(rows, bore):
    a, b = bore["start_mm"], bore["end_mm"]
    h = dist(a, b)
    axis = [t/h for t in sub(b, a)]
    for r in _faces(rows, "cylinders"):
        if r["role"] != "shaft":
            continue
        u, v = r["start_mm"], r["end_mm"]
        if dot(sub(v, u), axis) < 0:
            u, v = v, u
        span = dist(u, v)
        if span <= LENGTH:
            continue
        direction = [x/span for x in sub(v, u)]
        cos = dot(direction, axis)
        sine = hypot(*cross(direction, axis))
        if cos < 1e-8:
            continue
        # A shaft tilted through a bore gives an ellipse on each normal section.
        # Check that each section fits within the finite cylindrical band.
        start, end = dot(sub(u, a), axis), dot(sub(v, a), axis)
        margin = r["diameter_mm"]*sine/2
        if start+margin > LENGTH or end-margin < h-LENGTH:
            continue
        offsets = []
        for z, p in ((0, a), (h, b)):
            center = [x+d*(z-start)/cos for x, d in zip(u, direction)]
            offsets.append(dist(center, p))
        if min(offsets) > (bore["diameter_mm"]+r["diameter_mm"])/2:
            continue
        nominal = (bore["diameter_mm"]-r["diameter_mm"])/2
        conservative = bore["diameter_mm"]/2-r["diameter_mm"]/(2*cos)-max(offsets)
        yield dict(shaft=r, offset_mm=offsets, nominal_radial_mm=nominal,
                   radial_lower_bound_mm=conservative, axis_sine=sine, engagement_mm=h)


def _status(test):
    return "OK" if test else "FAIL"


def _clearance(left, right, limits, budget):
    # A compound's closest boundary can be strictly separated even when one
    # member lies inside another. Test actual solid pairs before any distances.
    low, high = limits
    overlaps = []
    pending = []
    try:
        for i, a, x in left:
            for j, b, y in right:
                budget.charge("clearance_pairs")
                if not possible_overlap(x["bounds_mm"], y["bounds_mm"]):
                    continue
                common = boolean("common", a, b, budget)[1]
                if common > 0:
                    overlaps.append(dict(a=i, b=j, volume_mm3=common))
    except Pending as exc:
        # Additional unresolved pairs must not erase an already proven clash.
        if fsum(p["volume_mm3"] for p in overlaps) <= VOLUME:
            raise
        pending.append(str(exc))

    volume = fsum(p["volume_mm3"] for p in overlaps)
    gap = 0.0 if overlaps else inf
    for _, a, x in left:
        for _, b, y in right:
            if gap == 0:
                break
            # Distance between bounding boxes is a lower bound on solid gap.
            u, v = x["bounds_mm"], y["bounds_mm"]
            lower = hypot(*(max(u[t]-v[t+3], v[t]-u[t+3], 0) for t in range(3)))
            if lower < gap:
                gap = min(gap, distance(a, b, budget))
    return dict(status=_status(low-1e-8 <= gap <= high+1e-8 and volume <= VOLUME),
                distance_mm=gap, overlap_mm3=volume, overlap_basis="PAIR_SUM", overlap_pairs=overlaps,
                overlap_complete=not pending, pending=pending)


def run(spec, assigned, budget):
    a = assigned[spec["a"]]
    kind = spec["type"]
    if kind == "clearance":
        return _clearance(a, assigned[spec["b"]], spec["range_mm"], budget)

    if kind == "plane":
        planes = _plane(a, spec, budget)
        if len(planes) != 1:
            return dict(status="UNVERIFIED" if planes else "FAIL", plane_count=len(planes))
        plane = planes[0]
        area = spec.get("area_mm2", plane["area_mm2"])
        return dict(status=_status(abs(plane["area_mm2"]-area) <= max(1e-6, 1e-8*area)), plane=plane)

    selected = _select(a, spec)
    if len(selected) != 1 or not selected[0]["complete"]:
        return dict(status="UNVERIFIED" if selected else "FAIL", cylinder_count=len(selected),
                    detail="Need exactly one complete analytic cylinder")
    cylinder = selected[0]
    if kind == "cylinder":
        return dict(status="OK", cylinder=cylinder)
    shafts = list(_shaft_candidates(assigned[spec["b"]], cylinder))
    if len(shafts) != 1 or not shafts[0]["shaft"]["complete"]:
        return dict(status="UNVERIFIED" if shafts else "FAIL", shaft_count=len(shafts), bore=cylinder)
    fit = shafts[0]
    low, high = spec["radial_mm"]
    within = (max(fit["offset_mm"]) <= spec["axis_tol_mm"]+1e-8 and
              low-1e-8 <= fit["nominal_radial_mm"] <= high+1e-8 and
              fit["radial_lower_bound_mm"] >= -1e-8)
    return dict(status=_status(within), bore=cylinder, **fit)
