"""Screen every tuple for a horizontal, repeating ball-screw axis."""

from itertools import product
from math import fsum, pi, sqrt

from .checks import check, validate


def _motion(duty):
    stroke, speed, accel = duty["stroke_mm"], duty["speed_mm_s"], duty["accel_mm_s2"]
    # The two ramps together need speed**2 / accel millimetres.
    triangular = stroke * accel <= speed**2
    top = sqrt(stroke * accel) if triangular else speed
    ramp = top / accel
    cruise = 0 if triangular else (stroke * accel - speed**2) / (accel * top)
    phases = []
    for side, sign, end in (("forward", 1, "far"), ("return", -1, "home")):
        for part, time, v0, v1, a in (
            ("accel", ramp, 0, top, accel),
            ("cruise", cruise, top, top, 0),
            ("decel", ramp, top, 0, -accel),
            ("dwell", duty["dwell_s"], 0, 0, 0),
        ):
            if time == 0:
                continue
            resistance = 0 if part == "dwell" else duty[side + "_n"]
            phases.append({
                "name": (end if part == "dwell" else side) + "_" + part,
                "duration_s": time, "start_mm_s": sign * v0, "end_mm_s": sign * v1,
                "accel_mm_s2": sign * a, "distance_mm": (v0 + v1) * time / 2,
                "force_n": sign * (resistance + duty["mass_kg"] * a / 1000),
            })
    return {"shape": "triangle" if triangular else "trapezoid",
            "peak_mm_s": top, "accel_s": ramp, "cruise_s": cruise,
            "cycle_s": fsum(p["duration_s"] for p in phases), "phases": phases}


def _transfer(torque, speed, stage):
    # The downstream power sign determines which direction losses act.
    if torque * speed < 0:
        return torque * stage["eta_back"]
    return torque / stage["eta_drive"]


def _equivalent(radial, thrust, x, y):
    return max(radial, x * radial + y * abs(thrust))


def _shaft(screw, span):
    # Inertia uses the full nominal cylinder. The first bending mode and
    # pinned-pinned Euler load use a uniform root-diameter steel shaft.
    density, modulus = 7850, 210e9
    diameter, root = screw["diameter_mm"] / 1000, screw["root_mm"] / 1000
    inertia = density * pi * diameter**4 * span / 32
    area = pi * root**2 / 4
    second_moment = pi * root**4 / 64
    critical = 30 * pi / span**2 * sqrt(modulus * second_moment / (density * area))
    euler = pi**2 * modulus * second_moment / span**2
    return inertia, critical, euler


