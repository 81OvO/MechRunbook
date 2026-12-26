"""Compose sampled forward kinematics, loop closure, IK and continuation."""

from dataclasses import asdict
from fractions import Fraction
from hashlib import sha256
import json

import numpy as np

from .. import __version__
from .geometry import branch_report, reach_violations
from .model import BUDGET, Frame, Model, UNITS, parse
from .search import iterate, ranks


def _interval_margin(key, name, bound, measured, values, previous, time, adjustments):
    # Cancellation depends on the absolute samples, not just the step size.
    # Compare exact rational values of their shortest round-trip decimals.
    step = abs(Fraction(str(values[key])) - Fraction(str(previous["q"][key])))
    dt = Fraction(str(time)) - Fraction(str(previous["time_s"])) if name == "speed" else 1
    margin = Fraction(str(bound)) - step / dt
    raw = bound - abs(measured)
    if (raw < 0) != (margin < 0) or (raw == 0) != (margin == 0):
        adjustments.append({"joint": key, "criterion": name, "raw_margin": raw,
                            "decimal_margin": float(margin)})
    return float(margin)


def _limits(model, frame, values, previous):
    margin, steps, speeds, step_reserve, speed_reserve = {}, {}, {}, {}, {}
    adjustments = []
    for key, joint in model.moving.items():
        lo, hi = joint.limits
        margin[key] = min(values[key] - lo, hi - values[key])
        if previous is not None:
            steps[key] = values[key] - previous["q"][key]
            speeds[key] = steps[key] / (frame.time - previous["time_s"])
            if joint.max_step is not None:
                step_reserve[key] = _interval_margin(key, "step", joint.max_step, steps[key],
                                                     values, previous, frame.time, adjustments)
            if joint.max_speed is not None:
                speed_reserve[key] = _interval_margin(key, "speed", joint.max_speed, speeds[key],
                                                      values, previous, frame.time, adjustments)
    diagnostics = []
    for key, reserves in [("joint", margin), ("step", step_reserve), ("speed", speed_reserve)]:
        if any(v < 0 for v in reserves.values()):
            diagnostics.append(key + "_limit")
    return {"limit_margin": margin, "q_step": steps, "interval_speed": speeds,
            "step_margin": step_reserve, "speed_margin": speed_reserve,
            "roundoff_adjustments": adjustments}, diagnostics


def _attempt(model, frame, start, seed_id, free, scales, previous, outside):
    q, state, iterations, stop = iterate(model, frame, start, scales, free)
    values = dict(zip(model.moving, q.tolist()))
    options = model.options
    checks, diagnostics = _limits(model, frame, values, previous)
    rank, monitors, rank_errors = ranks(model, frame, state, free, scales)
    redundancy = int(free.sum()) - rank["passive"]["rank"] - rank["task"]["rank"]
    branches = branch_report(model, state.poses)
    if outside:
        diagnostics.append("outside_reach")
    if state.degenerate:
        diagnostics.append("degenerate_distance")
    if any(x["sign"] != x["expected_sign"] for x in branches):
        diagnostics.append("branch_mismatch")
    diagnostics.extend(rank_errors)
    if redundancy and not model.allow_redundancy:
        diagnostics.append("redundancy")
    if state.resolution_m > options.tolerance_m:
        diagnostics.append("resolution_limited")
    over = state.max_error_m > options.tolerance_m or state.max_error_rad > options.tolerance_rad
    if over:
        diagnostics.append("residual_exceeded")
        if any(v == 0 and k not in frame.given for k, v in checks["limit_margin"].items()):
            diagnostics.append("search_at_limit")
    if stop == "iteration_limit" or (over and stop == "stalled"):
        diagnostics.append(stop)
    status = "SOLVED"
    if diagnostics:
        status = "FAIL"
        direct_violation = any(checks[name].get(key, 0) < 0 for key in frame.given
                               for name in ("limit_margin", "step_margin", "speed_margin"))
        if ((over and free.any() and not outside and not direct_violation)
                or set(diagnostics) <= {"resolution_limited", "iteration_limit"}):
            # A limit reached during a local inverse search is not a proof of
            # global infeasibility. A prescribed out-of-range input is direct.
            status = "UNVERIFIED"
    return {
        "time_s": frame.time, "status": status, "diagnostics": diagnostics,
        "q": values, "poses": {key: p.report() for key, p in state.poses.items()},
        "free_ids": [key for key in model.moving if key not in frame.given],
        "ranks": rank, "redundancy": redundancy, "mobility": len(q) - rank["closure"]["rank"],
        "branches": branches, "monitors": monitors, "residuals": state.residuals,
        "outside_reach": outside,
        "degenerate_distances": state.degenerate,
        "max_error_m": state.max_error_m, "max_error_rad": state.max_error_rad,
        "resolution_m": state.resolution_m,
        "selected_seed": seed_id, "iterations": iterations, "search_stop": stop,
        **checks,
    }


