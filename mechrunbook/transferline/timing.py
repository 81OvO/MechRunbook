"""Compose the inlet, press, two-channel scanner and takeaway on one clock."""
from ..pressline.spec import checks, fields, require, scalar, vector
from ..pressline.trajectory import profile, sample
from ..verification.inputs import label, number, rows

EXTRA = ("inlet", "outlet", "probe")
AXES = (*EXTRA, "x", "y", "jaw", "z")


def validate(spec):
    fields(spec, {"schema", "station", "requirements", "layout", "schedule", "drives",
                  "motors", "triggers", "handoffs", "buffers"})
    require(type(spec["schema"]) is int and spec["schema"] == 1, "expected schema 1")
    req = spec["requirements"]
    checks(req, "period_s index_s barrier_s minimum_reserve_mm max_power_W max_air_NL_min max_stop_s")
    require(req["period_s"] > req["index_s"] + req["barrier_s"], "empty process window")
    layout = spec["layout"]
    checks(layout, "inlet_mm outlet_mm belt_mu probe_stroke_mm probe_gap_mm probe_offset_mm spot_mm",
           ["tolerance_stack_mm", "fixed_W", "fixed_air_NL_min", "jaw_air_NL_min"], ["head_mm"])
    vector(layout["head_mm"], 3)
    checks(spec["schedule"], "read_s settle_s confirm_s", ["outlet_start_s", "probe_delay_s"])
    fields(spec["drives"], set(EXTRA))
    for drive in spec["drives"].values():
        checks(drive, "speed_mm_s accel_mm_s2 brake_mm_s2 travel_mm")
    fields(spec["motors"], set(AXES))
    for motor in spec["motors"].values():
        checks(motor, "mass_kg lead_mm_rev motor_kg_m2 efficiency peak_Nm continuous_Nm max_rpm "
               "brake_Nm brake_J rated_loss_W shaft_W", ["friction_N", "idle_W"])
        require(motor["efficiency"] <= 1 and motor["continuous_Nm"] <= motor["peak_Nm"],
                "invalid motor rating")
    fields(spec["triggers"], {"inlet", "outlet", "close", "open", "probe_down", "probe_up",
                              "return_y", "retract"})
    for value in spec["triggers"].values():
        require(scalar(value) < 1, "trigger must be inside move")
    fields(spec["buffers"], {"OK", "NG"})
    for lane in spec["buffers"].values():
        fields(lane, {"slots", "hold_s"})
        number(lane["slots"], "lane capacity", 1, 10000, integer=True)
        scalar(lane["hold_s"])
    for item in rows(spec["handoffs"], "handoffs", 0, 256):
        fields(item, {"inlet", "outlet", "probe", "lane", "clear"})
        for channel in ("inlet", "outlet", "probe"):
            if item[channel] is not None:
                label(item[channel], channel)
        require(item["lane"] in ("OK", "NG", None), "invalid routed lane")
        require(item["clear"] is None or type(item["clear"]) is bool, "boolean or null clearance required")


def schedule(spec, station, audit):
    req, layout, plan = spec["requirements"], spec["layout"], spec["schedule"]
    inner, outer, _ = spec["station"]["geometry"]["ring_mm"]
    spot, offset = layout["spot_mm"], layout["probe_offset_mm"]
    if 2 * offset - spot < inner or 2 * offset + spot > outer or spot > min(layout["head_mm"][:2]):
        audit.add("probe_off_face", offset_mm=offset, spot_mm=spot)
    index = req["index_s"]
    window = req["period_s"] - req["barrier_s"]
    moves = []

    def external(name, axis, start, distance, key):
        drive = spec["drives"][axis]
        motion = profile(abs(distance), drive)
        if abs(distance) > drive["travel_mm"]:
            audit.add("travel", axis=axis, required_mm=abs(distance))
        end = start + motion["duration_s"]
        moves.append(dict(name=name, axis=axis, start_s=start, end_s=end, motion=motion,
                          changes={key: distance}))
        return end

    inlet = external("inlet", "inlet", 0, layout["inlet_mm"], "ring_x")
    outlet = external("outlet", "outlet", plan["outlet_start_s"], layout["outlet_mm"], "previous_x")
    ready = max(inlet + plan["settle_s"], outlet + plan["confirm_s"])
    if ready > index:
        audit.add("index_late", ready_s=ready, limit_s=index)
    phases = {}
    for leg in station["cycle"]["legs"]:
        phases[leg["name"]] = [index + leg["start_s"], index + leg["end_s"]]
        if leg["axis"] and leg["motion"]["distance_mm"]:
            moves.append(dict(name=leg["name"], axis=leg["axis"], start_s=index + leg["start_s"],
                              end_s=index + leg["end_s"], motion=leg["motion"],
                              changes={k: v - leg["start"][k] for k, v in leg["end"].items()
                                       if v != leg["start"][k]}))
    probe = phases["open"][1] + plan["probe_delay_s"]
    reading = external("probe_down", "probe", probe, -layout["probe_stroke_mm"], "head_z")
    confirm = reading + plan["read_s"]
    parked = external("probe_up", "probe", confirm, layout["probe_stroke_mm"], "head_z")
    finish = max(phases["reset"][1], parked + plan["confirm_s"], ready)
    if finish > window:
        audit.add("late_barrier", ready_s=finish, deadline_s=window)
    reserve = station["cycle"]["reserve_mm"] - layout["tolerance_stack_mm"]
    if reserve < req["minimum_reserve_mm"]:
        audit.add("working_reserve", available_mm=reserve, required_mm=req["minimum_reserve_mm"])
    gate = spec["station"]
    g = gate["geometry"]
    initial = station["cycle"]["legs"][0]["start"].copy()
    initial.update(ring_x=-g["pitch_mm"] - layout["inlet_mm"], previous_x=g["pitch_mm"],
                   head_z=g["deck_z_mm"] + g["ring_mm"][2] + layout["probe_gap_mm"] + layout["probe_stroke_mm"])
    cycle = dict(period_s=max(req["period_s"], finish + req["barrier_s"]), requested_s=req["period_s"],
                 index_s=index, index_ready_s=ready, ready_s=finish, margin_s=window - finish,
                 reserve_mm=reserve, phases_s=phases, read_s=[reading, confirm],
                 previous_exit_s=outlet + plan["confirm_s"], barrier_s=req["barrier_s"],
                 moves=sorted(moves, key=lambda m: m["start_s"]), initial=initial,
                 force_N=gate["requirements"]["force_N"])
    for move in moves:
        require(move["end_s"] > move["start_s"], "motion underflows timeline resolution")
    return cycle


