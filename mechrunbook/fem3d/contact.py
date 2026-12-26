"""Axial springs and frictionless unilateral normal springs at fixed directions."""

from .elements import array, scalar


class Factor:
    """Symmetric permutation, unit diagonal scaling and no numerical pivoting."""

    def __init__(self, k):
        import numpy as np
        from scipy.sparse import diags
        from scipy.sparse.linalg import splu

        message = "underconstrained or ill-conditioned stiffness"
        if not (k.diagonal() > 0).all():
            raise ValueError(message)
        self.scale = 1/np.sqrt(k.diagonal())
        d = diags(self.scale)
        a = d @ k @ d
        try:
            self.lu = splu(((a + a.T)*.5).tocsc(), diag_pivot_thresh=0.,
                           permc_spec="MMD_AT_PLUS_A",
                           options={"SymmetricMode": True, "Equil": False})
        except RuntimeError as exc:
            raise ValueError(message) from exc
        # Under a symmetric permutation these are LDL^T pivots. Test even for
        # zero load. A small residual alone cannot expose an unloaded mechanism.
        self.min_pivot = float(self.lu.U.diagonal().min())
        if (not np.array_equal(self.lu.perm_r, self.lu.perm_c)
                or not self.min_pivot > 1e-12):
            raise ValueError(message)

    def solve(self, rhs):
        w = self.scale if rhs.ndim == 1 else self.scale[:, None]
        return w*self.lu.solve(w*rhs)


def _connectors(x, links):
    import numpy as np
    from scipy.sparse import csr_matrix

    def node(i):
        if (isinstance(i, (bool, np.bool_)) or not isinstance(i, (int, np.integer))
                or not 0 <= i < len(x)):
            raise ValueError("invalid link node")
        return int(i)

    if not isinstance(links, list):
        raise ValueError("expected list of links")
    row, col, data = [], [], []
    directions = np.empty((len(links), 3))
    k, gap = np.zeros((2, len(links)))
    ground, unilateral = np.zeros((2, len(links)), dtype=bool)
    for r, item in enumerate(links):
        keys = {"node", "other", "direction", "k_N_mm", "gap_mm"}
        if not isinstance(item, dict) or set(item) != keys:
            raise ValueError("invalid link fields")
        d = array(item["direction"], "link direction")
        if d.shape != (3,) or abs(np.linalg.norm(d)-1) > 1e-8:
            raise ValueError("link direction must be a unit vector")
        d = directions[r] = d/np.linalg.norm(d)
        k[r] = scalar(item["k_N_mm"], "k_N_mm")
        unilateral[r] = item["gap_mm"] is not None
        if unilateral[r]:
            gap[r] = scalar(item["gap_mm"], "gap_mm")
        if k[r] < 1e-12 or gap[r] < 0:
            raise ValueError("link requires positive stiffness and nonnegative gap")
        i = node(item["node"])
        ground[r] = item["other"] is None
        ends = [(i, d)]
        if not ground[r]:
            j = node(item["other"])
            axis = x[j] - x[i]
            if i == j or np.linalg.norm(np.cross(d, axis)) > 1e-8*np.linalg.norm(axis):
                raise ValueError("node pair requires distinct nodes and an axial link")
            ends.append((j, -d))
        for n, coeff in ends:
            row.extend([r]*3)
            col.extend([3*n, 3*n+1, 3*n+2])
            data.extend(coeff)
    p = csr_matrix((data, (row, col)), shape=(len(links), x.size))
    return p, directions, k, gap, ground, unilateral


def _tangent(p, k):
    return p.T @ p.multiply(k[:, None])


class System:
    """Zero Dirichlet data. The separated structure must be stable on its own."""

    def __init__(self, solid, fixed, links):
        import numpy as np

        mask = array(fixed, "fixed", "b")
        if mask.shape != solid.x.shape or mask.all():
            raise ValueError("expected one support mask per node and at least one free DOF")
        self.free = np.flatnonzero(~mask.ravel())
        self.solid = solid
        (self.p, self.direction, self.k, self.gap,
         self.ground, self.unilateral) = _connectors(solid.x, links)
        linear = ~self.unilateral
        k = solid.k + _tangent(self.p[linear], self.k[linear])
        self.open_k = k[self.free][:, self.free].tocsr()
        self.open_factor = Factor(self.open_k)
        self.normal = self.p[self.unilateral][:, self.free]

    def _equilibrium(self, rhs):
        """Newton iterations on a convex, piecewise-quadratic potential."""
        import numpy as np
        from scipy.optimize import brentq

        p = self.normal
        k, gap = self.k[self.unilateral], self.gap[self.unilateral]
        u = self.open_factor.solve(rhs)
        history = []
        scale = np.linalg.norm(rhs)
        if rhs.any() and scale < np.sqrt(np.finfo(float).tiny):
            raise ValueError("free load norm underflow")
        for iteration in range(51):
            trial = p @ u - gap
            pressure = k*np.maximum(trial, 0.)
            active = trial > 0
            residual = self.open_k @ u + p.T @ pressure - rhs
            error = np.linalg.norm(residual)
            ratio = float(error/scale if scale else error)
            history.append(dict(active=int(active.sum()), free_residual=ratio))
            if ratio <= 1e-8:
                return u, history
            if iteration == 50 or not np.isfinite(ratio):
                raise ValueError(f"contact or static equilibrium did not converge, residual {ratio}")
            factor = self.open_factor
            if active.any():
                factor = Factor(self.open_k + _tangent(p[active], k[active]))
            step = factor.solve(-residual)
            slope = float(step @ residual)
            if not slope < 0:
                raise ValueError("no descent direction for contact equilibrium")
            curvature = step @ (self.open_k @ step)
            approach = p @ step

            def derivative(alpha):
                delta = k*np.maximum(trial + alpha*approach, 0.) - pressure
                return slope + alpha*curvature + approach @ delta

            # Shorten an overshoot exactly along the Newton direction. Simply
            # toggling all contacts can otherwise cycle on coupled constraints.
            alpha = (brentq(derivative, 0., 1., xtol=1e-32, rtol=1e-13, maxiter=128)
                     if derivative(1.) > 0 else 1.)
            history[-1]["step_fraction"] = float(alpha)
            u += alpha*step

    def solve(self, force):
        import numpy as np

        u = np.zeros_like(force)
        u[self.free], history = self._equilibrium(force[self.free])
        travel = self.p @ u
        deformation = np.where(self.unilateral, np.maximum(travel - self.gap, 0.), travel)
        axial = self.k*deformation
        internal = self.solid.k @ u + self.p.T @ axial
        constraint = internal - force
        constraint[self.free] = 0.
        grounded = -(self.p.T @ (self.ground*axial))
        records = []
        for i, f in enumerate(axial):
            records.append(dict(active=bool(not self.unilateral[i] or deformation[i] > 0),
                                approach_mm=float(travel[i]),
                                deflection_mm=float(deformation[i]),
                                force_on_node_N=(-f*self.direction[i]).tolist(),
                                axial_N=float(f)))
        return u, constraint, grounded, dict(
            links=records, iterations=history,
            link_energy_N_mm=float(.5*(axial @ deformation)),
            gap_work_N_mm=float(axial @ self.gap),
            free_residual=history[-1]["free_residual"])
