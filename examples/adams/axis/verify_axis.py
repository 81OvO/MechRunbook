"""Recompute the SI mechanics, feedback and timing of four recorded axis runs."""
import argparse
import csv
import io
import json
import math
from pathlib import Path
import sys

from axis_plant import CASES, digest, read, reduce_mechanism, render, require


COLUMNS = ("t_s,target_m,position_m,feedback_m,speed_m_s,angle_rad,omega_rad_s,"
           "voltage_V,current_A,torque_Nm,load_N,drive_echo_N,load_echo_N,enabled").split(",")


def values(fields, n):
    require(len(fields) == n, "Wrong field count")
    v = tuple(map(float, fields))
    require(all(map(math.isfinite, v)), "Non-finite number")
    return v


def parse_csv(raw, dt):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    require(next(reader, []) == COLUMNS, "Unexpected CSV header")
    rows = [values(row, len(COLUMNS)) for row in reader]
    require(len(rows) == round(.9/dt) + 1, "Wrong CSV length")
    return rows


def parse_req(raw):
    lines = raw.decode("ascii").splitlines()
    require(len(lines) >= 6 and len(lines) % 2 == 0 and lines[0].strip().startswith("A.R3 ")
            and lines[1].strip() == "! screw_axis" and lines[2].split()[:2] == ["1", "M_KGS_N_RACA"]
            and values(lines[2].split()[2:], 1) == (1,)
            and lines[3].split() == ["1", "5", "0", "0", "0"], "Unexpected REQ format or units")
    rows = []
    for i in range(4, len(lines), 2):
        t, = values(lines[i].split(), 1)
        x, drive, ext, *other = values(lines[i+1].split(), 6)
        require(not any(other), "Unexpected REQ channel")
        rows.append((t, x, drive, ext))
    return rows


def agrees(actual, expected):
    # ASCII A.R3 REQUEST values have six significant figures.
    if expected == 0:
        return actual == 0
    return abs(actual - expected) <= .501 * 10**(math.floor(math.log10(abs(expected))) - 5)


def evaluate(plant, rows, req, dt, closed):
    m = plant["mechanism"]
    r = m["lead_mm_rev"] / (2000 * math.pi)
    # Independent rotational balance on the screw side. The ADM instead
    # reflects the rotating inertia into its single translating coordinate.
    inertia = math.fsum(p["mass_kg"] * r*r if p["motion"] == "linear" else p["inertia_kg_m2"]
                        for p in m["parts"] if p["motion"] != "fixed")
    advance, reverse, load, release = (round(t/dt) for t in (.020, .250, .500, .600))
    armature = math.exp(-dt*2/.004)
    old_x = older_x = amps = prev_t = theta = omega = peak = 0.
    last = (0., 0.)
    j = 0
    for k, row in enumerate(rows):
        t, target, x, sense, speed, angle, w, voltage, current, torque, ext, drive, load_echo, enable = row
        ref = 0 if k < advance else .003 if k < reverse else -.002
        require(abs(t - k*dt) < 1e-12 and abs(target-ref) < 1e-14 and enable == int(closed or k < load)
                and ext == (-40 if load <= k < release else 0), f"Input or time mismatch at sample {k}")
        v = (old_x - older_x) / dt
        u = enable * max(-12, min(12, (2 * (ref-old_x) - .018*v) / r))
        amps = armature * amps + (1-armature) * (u - .05*v/r) / 2
        expected = [old_x, v, x/r, v/r, u, amps, .05*amps, ext, torque/r, ext]
        for field, value, goal in zip(COLUMNS[3:13], row[3:13], expected, strict=True):
            tol = 1e-7 if field.endswith("_N") else 1e-10
            require(abs(value - goal) <= tol, f"{field} mismatch at sample {k}")
        require(m["min_mm"] < 1000*x < m["max_mm"], f"SW stroke exceeded at sample {k}")
        commands = (torque, ext)
        events = [(k*dt, commands)]
        if k and commands != last:
            events.insert(0, (k*dt - dt/100, last))
        for instant, (tau, force) in events:
            require(j < len(req), "Truncated REQ")
            tq, xq, fq, lq = req[j]
            require(abs(tq - instant) < 1e-12 and agrees(fq, tau/r) and agrees(lq, force),
                    f"REQ input hold, time or force mismatch at row {j}")
            duration = instant - prev_t
            alpha = (tau + force*r) / inertia
            theta += omega*duration + .5*alpha*duration**2
            omega += alpha*duration
            prev_t = instant
            peak = max(peak, abs(theta*r - xq))
            require(peak < 2e-6, f"Rotational balance failed at REQ row {j}")
            j += 1
        require(agrees(xq, x), f"CSV and REQ positions disagree at sample {k}")
        last, older_x, old_x = commands, old_x, x
    require(len(req) == j, "Unexpected extra REQ rows")
    pos = [1000*row[2] for row in rows]
    require(max(abs(x-3) for x in pos[round(.2/dt):reverse]) <= .15
            and max(abs(x+2) for x in pos[round(.45/dt):load]) <= .15,
            "Did not track both targets")
    require(min(row[11] for row in rows) < -1 and max(row[11] for row in rows) > 1,
            "No signed force reversal")
    error = max(abs(x+2) for x in pos[load:])
    outside = [i for i in range(release, len(pos)) if abs(pos[i]+2) > .05]
    inside = 1 + max(outside, default=release-1)
    recovery = (inside-release)*dt if inside < len(pos) else None
    if closed:
        require(error < 1 and abs(pos[-1]+2) < .02 and recovery is not None and recovery <= .2,
                "Closed-loop rejection failed")
    else:
        require(pos[-1] < -2.8 and recovery is None, "Missing drift after voltage cutoff")
    return dict(samples=len(rows), req_samples=j, changed_frames=j-len(rows), step_ms=dt*1000,
                edge_window_us=dt*1e4, max_mechanical_residual_um=peak*1e6,
                forward_max_mm=max(pos[:reverse]), reverse_min_mm=min(pos[reverse:load]),
                terminal_mm=pos[-1], terminal_deg=math.degrees(rows[-1][5]),
                peak_disturbance_error_mm=error, recovery_ms=None if recovery is None else recovery*1000,
                peak_abs_current_A=max(abs(row[8]) for row in rows),
                peak_abs_torque_Nm=max(abs(row[9]) for row in rows),
                signed_drive_range_N=[min(row[11] for row in rows), max(row[11] for row in rows)])


