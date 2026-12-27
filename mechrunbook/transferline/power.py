"""Seven drive channels. Piecewise duty and synchronous supply bounds."""
from math import pi, sqrt

from .timing import AXES

GRAVITY = 9.80665


def ramps(move):
    path = move["motion"]
    begin, end = move["start_s"], move["end_s"]
    up = begin + path["rise_s"]
    down = up + path["cruise_s"]
    sign = 1 if next(iter(move["changes"].values())) > 0 else -1
    acceleration = sign * path["accel_mm_s2"] / 1000
    return ((begin, up, acceleration), (up, down, 0.), (down, end, -acceleration))


def jaw_duty(station, gate, motor, cycle, duty):
    """Both jaws translate with Y even with their own screws stationary.

    Reference the OK lane. Reverse the lane to exchange the two drives.
    Positive actuator thrust acts inward on each jaw. The jaw guide takes
    loads transverse to its screw, including the X transport reactions.
    """
    phases = cycle["phases_s"]
    grip = gate["capacity"]["jaw_N"]
    handling = station["handling"]
    jaw_mass = motor["mass_kg"]
    drive = gate["drives"]["y"]
    carrier_limit = max(drive["accel_mm_s2"], drive["brake_mm_s2"]) / 1000
    # This includes the worst acceleration/braking load in pressline, without
    # relying on a favorable sign of slide friction during an emergency.
    swing = handling["required_N"]["y"] / 2 + jaw_mass * carrier_limit
    duty("grip", phases["close"][1], phases["divert"][0], loads=(grip, grip))
    for move in cycle["moves"]:
        if move["axis"] != "y":
            continue
        carried = move["name"] == "divert"
        preload = grip if carried else 0.
        limit = swing if carried else jaw_mass * carrier_limit
        for t0, t1, a in ramps(move):
            change = (handling["ring_mass_kg"] * a + handling["drag_N"]) / 2 if carried else 0.
            normal = [preload + change, preload - change]
            thrust = [normal[0] + jaw_mass * a, normal[1] - jaw_mass * a]
            duty("grip" if carried else "open_hold", t0, t1,
                 carrier=dict(move=move["name"], acceleration_m_s2=a, normal_N=normal,
                              motor_thrust_N=thrust, bound_N=[preload + limit, preload - limit]))
    return dict(order="negative Y, positive Y for OK. Exchange for NG.",
                carrier_limit_m_s2=carrier_limit, inertia_bound_N=jaw_mass * carrier_limit,
                normal_bound_N=handling["normal_range_N"][1], thrust_bound_N=grip + swing)


