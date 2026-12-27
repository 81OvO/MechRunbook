"""Local least-squares solve. Rank loss, residuals and infeasibility are separate findings."""
from heapq import heappop, heappush
from itertools import combinations
from math import dist, sqrt

from .constraints import Equations, MIN_LENGTH


TOL = 1e-8
RELATIVE_RANK_TOL = 1e-7
MIN_RANK_RATIO = 1e-5
MAX_STEPS = 80


def _iterate(eq, initial):
    """Minimum-norm Newton steps and backtracking, with a damped fallback."""
    np = eq.np
    point = np.array(initial, dtype=float)
    factors = eq.weights
    for iteration in range(MAX_STEPS + 1):
        residual, jac, _ = eq(point)
        r, j = factors * residual, factors[:, None] * jac
        # Near tangency, an O(epsilon) residual can coexist with an
        # O(sqrt(epsilon)) coordinate error. Refine until progress stops.
        if iteration == MAX_STEPS or np.max(abs(r), initial=0.) <= 1e-16:
            break
        score = r @ r
        for damping in (0., 1e-5, 1e-2):
            if damping:
                matrix = np.vstack([j, damping * eq.eye])
                rhs = np.concatenate([-r, np.zeros(len(point))])
            else:
                matrix, rhs = j, -r
            step = np.linalg.lstsq(matrix, rhs, rcond=1e-12)[0]
            for backtrack in range(18):
                candidate = point + step * (.5 ** backtrack)
                if np.max(abs(candidate)) > 1e7:
                    continue
                trial = factors * eq(candidate)[0]
                if trial @ trial < score * (1 - 1e-13):
                    point = candidate
                    break
            else:
                continue
            break
        else:
            break
    return point, iteration


def _probe(np, point, k):
    # Probe independent coordinates, never dimensions. This estimates attainable
    # Jacobian rank, not the number of global solutions.
    offsets = np.sin((np.arange(len(point)) + 1) * k)
    return point + offsets * .11 * max(1., float(np.ptp(point)))


def _rank(np, jac):
    norms = np.linalg.norm(jac, axis=1)
    normalized = jac / np.where(norms > 1e-14, norms, 1.)[:, None]
    u, s, vt = np.linalg.svd(normalized, full_matrices=False)
    rank = int((s > max(1., s.max(initial=0.)) * RELATIVE_RANK_TOL).sum())
    return rank, u[:, :rank], s, vt[:rank]


def _basis_rows(np, u):
    """Choose one independent row set in the retained singular subspace."""
    basis, indices = [], []
    for i, row in enumerate(u):
        direction = row.copy()
        for _ in range(2):
            for unit in basis:
                direction -= (direction @ unit) * unit
        norm = np.linalg.norm(direction)
        if norm > 1e-9:
            indices.append(i)
            basis.append(direction/norm)
            if len(indices) == u.shape[1]:
                break
    return indices


def _fixed_distance_conflict(eq, matrix, target, rows):
    """Check lengths forced by affine constraints, including a fixed circle radius."""
    np = eq.np
    inverse = np.linalg.pinv(matrix, rcond=1e-12)

    def difference(a, b):
        ia, ib = [eq.index["x_" + eq.centers.get(name, name)] for name in (a, b)]
        return eq.eye[ib:ib+2] - eq.eye[ia:ia+2]

    for label, kind, refs, value in eq.constraints:
        if kind not in ("distance", "on_circle", "external_tangent", "equal_length"):
            continue
        vectors = difference(*refs[:2])
        if kind == "equal_length":
            vectors = np.vstack([vectors, difference(*refs[2:])])
        elif kind != "distance":
            radii = refs[1:] if kind == "on_circle" else refs
            vectors = np.vstack([vectors, sum(eq.eye[eq.index["r_" + c]] for c in radii)])
        weights = vectors @ inverse
        leakage = np.abs(vectors - weights @ matrix).sum(axis=1)
        if max(leakage) > 1e-10:
            continue
        # ||v|| is 1-Lipschitz. Bound every component first, including the
        # leakage of the recovered rows outside the affine span.
        bounds = leakage * 1e7 + np.abs(weights).sum(axis=1) * TOL
        forced = weights @ target
        length = float(np.linalg.norm(forced[:2]))
        required = value if kind == "distance" else (
            float(np.linalg.norm(forced[2:])) if kind == "equal_length" else float(forced[2]))
        allowance = TOL + float(bounds.sum())
        if abs(length-required) > allowance:
            witness = np.flatnonzero(np.max(abs(weights), axis=0) > 1e-12)
            return dict(reason="AFFINE_FIXED_DISTANCE", id=label, length_mm=length,
                        required_mm=required, bound_mm=allowance,
                        affine_rows=[int(rows[i]) for i in witness],
                        constraints=sorted({eq.ids[rows[i]] for i in witness}))


