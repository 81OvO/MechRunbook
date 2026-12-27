"""Continuous clearance of translating axis-aligned bounding boxes."""
from itertools import combinations
from math import copysign, sqrt

from ..pressline.sweep import allowed, bodies, box, cylinder, fixture_box
from .timing import nominal_times, pose, stopped

EPS = 1e-8


def roots(a, b, c):
    if not a:
        return [-c / b] if b else []
    disc = b * b - 4 * a * c
    if disc < 0:
        return []
    q = -.5 * (b + copysign(sqrt(disc), b))
    return [q / a, c / q] if q else [0.]


def minimum(first, middle, last, extent):
    """Minimize max_i(|d_i(u)|-h_i) on [0,1], with each d_i quadratic.

    The active polynomial changes at a pairwise crossing. Between crossings
    a minimum is an endpoint or a stationary point of a signed quadratic.
    """
    polynomials = []
    candidates = [0., 1.]
    for x, y, z, h in zip(first, middle, last, extent):
        if x == y == z:
            polynomials.append((0., 0., abs(x) - h))
            continue
        a = 2 * ((z - y) - (y - x))
        b = (z - x) - a
        if a:
            candidates.append(-.5 * b / a)
        polynomials.extend(((a, b, x - h), (-a, -b, -x - h)))
    for (a, b, c), (d, e, f) in combinations(polynomials, 2):
        candidates.extend(roots(a - d, b - e, c - f))
    return min((max((a * u + b) * u + c for a, b, c in polynomials), u)
               for u in candidates if 0 <= u <= 1)


def scene(spec, p, side, previous, empty=False):
    g, layout = spec["station"]["geometry"], spec["layout"]
    objects = bodies(g, p, side, empty=empty)
    for sign, side_id, extension in ((-1, "left", "inlet_mm"), (1, "right", "outlet_mm")):
        deck = objects["deck_" + side_id]
        x, y, z = deck.center
        span = layout[extension]
        objects["deck_" + side_id] = box(x + sign * span / 2, y, z,
                                         [deck.half[0] * 2 + span, deck.half[1] * 2, deck.half[2] * 2])
        head = layout["head_mm"]
        objects["probe_" + side_id] = box(g["pitch_mm"] + layout["probe_offset_mm"], sign * g["lane_mm"],
                                          p["head_z"] + head[2] / 2, head)
    if not empty:
        inner, outer, height = g["ring_mm"]
        objects["previous"] = cylinder(p["previous_x"], previous * g["lane_mm"],
                                       g["deck_z_mm"], outer, height, inner)
    return objects


def half(body):
    return (body.radius, body.radius, body.half[2]) if body.radius else body.half