def evaluate(spec, station, cycle, audit):
    gate, layout = spec["station"], spec["layout"]
    phases = cycle["phases_s"]
    axes = gate["drives"] | spec["drives"]
    payload = station["handling"]["ring_mass_kg"]
    pressure = gate["requirements"]["force_N"]
    trip = station["faults"]["force_trip"]["peak_N"]
    # The X slide carries the Y stage and the latter carries both jaws.
    masses = {k: motor["mass_kg"] for k, motor in spec["motors"].items()}
    for axis, lower in (("x", masses["y"]), ("y", 2 * masses["jaw"])):
        if masses[axis] < lower:
            audit.add("moving_mass", axis=axis, actual_kg=masses[axis], minimum_kg=lower)
    schedule = []
    results = {}
    for name in AXES:
        motor, drive = spec["motors"][name], axes[name]
        count = 2 if name == "jaw" else 1
        radius = motor["lead_mm_rev"] / (2000 * pi)
        inertia = motor["motor_kg_m2"]
        efficiency = motor["efficiency"]
        gravity = motor["mass_kg"] * GRAVITY if name in ("z", "probe") else 0.
        segments = []
        velocities = []

        def duty(label, t0, t1, a=0., velocity=0., extra_mass=0., drag=0., loads=(0., 0.),
                 carrier=None, response=None):
            if t1 <= t0:
                return
            m = motor["mass_kg"] + extra_mass
            thrust = [m * a + gravity + drag + load for load in loads]
            # In motion, conservatively add absolute rotor and reflected
            # thrust torques. At rest retain sign for integration across zero.
            torque = [(abs(f) * radius / efficiency + abs(inertia * a / radius)) if velocity
                      else f * radius / efficiency for f in thrust]
            peak = max(map(abs, torque))
            square = (torque[0] ** 2 + torque[0] * torque[1] + torque[1] ** 2) / 3
            squares = [square] * count
            sum_peak_square = count * peak ** 2
            if carrier:
                # Store the individual jaw loads. The larger magnitude is
                # the constant single-drive demand over this subinterval.
                torques = [v * radius / efficiency for v in carrier["motor_thrust_N"]]
                peak = max(map(abs, torques))
                thrust = [max(map(abs, carrier["motor_thrust_N"]))] * 2
                squares = [t * t for t in torques]
                sum_peak_square = sum(squares)
                carrier["torque_Nm"] = torques
                bound = [v * radius / efficiency for v in carrier["bound_N"]]
                response = max(map(abs, bound)), 0., sum(t * t for t in bound)
            shaft = peak * velocity / radius
            loss_factor = motor["rated_loss_W"] / motor["continuous_Nm"] ** 2
            idle = count * motor["idle_W"]
            supply = count * shaft + loss_factor * sum_peak_square + idle
            moment, shaft_limit, loss_square = response or (peak, shaft, sum_peak_square)
            row = dict(name=label, start_s=t0, end_s=t1, acceleration_m_s2=a, speed_m_s=velocity,
                       thrust_N=thrust, peak_Nm=peak, mean_square_by_motor_Nm2=squares, shaft_W=shaft,
                       mean_copper_W=loss_factor * sum(squares), supply_W=supply,
                       response_Nm=moment, response_shaft_W=shaft_limit,
                       response_supply_W=count * shaft_limit + loss_factor * loss_square + idle)
            if carrier:
                row["carrier"] = carrier
            segments.append(row)
            velocities.append(velocity)

        for move in cycle["moves"]:
            if move["axis"] != name:
                continue
            path, event = move["motion"], move["name"]
            stages = ramps(move)
            direction = 1 if stages[0][2] > 0 else -1
            loaded = event in ("inlet", "outlet", "infeed", "outfeed", "divert")
            extra = payload if loaded else 0.
            friction = motor["friction_N"]
            if loaded and name in ("x", "y"):
                friction += station["handling"]["drag_N"]
            speed = path["peak_mm_s"] / 1000
            # Delay can take a short triangular stroke above nominal peak speed.
            # Bound the whole delay by acceleration or coast at that faster speed.
            delay = gate["faults"]["delay_s"]
            acceleration = stages[0][2]
            vmax = min(drive["speed_mm_s"] / 1000, speed + abs(acceleration) * delay)
            moments = [abs((motor["mass_kg"] + extra) * a + gravity + direction * friction)
                       * radius / efficiency + abs(inertia * a / radius) for a in (acceleration, 0.)]
            moment = max(moments)
            response = (moment, moment * vmax / radius, count * moment ** 2) if delay else None
            for begin_t, end_t, accel in stages:
                duty(event, begin_t, end_t, accel, speed, extra, direction * friction, response=response)
        if name == "z":
            for event, force in (("load", (0., -pressure)), ("hold", (-pressure, -pressure)),
                                 ("unload", (-pressure, 0.))):
                duty(event, *phases[event], loads=force)
        if name == "jaw":
            jaw = jaw_duty(station, gate, motor, cycle, duty)

        cursor = 0.
        for row in sorted(segments, key=lambda x: x["start_s"]):
            duty("idle", cursor, row["start_s"])
            cursor = row["end_s"]
        duty("idle", cursor, cycle["period_s"])
        segments.sort(key=lambda x: x["start_s"])
        # A sustained run on either lane can heat the same motor every pitch.
        # Integrate each physical motor before choosing the hotter one.
        per_motor = [sqrt(sum((s["end_s"] - s["start_s"]) * s["mean_square_by_motor_Nm2"][j]
                              for s in segments) / cycle["period_s"]) for j in range(count)]
        rms = max(per_motor)
        hot = per_motor.index(rms)
        for s in segments:
            s["mean_square_Nm2"] = s["mean_square_by_motor_Nm2"][hot]
        schedule.extend(dict(row, axis=name) for row in segments)
        response_torque = max(s["response_Nm"] for s in segments)
        response_shaft = max(s["response_shaft_W"] for s in segments)
        peak = max(s["peak_Nm"] for s in segments)
        shaft = max(s["shaft_W"] for s in segments)
        rpm = max(velocities) / radius * 30 / pi
        # Full speed cap, full payload, adverse gravity, no favorable friction.
        mass = motor["mass_kg"] + (payload if name in ("x", "y", "inlet", "outlet") else 0.)
        velocity = drive["speed_mm_s"] / 1000
        decel = drive["brake_mm_s2"] / 1000
        brake = (mass * decel + gravity) * radius / efficiency + inertia * decel / radius
        # Require passive hold against an interrupted force test or clamped jaw.
        hold_force = (max(gravity, abs(gravity - trip), abs(gravity - pressure)) if name == "z"
                      else jaw["thrust_bound_N"] if name == "jaw" else gravity)
        hold_brake = hold_force * radius / efficiency
        energy = .5 * velocity ** 2 * (mass + inertia / radius ** 2 + gravity / decel)
        trip_torque = abs(gravity - trip) * radius / efficiency if name == "z" else 0.
        transient_rpm = velocity / radius * 30 / pi
        actual = dict(peak_Nm=max(peak, trip_torque, response_torque), continuous_Nm=rms,
                      max_rpm=max(rpm, transient_rpm), brake_Nm=max(brake, hold_brake), brake_J=energy,
                      shaft_W=max(shaft, response_shaft))
        margins = {key: motor[key] - value for key, value in actual.items()}
        for channel, remaining in margins.items():
            if remaining < 0:
                audit.add("drive_capacity", axis=name, channel=channel, demand=actual[channel],
                          capacity=motor[channel])
        results[name] = dict(count=count, peak_Nm=peak, trip_Nm=trip_torque, rms_Nm=rms, rpm=rpm,
                             cap_rpm=transient_rpm, brake_Nm=brake, hold_brake_Nm=hold_brake,
                             brake_J=energy, shaft_W=shaft,
                             margins=margins, segments=segments, rms_by_motor_Nm=per_motor,
                             response_Nm=response_torque, response_shaft_W=response_shaft,
                             copper_J=sum(s["mean_copper_W"] * (s["end_s"] - s["start_s"]) for s in segments),
                             supply_bound_J=sum(s["supply_W"] * (s["end_s"] - s["start_s"]) for s in segments))
        if name == "jaw":
            results[name]["carrier"] = jaw
        if name in ("inlet", "outlet"):
            required = payload * max(drive["accel_mm_s2"], drive["brake_mm_s2"]) / 1000
            limit = payload * GRAVITY * layout["belt_mu"]
            if required > limit:
                audit.add("belt_slip", axis=name, traction_N=limit, demand_N=required)
            height = gate["geometry"]["ring_mm"][2]
            reach = required * height / (2 * payload * GRAVITY)
            if reach >= gate["geometry"]["ring_mm"][1] / 2:
                audit.add("belt_tip", axis=name, lever_mm=reach)
            results[name].update(traction_N=limit, transport_N=required, tip_offset_mm=reach)

    intervals = []
    press_motor = spec["motors"]["z"]
    trip_electric = (press_motor["idle_W"] + press_motor["rated_loss_W"]
                     * (results["z"]["trip_Nm"] / press_motor["continuous_Nm"]) ** 2)
    trip_peak = 0.
    times = sorted({t for s in schedule for t in (s["start_s"], s["end_s"])})
    for start, end in zip(times, times[1:]):
        active = [s for s in schedule if s["start_s"] <= start < s["end_s"]]
        if len(active) != len(AXES):
            raise ValueError("drive duty does not cover pitch exactly")
        air = layout["fixed_air_NL_min"]
        if any(s["axis"] == "jaw" and s["name"] in ("close", "open") for s in active):
            air += layout["jaw_air_NL_min"]
        if any(s["axis"] == "z" and s["name"] in ("load", "hold", "unload") for s in active):
            trip_peak = max(trip_peak, layout["fixed_W"] + trip_electric
                            + sum(s["supply_W"] for s in active if s["axis"] != "z"))
        intervals.append(dict(start_s=start, end_s=end, air_NL_min=air,
                              supply_W=layout["fixed_W"] + sum(s["supply_W"] for s in active),
                              response_W=layout["fixed_W"] + sum(max(s["response_supply_W"], s["supply_W"])
                                                                 for s in active),
                              active={s["axis"]: s["name"] for s in active if s["name"] != "idle"}))
    peak = max(intervals, key=lambda s: s["supply_W"])
    air = max(s["air_NL_min"] for s in intervals)
    if peak["supply_W"] > spec["requirements"]["max_power_W"]:
        audit.add("power", demand_W=peak["supply_W"], time_s=peak["start_s"])
    response_peak = max(intervals, key=lambda s: s["response_W"])
    if response_peak["response_W"] > spec["requirements"]["max_power_W"]:
        audit.add("response_power", demand_W=response_peak["response_W"], time_s=response_peak["start_s"])
    if trip_peak > spec["requirements"]["max_power_W"]:
        audit.add("trip_power", demand_W=trip_peak)
    if air > spec["requirements"]["max_air_NL_min"]:
        audit.add("air", demand_NL_min=air)
    return results, dict(peak_W=peak["supply_W"], trip_peak_W=trip_peak, at_s=peak["start_s"], peak_NL_min=air,
                         response_peak_W=response_peak["response_W"],
                         pitch_bound_J=sum(s["supply_W"] * (s["end_s"] - s["start_s"]) for s in intervals),
                         intervals=intervals, model="Upper duty estimate, no regeneration credit. Separate trip ratings.")
