"""Penalty contact with a Coulomb return map and tension-only locked bolts."""

from ..fem3d.contact import Factor
from ..structural.numerics import require


def patch_weights(nodes, center, width):
    """Exact average of the Q4 shape functions over an aligned square pad."""
    import numpy as np

    weights = np.ones(len(nodes))
    for axis, c in enumerate(center):
        x = nodes[:, axis]
        grid = np.unique(x)
        a, b = grid[:-1], grid[1:]
        lo, hi = np.maximum(a, c-width/2), np.minimum(b, c+width/2)
        length = np.maximum(0., hi-lo)/width
        right = length*((hi+lo)/2-a)/(b-a)
        w = np.zeros(len(grid))
        w[1:] += right
        w[:-1] += length-right
        weights *= w[np.searchsorted(grid, x)]
    require(abs(weights.sum()-1) < 1e-10 and
            np.max(np.abs(weights @ nodes[:, :2]-center)) < 1e-8,
            "bolt pad must lie inside its support")
    return weights


def _bolts(model, request, n):
    """Average Q4 pads on two planes, interpolating between adjacent Z layers."""
    import numpy as np
    from scipy.sparse import csr_matrix

    g, b, bolts = request["geometry"], request["bolt"], request["bolts"]
    depth = b["anchor_depth_mm"]
    recess = b.get("head_depth_mm", 0.)
    grip = g["thickness_mm"]-recess+depth
    k = b["E_MPa"]*b["area_mm2"]/grip
    head_layer = n*recess/g["thickness_mm"]
    level, portion = int(head_layer), head_layer-int(head_layer)
    z = depth/g["support_height_mm"]*2*n
    below, fraction = int(z), z-int(z)
    x = model["nodes"]
    rows, cols, vals, descriptions = [], [], [], []
    for j, bolt in enumerate(bolts):
        xy = bolt["xy_mm"]
        pair = model["interfaces"][int(xy[0] > 0)]
        p = pair["plate"]
        w = patch_weights(x[p], xy, b["pad_mm"])
        top = np.flatnonzero(x[:, 2] == x[:, 2].max())
        head = top[p]-level*len(top)
        anchor = pair["support"] - below*len(p)
        ids = np.concatenate((head, head-len(top), anchor, anchor-len(p)))
        coeff = np.concatenate(((1-portion)*w, portion*w, -(1-fraction)*w, -fraction*w))
        ids, coeff = ids[coeff != 0], coeff[coeff != 0]
        require(np.max(abs(coeff @ x[ids]-[0., 0., grip])) < 1e-8,
                "invalid bolt interpolation")
        rows.extend([j]*len(ids))
        cols.extend((3*ids+2).tolist())
        vals.extend(coeff.tolist())
        descriptions.append(dict(nodes=ids.tolist(), z_weights=coeff.tolist(),
                                 k_N_mm=k, grip_mm=grip, xy_mm=list(xy), preload_N=bolt["preload_N"]))
    return csr_matrix((vals, (rows, cols)), (len(bolts), x.size)), k, descriptions


def contact(gap, memory, kn, kt, mu, tangent=False):
    """Positive Z is separation. Returned forces act on the support."""
    import numpy as np

    pressure = np.maximum(-kn*gap[:, 2], 0.)
    cap = mu*pressure
    trial = kt[:, None]*(gap[:, :2]-memory)
    norm = np.linalg.norm(trial, axis=1)
    slide = norm > cap
    unit = trial[slide]/norm[slide, None]
    force = np.column_stack((trial, -pressure))
    force[slide, :2] = cap[slide, None]*unit
    if not tangent:
        return force
    # At first touch the generalized tangent is the closed branch.
    derivative = np.zeros((len(gap), 3, 3))
    derivative[:, 0, 0] = derivative[:, 1, 1] = kt
    derivative[:, 2, 2] = kn
    derivative[slide, :2, :2] = ((kt[slide]*cap[slide]/norm[slide])[:, None, None] *
                                  (np.eye(2)-unit[:, :, None]*unit[:, None, :]))
    derivative[slide, :2, 2] = -(mu*kn[slide, None])*unit
    derivative[gap[:, 2] > 0.] = 0.
    if mu == 0:
        derivative[:, :2] = 0.
    active = pressure > 0.
    return force, derivative, active, slide & active


