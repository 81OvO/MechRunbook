"""Continuous minimum distance under affine, synchronized, planar motion."""
from itertools import combinations, pairwise
from math import sqrt

from .inputs import fields, label, model, number, rational, rows


def _track(points, size):
    return [tuple(rational(number(x, "coordinate_mm", -1e6, 1e6))
                  for x in rows(pair, "xy", 2, 2))
            for pair in rows(points, "xy_mm", size, size)]


def _closest(times, a, b):
    # Minimize |r + u*v|² on each closed segment, keeping the earliest tie.
    relative = [(x - X, y - Y) for (x, y), (X, Y) in zip(a, b)]
    best = None
    for i, ((x, y), (X, Y)) in enumerate(pairwise(relative)):
        vx, vy = X - x, Y - y
        vv = vx*vx + vy*vy
        u = min(1, max(0, -(x*vx + y*vy)/vv)) if vv else 0
        d2 = (x + u*vx)**2 + (y + u*vy)**2
        t = times[i] + u*(times[i+1] - times[i])
        if best is None or d2 < best[0]:
            best = d2, t, i
    return best


def prepare(motion, *, shaft=False):
    """Cache centerline minima once. Changing a constant radius only changes the test."""
    if shaft:
        fields(motion, "motion", "time_ms", "clearance_mm", "xy_mm", "obstacles",
               "radius_allowance_mm")
        disks = rows(motion["obstacles"], "obstacles", 1, 31)
        allowance = rational(number(motion["radius_allowance_mm"], "radius_allowance_mm", 0, 1e5))
    else:
        fields(motion, "sweep", "schema", "model", "time_ms", "clearance_mm", "disks")
        model(motion, "linear_disks")
        disks = rows(motion["disks"], "disks", 2, 32)
    clearance = rational(number(motion["clearance_mm"], "clearance_mm", 0, 1e5))
    times = [rational(number(t, "time_ms", 0, 1e12))
             for t in rows(motion["time_ms"], "time_ms", 2, 256)]
    if any(a >= b for a, b in pairwise(times)):
        raise ValueError("strictly increasing time_ms required")
    radii, tracks = {}, {}
    if shaft:
        radii["shaft"] = allowance
        tracks["shaft"] = _track(motion["xy_mm"], len(times))
    for disk in disks:
        fields(disk, "disk", "id", "radius_mm", "xy_mm")
        key = label(disk["id"], "disk")
        if key in radii:
            raise ValueError("duplicate disk id")
        radii[key] = rational(number(disk["radius_mm"], "radius_mm", 1e-6, 1e6))
        tracks[key] = _track(disk["xy_mm"], len(times))
    minima = [(a, b, *_closest(times, tracks[a], tracks[b]))
              for a, b in combinations(tracks, 2)]

    def evaluate(shaft_radius=0):
        tests = []
        for a, b, d2, t, i in minima:
            contact = radii[a] + radii[b] + (shaft_radius if shaft and a == "shaft" else 0)
            limit = contact + clearance
            kind = ("OVERLAP" if d2 < contact**2 else "TOUCH" if d2 == contact**2 else
                    "SHORTFALL" if d2 < limit**2 else "CLEAR")
            # Display the gap by rationalizing the difference near contact.
            gap = float(d2 - contact**2)/(sqrt(d2) + float(contact))
            tests.append(dict(ids=[a, b], segment=i, time_ms=float(t), exact_time_ms=str(t),
                              gap_mm=gap, exact_distance_sq_mm2=str(d2),
                              exact_required_sq_mm2=str(limit**2), kind=kind, passed=kind == "CLEAR"))
        return dict(schema=1, model="linear_disks", segments=len(times)-1, pairs=tests,
                    clearance_mm=motion["clearance_mm"], engineering_release=False,
                    status="PASS" if all(r["passed"] for r in tests) else "FAIL")

    return evaluate


def sweep(request):
    """Check all disk pairs, including obstacles against one another."""
    return prepare(request)()