def _affine_conflict(eq):
    """Exhibit a left-null combination with offset larger than all allowable errors."""
    np = eq.np
    rows = np.flatnonzero(eq.linear)
    if not len(rows):
        return
    residual, jac, _ = eq(np.zeros(len(eq.names)))
    matrix = jac[rows]
    target = -residual[rows]
    u, spectrum, _ = np.linalg.svd(matrix, full_matrices=True)
    null = u[:, int((spectrum > 1e-12).sum()):]
    projection = null @ (null.T @ target)
    norm = float(np.linalg.norm(projection))
    if norm <= sqrt(len(rows)) * TOL:
        return _fixed_distance_conflict(eq, matrix, target, rows)
    coeff = projection / norm
    offset = float(coeff @ target)
    # All admissible sketch coordinates are bounded by 1e7 mm. Include leakage
    # from the finite-precision left null vector in the contradiction bound.
    bound = float(np.abs(coeff).sum() * TOL + np.abs(coeff @ matrix).sum() * 1e7)
    if abs(offset) > bound:
        return dict(reason="AFFINE_INCONSISTENCY", offset_mm=offset, bound_mm=bound,
                    combination=[dict(row=int(i), id=eq.ids[i], factor=float(f))
                                 for i, f in zip(rows, coeff)])


def _distance_conflict(eq):
    """A dimension cannot be longer than a known path between its endpoints."""
    edges, fixed = [], {}
    for label, k, refs, value in eq.constraints:
        if k in ("distance", "coincident"):
            edges.append((label, *refs, value or 0., 2*TOL))
        if k in ("x", "y"):
            fixed.setdefault(refs[0], {})[k] = (value, label)
    # Two fixed centres also constrain the third side of a distance triangle.
    # Account for errors in both x and y dimensions at both endpoints.
    involved = {p for _, a, b, *_ in edges for p in (a, b)}
    anchors = {p: [fixed[p][axis][0] for axis in "xy"]
               for p in sorted(involved) if len(fixed.get(p, {})) == 2}
    for a, b in combinations(anchors, 2):
        edges.append((f"fixed({a},{b})", a, b, dist(anchors[a], anchors[b]), 4*TOL))
    # Keep an explicit witness. Only use a provably shorter path with a generous
    # allowance for scalar residuals at every intervening step.
    links = {}
    for label, a, b, length, allowance in sorted(edges, key=lambda item: item[3]):
        queue = [(0., a, [])]
        best = {a: 0.}
        while queue:
            total, node, path = heappop(queue)
            if total > best[node]:
                continue
            if node == b:
                return dict(reason="DISTANCE_INEQUALITY", id=label, distance_mm=length,
                            path=path, upper_bound_mm=total, allowance_mm=allowance,
                            fixed_centers_mm=anchors)
            for other, segment, name in links.get(node, []):
                new = total + segment
                if new < min(best.get(other, length), length - allowance):
                    best[other] = new
                    heappush(queue, (new, other, [*path, name]))
        links.setdefault(a, []).append((b, length+allowance, label))
        links.setdefault(b, []).append((a, length+allowance, label))


