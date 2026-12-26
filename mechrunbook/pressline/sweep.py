"""Continuous swept clearance for a single translation direction per interval.

Boxes are axis aligned. The payload uses an annular cylinder and the ram a
solid cylinder. The bridge bore is filled conservatively for the sweep.
"""
from dataclasses import dataclass
from itertools import combinations
from math import hypot

from .spec import MOVES


@dataclass(frozen=True)
class Body:
    center: tuple
    half: tuple
    radius: float = 0
    inner: float = 0


def box(x, y, z, size):
    return Body((x, y, z), tuple(side / 2 for side in size))


def cylinder(x, y, z, diameter, height, bore=0):
    return Body((x, y, z + height / 2), (0, 0, height / 2), diameter / 2, bore / 2)


def fixture_box(g, x, y, z, size):
    """Express a frame-fixed solid in the transport coordinates of the carriage."""
    if g["feed_axis"] == "Y":
        return box(y, -x, z, [size[1], size[0], size[2]])
    return box(x, y, z, size)


def radial_limits(a, b, delta):
    """Signed radial gaps to the outside and bore. At most one body has a hole."""
    shell, other = (a, b) if a.inner else (b, a)
    if other.radius:
        center = hypot(*delta[:2])
        near, far = max(0, center - other.radius), center + other.radius
    else:
        u, v = map(abs, delta[:2])
        x, y = other.half[:2]
        near = hypot(max(u - x, 0), max(v - y, 0))
        far = hypot(u + x, v + y)
    return near - shell.radius, shell.inner - far


def annular_minimum(a, b, delta, last, axis, nearest):
    # On the longer branch from minimum absolute coordinate to either
    # endpoint the outer gap increases and the bore gap decreases. Their
    # maximum is smallest at the crossing or an endpoint of that branch.
    start, end = delta[axis], last[axis]
    far = 1 if abs(end) > abs(start) else 0

    def difference(u):
        at = delta.copy()
        at[axis] = start * (1 - u) + end * u
        outer, bore = radial_limits(a, b, at)
        return outer - bore

    if difference(nearest) >= 0:
        return nearest
    if difference(far) <= 0:
        return far
    low, high = nearest, far
    for _ in range(60):
        mid = (low + high) / 2
        if difference(mid) < 0:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def closest(a, b, end_a, end_b):
    """Signed separation, spatial fraction. Negative magnitude is an overlap indicator."""
    delta = [x - y for x, y in zip(a.center, b.center)]
    last = [x - y for x, y in zip(end_a.center, end_b.center)]
    moving = [i for i in range(3) if last[i] != delta[i]]
    if len(moving) > 1:
        raise ValueError("sweep requires single-axis relative translation")
    fraction = 0
    if moving:
        i = moving[0]
        # Minimise the one changing absolute coordinate of relative separation.
        # For co-moving round bodies as well as boxes the other two are constant.
        fraction = max(0, min(1, -delta[i] / (last[i] - delta[i])))
        if (a.inner or b.inner) and i != 2:
            fraction = annular_minimum(a, b, delta, last, i, fraction)
        delta[i] = delta[i] * (1 - fraction) + last[i] * fraction
    axes = [abs(u) - ha - hb for u, ha, hb in zip(delta, a.half, b.half)]
    if a.inner or b.inner:
        axes = [max(radial_limits(a, b, delta)), axes[2]]
    elif a.radius or b.radius:
        axes = [hypot(max(axes[0], 0), max(axes[1], 0)) - a.radius - b.radius, axes[2]]
    return (max(axes) if max(axes) < 0 else hypot(*(max(d, 0) for d in axes))), fraction


def bodies(g, p, side, *, empty=False):
    length, width, thickness = g["bridge_mm"]
    if g["feed_axis"] == "Y":
        length = width
    foot_h = g["support_mm"][2]
    span = g["spacing_mm"]
    seat = foot_h + thickness
    d, h = g["ring_mm"][1:]
    x, y = p["x"], side * p["y"]
    depth = g["pitch_mm"] + g["deck_overhang_mm"] - length / 2
    result = dict(bridge=fixture_box(g, 0, 0, foot_h + thickness / 2, g["bridge_mm"]),
                  ram=cylinder(0, 0, p["z"], *g["ram_mm"]))
    if not empty:
        result["ring"] = cylinder(p["ring_x"], side * p["ring_y"], seat, d, h, g["ring_mm"][0])
    for sign, tag in ((-1, "left"), (1, "right")):
        result[tag] = fixture_box(g, sign * span / 2, 0, foot_h / 2, g["support_mm"])
        if g["guide_mm"]:
            result["guide_" + tag] = fixture_box(g, sign * span / 2, 0, seat + g["guide_mm"][2] / 2,
                                                  g["guide_mm"])
        result["deck_" + tag] = box(sign * (length + depth) / 2, 0, g["deck_z_mm"] - thickness / 2,
                                    [depth, g["deck_width_mm"], thickness])
        dy = (d + g["jaw_mm"][1]) / 2 + p["opening"]
        result["jaw_" + tag] = box(x, y + sign * dy, seat + g["jaw_bottom_mm"] + g["jaw_mm"][2] / 2,
                                   g["jaw_mm"])
    for obstacle in g["obstacles"]:
        result["box_" + obstacle["id"]] = box(*obstacle["center_mm"], obstacle["size_mm"])
    return result


