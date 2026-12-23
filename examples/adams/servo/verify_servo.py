"""Offline numerical checks for a closed / disabled pair of servo runs."""

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import sys


COLUMNS = ("t_s,target_m,position_m,feedback_m,speed_m_s,voltage_V,current_A,"
           "torque_Nm,drive_N,load_N,total_N,echo_N,enabled").split(",")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    with Path(path).open("rb") as stream:
        payload = stream.read(2_000_001)
    require(0 < len(payload) <= 2_000_000, "Empty or oversized input")
    return payload.decode("utf-8-sig"), hashlib.sha256(payload).hexdigest()


def numbers(fields, size, where):
    require(len(fields) == size, "Wrong column count at " + where)
    values = tuple(map(float, fields))
    require(all(math.isfinite(v) for v in values), "Non-finite number at " + where)
    return values


def parse_csv(text):
    reader = csv.reader(io.StringIO(text), strict=True)
    require(next(reader, []) == COLUMNS, "Unexpected CSV header")
    rows = [numbers(row, len(COLUMNS), f"CSV line {n}") for n, row in enumerate(reader, 2)]
    require(len(rows) in (801, 1601), "Expected an 800 ms run at 1 or 0.5 ms")
    return rows


def parse_req(text):
    lines = text.splitlines()
    require(len(lines) >= 6 and len(lines) % 2 == 0, "Missing or truncated REQ")
    require(lines[0].strip().startswith("A.R3 ") and lines[1].strip() == "! cart_axis"
            and lines[2].split()[:2] == ["1", "M_KGS_N_RACA"]
            and len(lines[2].split()) == 3 and float(lines[2].split()[2]) == 1
            and lines[3].split() == ["1", "5", "0", "0", "0"], "Wrong REQ header or units")
    data = []
    for j in range(4, len(lines), 2):
        t, = numbers(lines[j].split(), 1, f"REQ line {j+1}")
        x, force, *unused = numbers(lines[j+1].split(), 6, f"REQ line {j+2}")
        require(not any(unused), f"Unexpected extra REQ channels at {t} s")
        data.append((t, x, force))
    return data


def rounded_match(measured, expected):
    # REQUEST prints six significant digits.
    if expected == 0:
        return measured == 0
    return abs(measured - expected) <= 0.501 * 10 ** (math.floor(math.log10(abs(expected))) - 5)


def evaluate(rows, req, closed):
    h = 0.8 / (len(rows) - 1)
    start, load, release = (round(t/h) for t in (0.020, 0.350, 0.450))
    a = math.exp(-h * 2 / 0.010)
    current = x1 = x2 = last_force = 0.0
    t_ref = x_ref = v_ref = 0.0
    peak_deviation = 0.0
    j = 0
    for k, row in enumerate(rows):
        t, target, x, feedback, speed, voltage, amps, torque, drive, ext, total, echo, enabled = row
        require(abs(t - k*h) < 1e-12, f"Unexpected grid at index {k}")
        require(target == (0.010 if k >= start else 0.0)
                and ext == (-4 if load <= k < release else 0)
                and enabled == int(closed or k < load), f"Wrong test inputs at index {k}")
        v = (x1 - x2) / h
        u = enabled * min(8, max(-8, 1000*(target - x1) - 30*v))
        current = a*current + (1-a)*(u - 0.1*v/0.010)/2
        expected = (x1, v, u, current, current*0.1, current*10,
                    current*10 + ext, current*10 + ext)
        actual = (feedback, speed, voltage, amps, torque, drive, total, echo)
        for value, ref, name in zip(actual, expected, COLUMNS[3:9] + COLUMNS[10:12]):
            require(abs(value - ref) < 1e-9, f"Inconsistent {name} at index {k}")

        # Independent impulse integration for the frictionless 2 kg mass.
        # Each new command acts only during the final h/100 of its interval.
        events = [(k*h, total)]
        if total != last_force:
            events.insert(0, (k*h - h/100, last_force))
        for instant, force in events:
            require(j < len(req), f"Missing REQ row {j}")
            tq, xq, fq = req[j]
            require(abs(tq - instant) < 1e-12 and rounded_match(fq, force),
                    f"REQ time or signed force mismatch at row {j}")
            dt = instant - t_ref
            x_ref += dt * v_ref + dt*dt*force/4
            v_ref += dt * force/2
            t_ref = instant
            require(abs(xq - x_ref) < 2e-6, f"REQ displacement differs from mechanics at row {j}")
            j += 1
        require(rounded_match(xq, x), f"CSV and REQ positions disagree at index {k}")
        peak_deviation = max(peak_deviation, abs(x - x_ref))
        x2, x1, last_force = x1, x, total

    require(j == len(req), "Unexpected extra REQ rows")
    pos = [row[2] * 1000 for row in rows]
    overshoot = max(0.0, max(pos[:load]) - 10) * 10
    require(overshoot < 5 and max(abs(p - 10) for p in pos[round(.250/h):load]) <= .2,
            "Failed the initial tracking test")
    worst = max(abs(p - 10) for p in pos[load:])
    outside = [i for i in range(release, len(pos)) if abs(pos[i] - 10) > .2]
    settled = 1 + max(outside, default=release-1)
    recovery = (settled - release) * h if settled < len(pos) else None
    if closed:
        require(worst < 1.5 and recovery is not None and recovery <= .2 and abs(pos[-1] - 10) < .05,
                "Closed-loop disturbance rejection failed")
    else:
        require(abs(pos[-1] - 10) > 5 and recovery is None, "Voltage removal had insufficient effect")
    return dict(samples=len(rows), request_rows=j, overshoot_pct=overshoot,
                peak_abs_voltage_V=max(abs(r[5]) for r in rows),
                peak_abs_current_A=max(abs(r[6]) for r in rows),
                max_position_residual_mm=peak_deviation*1000, terminal_mm=pos[-1],
                peak_disturbance_error_mm=worst,
                recovery_ms=None if recovery is None else recovery*1000)


def verify(closed_csv, closed_req, cut_csv, cut_req):
    files = [read(p) for p in (closed_csv, closed_req, cut_csv, cut_req)]
    closed, cut = (parse_csv(files[i][0]) for i in (0, 2))
    require(len(closed) == len(cut), "Mismatched sample grids")
    h = .8/(len(closed)-1)
    n = round(.35/h)
    require(all(abs(x-y) < 1e-9 for a, b in zip(closed[:n], cut[:n]) for x, y in zip(a, b)),
            "Traces diverged before the disturbance")
    normal = evaluate(closed, parse_req(files[1][0]), True)
    disabled = evaluate(cut, parse_req(files[3][0]), False)
    return dict(status="NUMERICAL_CHECKS_PASSED", solver="NOT_RUN", provenance_verified=False,
                grid_ms=h*1000, common_prefix_samples=n, closed=normal, cut=disabled,
                terminal_gap_mm=normal["terminal_mm"] - disabled["terminal_mm"],
                sha256=dict(zip(("closed_csv", "closed_req", "cut_csv", "cut_req"),
                                (item[1] for item in files))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("closed_csv", "closed_req", "cut_csv", "cut_req"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(**vars(args)), indent=2, allow_nan=False))
    except (OSError, ValueError, csv.Error) as exc:
        print(f"Rejected: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
