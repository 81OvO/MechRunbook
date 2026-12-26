"""Finite acceleration motion and independent stop branches for one press pitch."""
from math import sqrt

from .spec import GUARDS, MOVES


def profile(distance, drive):
    """Short strokes are triangular. Every individual axis move begins and ends at rest."""
    accel = drive["accel_mm_s2"]
    speed = min(drive["speed_mm_s"], sqrt(distance * accel))
    rise = speed / accel
    coast = max(0, distance / speed - rise) if speed else 0
    return dict(distance_mm=distance, peak_mm_s=speed, rise_s=rise, cruise_s=coast,
                duration_s=2 * rise + coast, accel_mm_s2=accel)


def sample(path, at):
    """Return displacement and speed along the direction of motion."""
    rise, coast = path["rise_s"], path["cruise_s"]
    accel, speed = path["accel_mm_s2"], path["peak_mm_s"]
    if at <= rise:
        return 0.5 * accel * at ** 2, accel * at
    if at <= rise + coast:
        return speed * (at - rise / 2), speed
    tail = path["duration_s"] - at
    return path["distance_mm"] - 0.5 * accel * tail ** 2, accel * tail


def blend(leg, fraction):
    return {key: start + (leg["end"][key] - start) * fraction
            for key, start in leg["start"].items()}


def cycle(spec, interface, audit):
    g, d = spec["geometry"], spec["drives"]
    req, plan = spec["requirements"], spec["plan"]
    pitch, lane = g["pitch_mm"], g["lane_mm"]
    opening, home = g["opening_mm"], g["home_mm"]
    stroke = g["stroke_mm"]
    required = home - interface["ram_contact_z_mm"]
    commanded = min(stroke, max(0, required))
    reserve = stroke - required
    if required <= 0:
        audit.add("ram_home_interference", gap_mm=required)
    if reserve < 0:
        audit.add("stroke_shortfall", short_mm=-reserve)
    elif reserve < req["reserve_mm"]:
        audit.add("no_compensation", remaining_mm=reserve, minimum_mm=req["reserve_mm"])
    for name, travel in (("x", 2 * pitch), ("y", 2 * lane), ("jaw", opening)):
        if d[name]["travel_mm"] < travel:
            audit.add("axis_travel", axis=name, required_mm=travel, available_mm=d[name]["travel_mm"])
    if plan["hold_s"] < req["hold_s"]:
        audit.add("short_hold")
    for name in GUARDS:
        if plan["permits"][name] is not True:
            audit.add("missing_permit" if plan["permits"][name] is None else "interlock",
                      "UNVERIFIED" if plan["permits"][name] is None else "FAIL", permit=name)

    initial = dict(x=-pitch, y=0, ring_x=-pitch, ring_y=0, opening=opening, z=home, force=0)
    legs = []

    def step(name, delay=0, axis=None, distance=None, **change):
        start = legs[-1]["end"] if legs else initial
        at = legs[-1]["end_s"] if legs else 0
        motion = profile(distance, d[axis]) if axis else None
        dt = motion["duration_s"] if motion else delay
        legs.append(dict(name=name, axis=axis, start_s=at, end_s=at + dt, duration_s=dt,
                         start=start, end=start | change, motion=motion))

    force = req["force_N"]
    step("feed", plan["feed_s"])
    step("close", axis="jaw", distance=opening, opening=0)
    step("infeed", axis="x", distance=pitch, x=0, ring_x=0)
    step("locate", plan["locate_s"])
    step("approach", axis="z", distance=commanded, z=home - commanded)
    step("load", force / plan["load_N_s"], force=force)
    step("hold", plan["hold_s"])
    step("unload", force / plan["unload_N_s"], force=0)
    step("retract", axis="z", distance=commanded, z=home)
    step("inspect", plan["inspect_s"])
    step("outfeed", axis="x", distance=pitch, x=pitch, ring_x=pitch)
    step("divert", axis="y", distance=lane, y=lane, ring_y=lane)
    step("open", axis="jaw", distance=opening, opening=opening)
    step("return_x", axis="x", distance=2 * pitch, x=-pitch)
    step("return_y", axis="y", distance=lane, y=0)
    step("reset", plan["reset_s"])
    period = legs[-1]["end_s"]
    if period > req["period_s"]:
        audit.add("period_limit", actual_s=period, target_s=req["period_s"])
    return dict(frame="transport, X along feed, Y toward OK, Z up",
                period_s=period, margin_s=req["period_s"] - period, required_mm=required, stroke_mm=stroke,
                reserve_mm=reserve, commanded_mm=commanded, contact_reached=0 < required <= stroke,
                nominal_force_only=True, legs=legs, mirrored_axis_for_NG="y")


def braking(spec, nominal, audit):
    """Accelerating response bound and constant deceleration, applied to a single active axis."""
    faults = spec["faults"]
    delay = faults["delay_s"]
    results = {}
    for leg in nominal["legs"]:
        name = leg["name"]
        if name not in MOVES:
            continue
        motion = leg["motion"]
        distance = motion["distance_mm"]
        if not distance:
            audit.add("missing_fault_motion", motion=name)
            continue
        at = leg["duration_s"] * faults["triggers"][name]
        pos, speed = sample(motion, at)
        drive = spec["drives"][leg["axis"]]
        accel, brake = drive["accel_mm_s2"], drive["brake_mm_s2"]
        rise = max(0, min(delay, (drive["speed_mm_s"] - speed) / accel))
        peak = speed + accel * rise
        coast_mm = speed * rise + accel * rise ** 2 / 2 + peak * (delay - rise)
        brake_mm = peak ** 2 / (2 * brake)
        remaining = distance - pos - coast_mm - brake_mm
        stop = delay + peak / brake
        if remaining < 0:
            audit.add("stop_overrun", motion=name, overrun_mm=-remaining)
        if stop > spec["requirements"]["max_stop_s"]:
            audit.add("stop_time", motion=name, actual_s=stop)
        results[name] = dict(trigger_s=leg["start_s"] + at, position_mm=pos, speed_mm_s=speed,
                             delay_mm=coast_mm, brake_mm=brake_mm, stop_s=stop, margin_mm=remaining,
                             start=blend(leg, pos / distance), end=blend(leg, 1 - remaining / distance),
                             quarantine=True, production_resumed=False)
    return results