def verify_case(sw, folder, case):
    files = render(sw, case)
    for name, content in files.items():
        require(read(folder/name) == content, f"Changed {case} {name} or SW source")
    dt, closed = CASES[case]
    for name in ("samples.csv", "model/screw_axis.req"):
        files[name] = read(folder/name)
    rows = parse_csv(files["samples.csv"], dt)
    result = evaluate(reduce_mechanism(sw), rows, parse_req(files["model/screw_axis.req"]), dt, closed)
    result["sha256"] = {name: digest(raw) for name, raw in files.items()}
    return rows, result


def verify(sw, root):
    plant = reduce_mechanism(sw)
    traces, stats = {}, {}
    for case in CASES:
        traces[case], stats[case] = verify_case(sw, root / case, case)
    for suffix, count in (("", 500), ("fine", 1000)):
        a, b = (traces[mode + suffix][:count] for mode in ("closed", "cut"))
        require(all(abs(x-y) < 1e-8 for u, v in zip(a, b) for x, y in zip(u, v)),
                "Modes disagree before load application")
    sensitivity = {}
    for mode in ("closed", "cut"):
        fine = mode + "fine"
        dx = max(abs(x[2]-y[2]) for x, y in zip(traces[mode], traces[fine][::2], strict=True))*1000
        final = abs(stats[mode]["terminal_mm"] - stats[fine]["terminal_mm"])
        disturbance = abs(stats[mode]["peak_disturbance_error_mm"] - stats[fine]["peak_disturbance_error_mm"])
        require(dx < .2 and final < .03 and disturbance < .03, f"Excessive step sensitivity in {mode}")
        sensitivity[mode] = dict(max_common_grid_delta_mm=dx, terminal_delta_mm=final, peak_error_delta_mm=disturbance)
    return dict(status="NUMERICAL_CHECKS_PASSED", solver="NOT_RUN", provenance_verified=False,
                sw_sha256=plant["sw_sha256"], lead_mm_rev=plant["mechanism"]["lead_mm_rev"],
                linear_kg=plant["linear_kg"], rotary_kg_m2=plant["rotary_kg_m2"],
                equivalent_kg=plant["equivalent_kg"], cases=stats, sensitivity=sensitivity)


def compare(base, variant):
    require(base["sw_sha256"] != variant["sw_sha256"] and
            not math.isclose(abs(base["lead_mm_rev"]), abs(variant["lead_mm_rev"]), rel_tol=1e-6),
            "Expected distinct pitch magnitudes")
    require(not math.isclose(base["equivalent_kg"], variant["equivalent_kg"], rel_tol=1e-6),
            "Reflected inertia did not change")
    delta = {}
    for case in CASES:
        a, b = base["cases"][case], variant["cases"][case]
        delta[case] = {name: b[name]-a[name] for name in
                       ("terminal_mm", "terminal_deg", "peak_disturbance_error_mm", "peak_abs_current_A")}
        require(abs(delta[case]["peak_disturbance_error_mm"]) > 1e-4, "Unchanged disturbance response")
    return dict(base=base, variant=variant, variant_minus_base=delta)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sw", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--variant", nargs=2, type=Path, metavar=("SW", "FOLDER"))
    args = p.parse_args()
    try:
        result = verify(read(args.sw), args.folder)
        if args.variant:
            sw, folder = args.variant
            result = compare(result, verify(read(sw), folder))
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OverflowError, OSError, csv.Error) as exc:
        print("Rejected:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