class Condensed:
    """B u = g. Factor K0 = K + B' D B once, with positive reference D.

    All changes of contact state are solved on the interface via
    g = B K0^-1 f + (B K0^-1 B') (D g - r(g)).
    No reference stiffness is retained in the physical residual.
    """

    def __init__(self, model, solid, request, n, external):
        import numpy as np
        from scipy.sparse import csr_matrix, eye, kron, vstack

        props = request["joint"]
        plates, supports, areas, bases = (np.concatenate([p[key] for p in model["interfaces"]])
                                          for key in ("plate", "support", "area", "base"))
        self.base = bases
        self.free = np.flatnonzero(np.repeat(~np.isin(np.arange(len(solid.x)), bases), 3))
        self.count = len(areas)
        self.areas = areas
        self.kt = areas*props["shear_N_mm3"]
        self.kn = areas*props["normal_N_mm3"]
        self.mu = props["friction"]
        self.target = np.array([b["preload_N"] for b in request["bolts"]], dtype=float)
        self.lock = None
        mask = np.arange(self.count)
        p = csr_matrix((np.repeat([1., -1.], self.count), (np.tile(mask, 2), np.r_[plates, supports])),
                       shape=(self.count, len(solid.x)))
        bolts, self.kb, self.bolt_info = _bolts(model, request, n)
        self.b = vstack((kron(p, eye(3)), bolts), format="csr")
        self.bf = self.b[:, self.free]
        self.k = np.r_[np.column_stack((self.kt, self.kt, self.kn)).ravel(),
                       np.full(len(self.target), self.kb)]
        k0 = solid.k[self.free][:, self.free] + self.bf.T @ self.bf.multiply(self.k[:, None])
        self.factor = Factor(k0)
        self.f = external.ravel()[self.free]
        self.g_external = self.bf @ self.factor.solve(self.f)
        self.h = np.empty((len(self.k), len(self.k)))
        # Bound peak working memory during the multiple-right-hand-side solve.
        for i in range(0, len(self.k), 48):
            batch = self.bf[i:i+48].T.toarray()
            self.h[:, i:i+48] = self.bf @ self.factor.solve(batch)
        require(np.max(abs(self.h-self.h.T)) < 1e-8*np.max(abs(self.h)),
                "interface compliance is not reciprocal")
        self.h = (self.h+self.h.T)*.5

    def law(self, g, memory, tangent=False):
        import numpy as np

        m = self.count*3
        tension = (self.target if self.lock is None else
                   np.maximum(0., self.target + self.kb*(g[m:]-self.lock)))
        result = contact(g[:m].reshape(-1, 3), memory, self.kn, self.kt, self.mu, tangent)
        if not tangent:
            return np.r_[result.ravel(), tension]
        traction, d, active, slide = result
        # Subtract the block-diagonal reference, then contract blocks directly.
        idx = np.arange(3)
        d[:, idx, idx] -= self.k[:m].reshape(-1, 3)
        jac = np.eye(len(g))
        jac[:, :m] += np.einsum("ijk,jkl->ijl", self.h[:, :m].reshape(len(g), -1, 3), d).reshape(len(g), m)
        jac[:, m:] -= self.h[:, m:] * (self.kb if self.lock is None else self.kb*(tension == 0))
        return np.r_[traction.ravel(), tension], jac, active, slide

    def solve(self, previous, memory, fraction, budget):
        """Semismooth Newton with residual backtracking. Commit history only on success."""
        import numpy as np
        from scipy.linalg.lapack import dgecon, dgetrf, dgetrs

        g = previous.copy()
        field = fraction*self.g_external
        history = []
        scale = max(1., np.linalg.norm(self.target), np.linalg.norm(self.f)*fraction)
        m = self.count*3
        for iteration in range(budget+1):
            force, jac, closed, sliding = self.law(g, memory, True)
            residual = g-field-self.h @ (self.k*g-force)
            error = float(np.linalg.norm(self.k*residual)/scale)
            trace = dict(iteration=iteration, relative_error=error, closed=int(closed.sum()),
                         sliding=int(sliding.sum()))
            history.append(trace)
            lu, pivot, info = dgetrf(jac)
            rcond = 0. if info else float(dgecon(lu, np.linalg.norm(jac, ord=1))[0])
            # LAPACK's condition estimate can change by a few ULPs with
            # alignment. Limit only its displayed precision. The singularity
            # decision, Newton solution and physical fields keep all digits.
            trace["reciprocal_condition"] = float(format(rcond, ".8g"))
            if rcond < 1e-12:
                return None, history, "singular_contact_tangent"
            if error < 1e-10:
                uf = self.factor.solve(fraction*self.f+self.bf.T @ (self.k*g-force))
                actual = self.bf @ uf
                actual_force = self.law(actual, memory)
                if np.linalg.norm(actual_force-force) > scale*1e-7:
                    return None, history, "reconstruction_residual"
                if self.lock is None:
                    self.lock = actual[m:].copy()
                return (uf, actual, actual_force), history, None
            if iteration == budget:
                break
            direction, info = dgetrs(lu, pivot, -residual)
            if info:
                return None, history, "failed_newton_solve"
            best = (float("inf"), None, None)
            for j in range(13):
                alpha = 2.**(-j)
                trial = g+alpha*direction
                diff = trial-field-self.h @ (self.k*trial-self.law(trial, memory))
                trial_error = np.linalg.norm(self.k*diff)/scale
                if trial_error < best[0]:
                    best = trial_error, trial, alpha
                if trial_error < (1.-alpha*.001)*error:
                    break
            if best[0] >= error:
                return None, history, "line_search_stalled"
            g, trace["step_fraction"] = best[1:]
        return None, history, "iteration_limit"