def _evaluate(duty, motion, motor, screw, bearing, reducer):
    phases, cycle = motion["phases"], motion["cycle_s"]
    lead, ratio = screw["lead_mm"], reducer["ratio"]
    radius = lead / (2000 * pi)
    shaft, critical, euler = _shaft(screw, duty["span_mm"] / 1000)
    reflected = reducer["input_kg_m2"] + (shaft + duty["mass_kg"] * radius**2) / ratio**2
    inertia_ratio = reflected / motor["rotor_kg_m2"]
    rpm = 60 * motion["peak_mm_s"] / lead
    radial = duty["radial_n"]
    spectrum = []
    for p in phases:
        alpha = p["accel_mm_s2"] / (1000 * radius)
        velocity = (p["start_mm_s"] + p["end_mm_s"]) / 2
        thrust = p["force_n"]
        thread = _transfer(thrust * radius, velocity, screw)
        output = thread + shaft * alpha
        drive = _transfer(output / ratio, velocity, reducer)
        # Translation and shaft acceleration were already counted downstream.
        drive += (reducer["input_kg_m2"] + motor["rotor_kg_m2"]) * ratio * alpha
        spectrum.append({
            "name": p["name"], "turns": p["distance_mm"] / lead,
            "screw_nm": thread, "output_nm": output, "motor_nm": drive,
            "bearing_n": _equivalent(radial, thrust, bearing["x"], bearing["y"]),
        })

    def torque_stats(key):
        peak = max(abs(row[key]) for row in spectrum)
        integral = fsum(row[key]**2 * p["duration_s"] for row, p in zip(spectrum, phases))
        return peak, sqrt(integral / cycle)

    turns = fsum(row["turns"] for row in spectrum)
    mean_rpm = 60 * turns / cycle

    def rolling_life(loads, rating):
        damage = fsum(abs(load)**3 * row["turns"] for load, row in zip(loads, spectrum))
        equivalent = (damage / turns)**(1 / 3)
        return equivalent, 1e6 * (rating / equivalent)**3 / (60 * mean_rpm)

    motor_peak, motor_rms = torque_stats("motor_nm")
    output_peak, output_rms = torque_stats("output_nm")
    axial = max(abs(p["force_n"]) for p in phases)
    static = _equivalent(radial, axial, bearing["x0"], bearing["y0"])
    screw_eq, screw_life = rolling_life((p["force_n"] for p in phases), screw["dynamic_n"])
    bearing_eq, bearing_life = rolling_life((s["bearing_n"] for s in spectrum), bearing["dynamic_n"])
    checks = [
        check("motor_interface", motor["shaft_mm"], reducer["input_mm"], "mm", "="),
        check("screw_interface", screw["drive_mm"], reducer["output_mm"], "mm", "="),
        check("bearing_interface", screw["journal_mm"], bearing["bore_mm"], "mm", "="),
        check("motor_speed", rpm * ratio, motor["max_rpm"], "rpm"),
        check("motor_peak", motor_peak, motor["peak_nm"], "N·m"),
        check("motor_rms", motor_rms, motor["continuous_nm"], "N·m"),
        check("motor_inertia", inertia_ratio, motor["max_inertia_ratio"], "1"),
        check("screw_speed", rpm, screw["max_rpm"], "rpm"),
        check("screw_dn", screw["diameter_mm"] * rpm, screw["dn_mm_rpm"], "mm·rpm"),
        check("screw_critical", rpm, 0.8 * critical, "rpm"),
        check("screw_buckling", axial, euler / 2, "N"),
        check("screw_static", axial, screw["static_n"] / 2, "N"),
        check("screw_life", screw_life, duty["life_h"], "h", ">="),
        check("bearing_speed", rpm, bearing["max_rpm"], "rpm"),
        check("bearing_static", static, bearing["static_n"] / 2, "N"),
        check("bearing_life", bearing_life, duty["life_h"], "h", ">="),
        check("reducer_speed", rpm * ratio, reducer["max_input_rpm"], "rpm"),
        check("reducer_peak", output_peak, reducer["peak_nm"], "N·m"),
        check("reducer_rms", output_rms, reducer["continuous_nm"], "N·m"),
    ]
    reasons = [c["key"] for c in checks if not c["pass"]]
    metrics = {
        "screw_rpm": rpm, "motor_rpm": rpm * ratio,
        "screw_kg_m2": shaft, "reflected_kg_m2": reflected, "inertia_ratio": inertia_ratio,
        "motor_peak_nm": motor_peak, "motor_rms_nm": motor_rms,
        "output_peak_nm": output_peak, "output_rms_nm": output_rms,
        "peak_axial_n": axial, "screw_eq_n": screw_eq, "bearing_eq_n": bearing_eq,
        "bearing_static_n": static, "critical_rpm": critical, "euler_n": euler,
        "screw_life_h": screw_life, "bearing_life_h": bearing_life, "mean_screw_rpm": mean_rpm,
    }
    return {
        "ids": {"motor": motor["id"], "screw": screw["id"],
                "bearing": bearing["id"], "reducer": reducer["id"]},
        "feasible": not reasons,
        "cost_points": sum(c["cost_points"] for c in (motor, screw, bearing, reducer)),
        "worst_utilization": max(c["utilization"] for c in checks if c["utilization"] is not None),
        "metrics": metrics, "checks": checks, "reasons": reasons, "spectrum": spectrum,
    }


def select(request: dict) -> dict:
    """Evaluate a closed schema-1 request without changing it or writing files."""
    validate(request)
    duty = request["duty"]
    motion = _motion(duty)
    groups = (request["motors"], request["screws"], request["bearings"], request["reducers"])
    rows = [_evaluate(duty, motion, *parts) for parts in product(*groups)]
    rows.sort(key=lambda r: (not r["feasible"], r["cost_points"], r["worst_utilization"],
                             *r["ids"].values()))
    count = sum(row["feasible"] for row in rows)
    return {"schema": 1, "status": "PASS" if count else "FAIL", "total": len(rows),
            "feasible_count": count, "motion": motion, "combinations": rows}