def pose(cycle, t):
    state = cycle["initial"].copy()
    for move in cycle["moves"]:
        if t <= move["start_s"]:
            continue
        path = move["motion"]
        fraction = (1 if t >= move["end_s"] else
                    sample(path, t - move["start_s"])[0] / path["distance_mm"])
        for key, delta in move["changes"].items():
            state[key] += delta * fraction
    pressure = cycle["phases_s"]
    rising = pressure["load"]
    falling = pressure["unload"]
    if rising[0] < t < falling[1]:
        state["force"] = cycle["force_N"] * min(1., (t - rising[0]) / (rising[1] - rising[0]),
                                             (falling[1] - t) / (falling[1] - falling[0]))
    return state


def nominal_times(cycle):
    times = {0, cycle["period_s"]}
    for move in cycle["moves"]:
        a, path = move["start_s"], move["motion"]
        times.update((a, a + path["rise_s"], a + path["rise_s"] + path["cruise_s"], move["end_s"]))
    for interval in cycle["phases_s"].values():
        times.update(interval)
    return sorted(times)


def stopping(spec, cycle, audit):
    """Freeze commands at each injection. All active axes react, coast and brake."""
    gate = spec["station"]
    delay = gate["faults"]["delay_s"]
    axes = gate["drives"] | spec["drives"]
    fractions = gate["faults"]["triggers"] | spec["triggers"]
    result = {}
    for origin in cycle["moves"]:
        key = origin["name"]
        t = origin["start_s"] + fractions[key] * origin["motion"]["duration_s"]
        active = {}
        for move in cycle["moves"]:
            if not move["start_s"] < t < move["end_s"]:
                continue
            name = move["name"]
            axis = move["axis"]
            drive, path = axes[axis], move["motion"]
            distance = path["distance_mm"]
            pos, speed = sample(path, t - move["start_s"])
            accel, decel = drive["accel_mm_s2"], drive["brake_mm_s2"]
            rise = max(0, min(delay, (drive["speed_mm_s"] - speed) / accel))
            peak = speed + rise * accel
            drift = rise * (speed + peak) / 2 + peak * (delay - rise)
            brake = peak * peak / (2 * decel)
            margin = distance - pos - drift - brake
            dt = delay + peak / decel
            active[name] = dict(axis=axis, position_mm=pos, speed_mm_s=speed, peak_mm_s=peak,
                                rise_s=rise, delay_s=delay, delay_mm=drift, brake_mm=brake,
                                distance_mm=drift + brake, margin_mm=margin, stop_s=dt,
                                accel_mm_s2=accel, decel_mm_s2=decel,
                                direction={k: d / distance for k, d in move["changes"].items()})
            if margin < -1e-8:
                audit.add("brake_overrun", trigger=key, move=name, margin_mm=margin)
            if dt > spec["requirements"]["max_stop_s"]:
                audit.add("brake_time", trigger=key, move=name, actual_s=dt)
        require(key in active, "trigger underflows timeline resolution")
        result[key] = dict(trigger_s=t, active=active, stop_s=max(v["stop_s"] for v in active.values()),
                           quarantine=True, restart=False)
    return result


def stopped(start, branch, elapsed):
    state = start.copy()
    for axis in branch["active"].values():
        u, v = axis["speed_mm_s"], axis["peak_mm_s"]
        if elapsed < axis["rise_s"]:
            distance = elapsed * (u + axis["accel_mm_s2"] * elapsed / 2)
        elif elapsed < axis["delay_s"]:
            distance = axis["delay_mm"] - v * (axis["delay_s"] - elapsed)
        elif elapsed < axis["stop_s"]:
            dt = elapsed - axis["delay_s"]
            distance = axis["delay_mm"] + dt * (v - axis["decel_mm_s2"] * dt / 2)
        else:
            distance = axis["distance_mm"]
        for name, scale in axis["direction"].items():
            state[name] += scale * distance
    return state