def _frame(model: Model, frame: Frame, previous, scales):
    outside = reach_violations(model, frame)
    free = np.array([k not in frame.given for k in model.moving], dtype=bool)
    seeds = list(enumerate(model.seeds))
    if previous is not None:
        seeds.insert(0, (-1, np.array([previous["q"][k] for k in model.moving])))
    reference = seeds[0][1]
    seen = set()
    attempts = []
    best = priority = None
    for seed_id, seed in seeds:
        start = np.array([frame.given.get(k, v) for k, v in zip(model.moving, seed)], dtype=float)
        identity = tuple(start)
        if identity in seen:
            continue
        seen.add(identity)
        report = _attempt(model, frame, start, seed_id, free, scales, previous, outside)
        q = np.array([report["q"][k] for k in model.moving])
        distance = float(np.linalg.norm((q - reference)[free] / scales[free]))
        failed = report["status"] != "SOLVED"
        score = max(report["max_error_m"] / model.options.tolerance_m,
                    report["max_error_rad"] / model.options.tolerance_rad)
        # Numerically identical candidates keep the previous-frame start first.
        candidate = (failed, score if failed else 0, round(distance, 12))
        if priority is None or candidate < priority:
            priority, best = candidate, report
        attempts.append({"seed": seed_id, "distance": distance,
                         **{k: report[k] for k in ("status", "diagnostics", "iterations", "q",
                                                  "max_error_m", "max_error_rad", "search_stop")}})
    best["attempts"] = attempts
    return best


def _solve(model: Model, digest: str):
    frames = []
    scales = np.array([model.options.length_scale_m if j.type == "P" else 1.0
                       for j in model.moving.values()], dtype=float)
    for frame in model.frames:
        current = _frame(model, frame, frames[-1] if frames else None, scales)
        frames.append(current)
        if current["status"] != "SOLVED":
            break
    return {
        "schema": 1, "version": __version__, "input_sha256": digest,
        "status": frames[-1]["status"], "diagnostics": frames[-1]["diagnostics"],
        "units": UNITS.copy(), "frame": "world", "joint_ids": list(model.moving),
        "options": asdict(model.options), "requested_frames": len(model.frames), "frames": frames,
        "budget": {"upper_bounds": model.budget.copy(), "limits": BUDGET.copy()},
        "failed_index": len(frames) - 1 if frames[-1]["status"] != "SOLVED" else None,
        "coverage": {
            "step_limits": [k for k, j in model.moving.items() if j.max_step is not None],
            "speed_limits": [k for k, j in model.moving.items() if j.max_speed is not None],
            "branch_witnesses": [b.id for b in model.branches],
            "monitors": [m.id for m in model.monitors],
        },
        "continuous_check": False, "native_status": "NOT_RUN",
        "engineering_release": False, "safety_release": False,
        "limitations": [
            "Only the specified samples, constraints, targets and limits are checked.",
            "Local bounded searches do not enumerate all solutions or prove global infeasibility.",
            "Rank and redundancy are first-order diagnostics before active joint stops.",
            "Interval speeds are secants. Intermediate poses, peak speeds and collisions are unchecked.",
            "Ideal rigid geometry, no CAD, hardware or safety verification.",
        ],
    }


def solve_request(request):
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise", under="ignore"):
            model = parse(request)
            raw = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                             allow_nan=False).encode("utf-8")
            result = _solve(model, sha256(raw).hexdigest())
            json.dumps(result, allow_nan=False)
            return result
    except (ArithmeticError, np.linalg.LinAlgError) as exc:
        raise ValueError("spatial input exceeds supported numerical precision") from exc