def _analyze(eq, vector, conflict, iterations):
    np = eq.np
    errors, jac, collapsed = eq(vector)
    rank, u, s, vt = _rank(np, jac)
    rank_ratio = float(s[rank-1]/s[0]) if rank else None
    ill_conditioned = rank_ratio is not None and rank_ratio <= MIN_RANK_RATIO
    probe_rank = max([rank] + [_rank(np, eq(_probe(np, vector, k))[1])[0] for k in (1.41, 2.71)])
    # The projectors are basis-independent, even with repeated singular values.
    dependent = np.flatnonzero(1. - np.sum(u*u, axis=1) > 1e-9)
    independent_rows = _basis_rows(np, u)
    free = np.flatnonzero(1. - np.sum(vt*vt, axis=0) > 1e-9)
    excessive = np.flatnonzero(abs(eq.weights * errors) > TOL)
    invalid_radii = [name[2:] for name, r in zip(eq.names, vector)
                     if name.startswith("r_") and r < MIN_LENGTH]
    if conflict:
        issues, status = ["CONFLICT"], "FAIL"
    elif len(excessive):
        issues, status = ["NO_CONVERGENCE"], "UNVERIFIED"
    else:
        issues = []
        # Rank loss only at the solution may indicate an isolated tangent point
        # even when the first-order null space is nonempty.
        if rank < probe_rank or ill_conditioned or collapsed or invalid_radii:
            issues.append("SINGULAR")
        if len(errors) > probe_rank:
            issues.append("REDUNDANT")
        if probe_rank < len(vector):
            issues.append("UNDERCONSTRAINED")
        status = "UNVERIFIED" if "SINGULAR" in issues else "FAIL" if issues else "SOLVED"
    return dict(
        status=status, diagnosis=issues[0] if issues else "FULLY_CONSTRAINED", issues=issues,
        coordinates_mm={name: float(value) for name, value in zip(eq.names, vector)},
        unknowns=len(vector), equations=len(errors), rank=rank, dof=len(vector)-rank,
        linear_dependencies=len(errors)-rank, probe_rank=probe_rank,
        singular_values=s.tolist(), relative_rank_tolerance=RELATIVE_RANK_TOL,
        rank_ratio=rank_ratio, minimum_rank_ratio=MIN_RANK_RATIO, ill_conditioned=ill_conditioned,
        dependent_constraints=sorted({eq.ids[i] for i in dependent}),
        independent_rows=independent_rows,
        dependent_rows=sorted(set(range(len(errors))).difference(independent_rows)),
        mobile_coordinates=[eq.names[i] for i in free], invalid_radii=invalid_radii,
        collapsed_segments=collapsed, conflict=conflict, accepted_iterations=iterations,
        max_scaled_residual_mm=float(np.max(abs(eq.weights * errors), initial=0.)),
        residual_tolerance_mm=TOL, violated_constraints=sorted({eq.ids[i] for i in excessive}),
        residuals=[dict(row=i, id=eq.ids[i], error=float(value), unit=eq.units[i])
                   for i, value in enumerate(errors)])


def compute(start, circles, rows):
    try:
        import numpy as np
    except ImportError as error:
        raise ValueError("sketchsolve requires NumPy") from error
    eq = Equations(np, start, circles, rows)
    initial = np.asarray(list(start.values()))
    try:
        conflict = _affine_conflict(eq) or _distance_conflict(eq)
        vector, steps = _iterate(eq, initial)
        # A symmetric seed can be stationary with nonzero residual. Only perturb
        # a failed solve, and never replace an already converged branch.
        score = np.linalg.norm(eq.weights * eq(vector)[0])
        if score > TOL and not conflict:
            for k in (1.41, 2.71):
                trial, taken = _iterate(eq, np.clip(_probe(np, initial, k), -1e7, 1e7))
                trial_score = np.linalg.norm(eq.weights * eq(trial)[0])
                if trial_score < score:
                    vector, steps, score = trial, taken, trial_score
                if score <= TOL:
                    break
        # Remove sub-picometre roundoff on nominally aligned edges. Recheck all
        # equations before using the rounded coordinates in the feature tree.
        snapped = np.array([round(float(v), 11) for v in vector])
        snapped[snapped == 0.] = 0.
        if np.max(abs(eq.weights * eq(snapped)[0]), initial=0.) <= TOL * .01:
            vector = snapped
        return _analyze(eq, vector, conflict, steps)
    except np.linalg.LinAlgError as error:
        raise ValueError("numerical decomposition failed") from error
