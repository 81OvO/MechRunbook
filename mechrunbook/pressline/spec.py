"""Closed request schema for the travelling gripper and vertical test station."""
import re

from ..solid.spec import fields, require
from ..verification.inputs import label, number, rows


UNITS = dict(length="mm", force="N", pressure="MPa", time="s", mass="kg", energy="J")
AXES = ("x", "y", "jaw", "z")
MOVES = ("infeed", "approach", "outfeed", "divert", "return_x")
GUARDS = ("guard_closed", "seated", "force_zero", "ram_home", "outlet_clear")


def scalar(value, lo=1e-6):
    return number(value, "physical quantity", lo, 1e7)


def vector(values, length, lo=1e-6):
    return [scalar(value, lo) for value in rows(values, "vector", length, length)]


def checks(obj, positive, nonnegative=(), other=()):
    names = positive.split()
    fields(obj, set(names) | set(nonnegative) | set(other))
    for name in names:
        scalar(obj[name])
    for name in nonnegative:
        scalar(obj[name], 0)


def identities(entries, maximum, minimum=0):
    used = set()
    for item in rows(entries, "records", minimum, maximum):
        require(type(item) is dict, "expected a record")
        key = label(item.get("id"), "record").lower()
        require(key not in used, "duplicate id")
        used.add(key)
        yield item


def validate(spec):
    fields(spec, {"schema", "revision", "units", "source_sha256", "requirements", "geometry",
                  "drives", "capacity", "plan", "faults", "service", "parts"})
    require(type(spec["schema"]) is int and spec["schema"] == 1 and spec["units"] == UNITS,
            "expected schema 1 in mm, N, MPa, s, kg and J")
    label(spec["revision"], "revision")
    pin = spec["source_sha256"]
    require(pin is None or (type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin)),
            "expected upstream SHA-256 in lowercase or null")
    req = spec["requirements"]
    checks(req, "force_N period_s hold_s reserve_mm clearance_mm max_stop_s max_release_s trip_N",
           ["max_residual_J"], ["offset_mm", "accept_N"])
    vector(req["offset_mm"], 2, -1e7)
    low, high = vector(req["accept_N"], 2)
    require(low < high <= req["trip_N"], "invalid acceptance / trip thresholds")

    g = spec["geometry"]
    checks(g, "bore_mm spacing_mm home_mm stroke_mm pitch_mm lane_mm opening_mm jaw_bottom_mm "
           "deck_z_mm deck_width_mm deck_overhang_mm",
           other=["bridge_mm", "support_mm", "ring_mm", "ram_mm", "jaw_mm", "obstacles",
                  "guide_mm", "feed_axis"])
    for k in ("bridge_mm", "support_mm", "ring_mm", "jaw_mm"):
        vector(g[k], 3)
    vector(g["ram_mm"], 2)
    if g["guide_mm"] is not None:
        vector(g["guide_mm"], 3)
    require(g["feed_axis"] in ("X", "Y"), "expected fixture X or Y feed")
    require(g["ring_mm"][1] - g["ring_mm"][0] >= 1e-6, "ring needs positive wall thickness")
    require(g["bore_mm"] < min(g["bridge_mm"][:2]), "invalid bridge bore")
    require(g["pitch_mm"] > g["bridge_mm"][int(g["feed_axis"] == "Y")] / 2,
            "ports must straddle the bridge")
    for item in identities(g["obstacles"], 24):
        fields(item, {"id", "center_mm", "size_mm"})
        vector(item["center_mm"], 3, -1e7)
        vector(item["size_mm"], 3)

    fields(spec["drives"], set(AXES))
    for name, axis in spec["drives"].items():
        checks(axis, "speed_mm_s accel_mm_s2 brake_mm_s2" + (" travel_mm" if name != "z" else ""))
    checks(spec["capacity"], "ram_N frame_N guide_Nmm left_N right_N contact_MPa foot_MPa "
           "density_kg_m3 jaw_N jaw_limit_N grip_mu carriage_N", ["slide_mu"])
    checks(spec["plan"], "feed_s locate_s hold_s inspect_s reset_s load_N_s unload_N_s",
           other=["permits"])
    permits = spec["plan"]["permits"]
    fields(permits, set(GUARDS))
    require(all(v is None or type(v) is bool for v in permits.values()), "boolean or null permit required")
    f = spec["faults"]
    checks(f, "trip_rise_N_s", ["delay_s"], ["triggers"])
    fields(f["triggers"], set(MOVES))
    for value in f["triggers"].values():
        require(scalar(value) < 1, "fault trigger must be inside motion")
    s = spec["service"]
    checks(s, "front_mm reach_mm energy_J drain_W", ["isolate_s", "measure_s", "access_s", "reset_s"],
           ["tool_mm", "measured_J", "isolated", "restrained", "empty", "manual_reset"])
    vector(s["tool_mm"], 3)
    if s["measured_J"] is not None:
        scalar(s["measured_J"], 0)
    for k in ("isolated", "restrained", "empty", "manual_reset"):
        require(s[k] is None or type(s[k]) is bool, "expected boolean or null evidence")
    for item in identities(spec["parts"], 256, 1):
        fields(item, {"id", "hold_N", "uncertainty_N", "lane"})
        if item["hold_N"] is not None:
            scalar(item["hold_N"], 0)
        scalar(item["uncertainty_N"], 0)
        require(item["lane"] in ("OK", "NG", None), "invalid exit lane")