def inspect(spec, cycle, stops, audit, *, upper=None):
    g = spec["station"]["geometry"]
    clearance = spec["station"]["requirements"]["clearance_mm"]
    limits = {}
    count = 0
    pieces = []
    minima, failures = {}, {}
    allowed_path = allowed("load", None) | {frozenset(("previous", "deck_right"))}
    if upper is not None:
        # Seat supplies the fixed upper assembly in fixture coordinates.
        # Contact of the ram with the cap at home is intentional. The one
        # nested cylinder pair is controlled by the seat radial fit check.
        cap, sleeve, od = upper
        top = g["home_mm"] + g["ram_mm"][1]
        fixed = dict(cap=fixture_box(g,0,0,top+cap/2,[*g["bridge_mm"][:2],cap]),
                     sleeve=cylinder(0,0,top-sleeve,od,sleeve))
        allowed_path |= {frozenset(("cap",x)) for x in ("ram","sleeve","guide_left","guide_right")}
    times = nominal_times(cycle)
    for a, b in zip(times, times[1:]):
        pieces.append(("nominal", a, b, [pose(cycle, t) for t in (a, (a + b) / 2, b)]))
    for trigger, branch in stops.items():
        t = branch["trigger_s"]
        point = pose(cycle, t)
        edges = sorted({0} | {v[k] for v in branch["active"].values() for k in ("rise_s", "delay_s", "stop_s")})
        for a, b in zip(edges, edges[1:]):
            pieces.append((trigger, t + a, t + b, [stopped(point, branch, u) for u in (a, (a + b) / 2, b)]))

    def compare(states, start, end, route, event, permit, only_tool=False):
        nonlocal count
        if upper is not None:
            states = [dict(p,**fixed) for p in states]
        initial, mid, finish = states
        ids = sorted(initial)
        pairs = ([(i, "tool") for i in ids if i != "tool"] if only_tool else combinations(ids, 2))
        for i, j in pairs:
            if upper is not None and (i, j)==("ram","sleeve"):
                continue
            count += 1
            a, b = initial[i], initial[j]
            first = tuple(x - y for x, y in zip(a.center, b.center))
            last = tuple(x - y for x, y in zip(finish[i].center, finish[j].center))
            middle = tuple(x - y for x, y in zip(mid[i].center, mid[j].center))
            key = (i, j, first, middle, last)
            if key not in limits:
                ext = tuple(x + y for x, y in zip(half(a), half(b)))
                if first == last == middle:
                    limits[key] = max(abs(x) - h for x, h in zip(first, ext)), 0.
                else:
                    limits[key] = minimum(first, middle, last, ext)
            gap, u = limits[key]
            exempt = frozenset((i, j)) in permit
            violation = gap < (-EPS if exempt else clearance)
            group = (route, event)
            if not violation and (exempt or (group in minima and gap >= minima[group]["gap_mm"])):
                continue
            record = dict(pair=[i, j], route=route, event=event, gap_mm=gap, contact_allowed=exempt,
                          interval=[start, end], fraction=u)
            record["path_mm" if only_tool else "time_s"] = start + (end - start) * u
            if not exempt and (group not in minima or gap < minima[group]["gap_mm"]):
                minima[group] = record
            if violation:
                k = (route, event, i, j)
                if k not in failures or gap < failures[k]["gap_mm"]:
                    failures[k] = record

    for now, side in (("OK", 1), ("NG", -1)):
        for old, previous in (("OK", 1), ("NG", -1)):
            for event, start, end, points in pieces:
                states = [scene(spec, p, side, previous) for p in points]
                compare(states, start, end, old + "/" + now, event, allowed_path)
    body_count = len(states[0]) + (2 if upper is not None else 0)
    production_count = count
    # Independent, empty and parked setup. Reuse the station's service probes.
    parked = scene(spec, cycle["initial"], 1, 1, empty=True)
    tool = spec["station"]["service"]["tool_mm"]
    front = spec["station"]["service"]["front_mm"]
    reach = front - g["support_mm"][1] / 2
    for sign, target in ((-1, "left"), (1, "right")):
        x = sign * g["spacing_mm"] / 2
        states = []
        for t in (0., .5, 1.):
            body = fixture_box(g, x, -front - tool[1] / 2 + t * reach, g["support_mm"][2] / 2, tool)
            states.append(dict(parked, tool=body))
        compare(states, 0., reach, target, "service", allowed_path | {frozenset((target, "tool"))}, True)
    for k, record in failures.items():
        code = {"nominal": "line_clearance", "service": "service_clearance"}.get(k[1], "brake_clearance")
        audit.add(code, **record)
    nominal = [r for (_, event), r in minima.items() if event == "nominal"]
    return dict(pairs_checked=count, production_pairs=production_count, body_count=body_count,
                minimum_gap_mm=min(r["gap_mm"] for r in nominal),
                nominal_intervals=len(times) - 1, stop_intervals=len(pieces) - len(times) + 1,
                routes=["OK/OK", "NG/OK", "OK/NG", "NG/NG"], minima=list(minima.values()),
                violations=list(failures.values()), contact_roundoff_mm=EPS,
                metric="Signed box L-infinity gap. Filled cylindrical envelopes. Negative is overlap risk.",
                route_order="previous/current", service_path="One reversible insertion per foot")