def allowed(phase, target):
    pairs = [("bridge", "ring")]
    for tag in ("left", "right"):
        deck = "deck_" + tag
        pairs.extend([("bridge", tag), ("bridge", deck), ("left", deck), ("right", deck),
                      ("bridge", "guide_" + tag), ("ring", deck),
                      ("ring", "jaw_" + tag)])
    if phase in ("approach", "load", "hold", "unload", "retract"):
        pairs.append(("ram", "ring"))
    if target:
        pairs.append(("tool", target))
    return {frozenset(pair) for pair in pairs}


def check_interval(start, finish, phase, branch, clearance, audit, *, target=None, minima=None):
    permits = allowed(phase, target)
    failures, touches, worst = [], [], None
    count = 0
    for a, b in combinations(sorted(start), 2):
        if target and "tool" not in (a, b):
            continue
        count += 1
        gap, fraction = closest(start[a], start[b], finish[a], finish[b])
        record = dict(pair=[a, b], gap_mm=gap, spatial_fraction=fraction)
        permitted = frozenset((a, b)) in permits
        if minima is not None and ((a, b) not in minima or gap < minima[a, b]["gap_mm"]):
            minima[a, b] = dict(record, phase=phase, branch=branch, contact_allowed=permitted)
        # A tiny allowance covers subtraction at common nominal CAD planes.
        if permitted and abs(gap) <= 1e-8:
            touches.append([a, b])
        if not permitted and (worst is None or gap < worst["gap_mm"]):
            worst = record
        if gap < (-1e-8 if permitted else clearance):
            failures.append(record)
    if failures:
        witness = min(failures, key=lambda row: row["gap_mm"])
        audit.add("sweep_overlap" if witness["gap_mm"] < -1e-8 else "sweep_clearance",
                  branch=branch, phase=phase, count=len(failures), **witness)
    return dict(branch=branch, phase=phase, pairs=count, touches=touches, closest=worst, violations=failures)


def review(spec, nominal, stops, audit):
    g = spec["geometry"]
    limit = spec["requirements"]["clearance_mm"]
    segments = []
    minima = {}
    for name, side in (("OK", 1), ("NG", -1)):
        for leg in nominal["legs"]:
            first = bodies(g, leg["start"], side)
            last = bodies(g, leg["end"], side)
            segments.append(check_interval(first, last, leg["name"], name, limit, audit, minima=minima))
        for phase in MOVES:
            if phase in stops:
                branch = stops[phase]
                first = bodies(g, branch["start"], side)
                last = bodies(g, branch["end"], side)
                segments.append(check_interval(first, last, phase, "stop_" + name, limit, audit, minima=minima))
    return dict(body_count=len(first), pairs_checked=sum(row["pairs"] for row in segments), segments=segments,
                pair_minima=list(minima.values()),
                minimum_unpermitted_gap_mm=min(row["closest"]["gap_mm"] for row in segments),
                model="Single-axis continuous translations. Annular work, solid ram, other box envelopes.",
                touch_roundoff_mm=1e-8)


def access(spec, nominal, audit):
    g, service = spec["geometry"], spec["service"]
    parked = bodies(g, nominal["legs"][0]["start"], 1, empty=True)
    tool = service["tool_mm"]
    sx, sy, sz = g["support_mm"]
    length = service["front_mm"] - sy / 2
    if length <= 0 or length > service["reach_mm"] or tool[1] < length:
        audit.add("tool_reach", required_mm=length)
    if tool[0] > sx or tool[2] > sz:
        audit.add("tool_face_fit")
    intervals = []
    for sign, target in ((-1, "left"), (1, "right")):
        x = sign * g["spacing_mm"] / 2
        first = fixture_box(g, x, -service["front_mm"] - tool[1] / 2, sz / 2, tool)
        last = fixture_box(g, x, -sy / 2 - tool[1] / 2, sz / 2, tool)
        ends = [parked | {"tool": t} for t in (first, last)]
        for phase, (a, b) in (("insert", ends), ("withdraw", reversed(ends))):
            intervals.append(check_interval(a, b, phase, target, spec["requirements"]["clearance_mm"],
                                            audit, target=target))
    return dict(insertion_mm=length, intervals=intervals,
                setup="Parked open gripper, empty deck, raised ram. Frontal probe envelope only.")
