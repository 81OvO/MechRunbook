"""Bounded local damped least squares and differential rank checks."""

from math import pi

import numpy as np

from .geometry import State, evaluate
from .model import Frame, Model


def _rank(matrix, expected, options, *, nullspace=False):
    rows, columns = matrix.shape
    basis = None
    if not rows or not columns:
        values = np.empty(0)
        if nullspace:
            basis = np.eye(columns)
    elif nullspace:
        _, values, vt = np.linalg.svd(matrix, full_matrices=rows < columns)
    else:
        values = np.linalg.svd(matrix, compute_uv=False)
    reference = max(1.0, float(values[0])) if len(values) else 1.0
    rank = int(np.count_nonzero(values > options.rank_tolerance * reference))
    if nullspace and basis is None:
        basis = vt[rank:].T
    margin = None
    if expected:
        margin = float(values[expected - 1]) / reference if expected <= len(values) else 0.0
    return {"rows": rows, "columns": columns, "expected_rank": expected, "rank": rank,
            "singular_values": values.tolist(), "margin": margin}, basis


def ranks(model: Model, frame: Frame, state: State, free: np.ndarray, scales: np.ndarray):
    full, mobility = _rank(state.closure, model.expected_closure_rank, model.options,
                           nullspace=bool(model.monitors))
    passive, basis = _rank(state.closure[:, free], frame.expected_passive_rank,
                           model.options, nullspace=True)
    task, _ = _rank(state.task[:, free] @ basis, frame.expected_task_rank, model.options)
    reports = {"closure": full, "passive": passive, "task": task}
    monitors = []
    for monitor in model.monitors:
        pose = state.poses[monitor.point.body]
        rows = []
        if monitor.type != "orientation":
            _, linear = pose.point(monitor.point.offset)
            rows.append(linear / model.options.length_scale_m)
        if monitor.type != "position":
            rows.append(pose.angular)
        jacobian = (np.vstack(rows) * scales) @ mobility
        entry, _ = _rank(jacobian, monitor.expected_rank, model.options)
        monitors.append({"id": monitor.id, "body": monitor.point.body,
                         "type": monitor.type, **entry})
    diagnostics = []
    for name, report in [*reports.items(), *(("monitor", m) for m in monitors)]:
        if report["rank"] != report["expected_rank"]:
            diagnostics.append(name + "_rank")
        elif report["margin"] is not None and report["margin"] < model.options.singular_margin:
            diagnostics.append(name + "_near_singular")
    return reports, monitors, list(dict.fromkeys(diagnostics))


def _step(jacobian, errors, values, lower, upper, rotary):
    """Resolve again when clipping at a stop would lose a descent direction."""
    active = np.ones(len(values), dtype=bool)
    delta = np.zeros(len(values))
    while np.any(active):
        u, s, vt = np.linalg.svd(jacobian[:, active], full_matrices=False)
        damping = 1e-11 * max(1.0, float(s[0]))
        weights = s / (s * s + damping**2)
        delta[active] = -vt.T @ (weights * (u.T @ errors))
        blocked = ((values <= lower) & (delta < 0)) | ((values >= upper) & (delta > 0))
        if not np.any(blocked):
            break
        active[blocked] = False
        delta[blocked] = 0.0
    if np.any(rotary):
        delta /= max(1.0, float(np.max(np.abs(delta[rotary]))) / (pi / 2))
    return delta


def _directions(state):
    yield state.errors
    # Near a half turn, a hard stop may block the shortest arc. Try the
    # equivalent opposite turn if no step along the principal arc descends.
    index = state.closure.shape[0]
    for row in state.residuals:
        if row["source"] != "target":
            continue
        if "error_m" in row:
            index += 3
        if "error_rad" in row:
            if row["error_rad"] > pi / 2:
                other = state.errors.copy()
                other[index:index + 3] *= 1 - 2 * pi / row["error_rad"]
                yield other
            index += 3


def iterate(model: Model, frame: Frame, start: np.ndarray, scales: np.ndarray, free: np.ndarray):
    q = start.copy()
    state = evaluate(model, frame, q, scales)
    if not np.any(free) or not len(state.errors):
        return q, state, 0, "evaluated"
    joints = [j for f, j in zip(free, model.moving.values()) if f]
    lo, hi = np.array([j.limits for j in joints]).T
    rotary = np.array([j.type == "R" for j in joints])
    options = model.options
    for i in range(options.max_iterations + 1):
        # Refine beyond the acceptance tolerance so a singular root is not
        # mistaken for a nearby regular point just inside the residual band.
        if (state.max_error_m <= min(options.tolerance_m, 1e-14 * options.length_scale_m)
                and state.max_error_rad <= min(options.tolerance_rad, 1e-14)):
            return q, state, i, "converged"
        if i == options.max_iterations:
            return q, state, i, "iteration_limit"
        cost = np.linalg.norm(state.errors)
        for errors in _directions(state):
            delta = _step(state.jacobian[:, free], errors, q[free], lo, hi, rotary) * scales[free]
            trial = q.copy()
            for _ in range(16):
                trial[free] = np.clip(q[free] + delta, lo, hi)
                if np.array_equal(q, trial):
                    break
                candidate = evaluate(model, frame, trial, scales)
                if np.linalg.norm(candidate.errors) < cost:
                    q, state = trial, candidate
                    break
                delta *= 0.5
            if np.linalg.norm(state.errors) < cost:
                break
        else:
            return q, state, i, "stalled"
