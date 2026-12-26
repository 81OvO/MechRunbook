"""Fully integrated isoparametric HEX8 solids and coincident-node joints."""

from ..fem3d.elements import _assemble, _elasticity
from ..structural.numerics import require


CORNERS = ((-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
           (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1))


def _shape(point):
    import numpy as np

    signs = np.array(CORNERS)
    f = 1+signs*point
    d = signs*np.roll(f, 1, axis=1)*np.roll(f, -1, axis=1)/8
    return f.prod(axis=1)/8, d


def _quality(xyz):
    """Extruded Q4s have affine sectional determinants, bounded by corner values."""
    import numpy as np

    worst = 1.
    for corner in CORNERS[:4]:
        _, d = _shape(corner)
        j = xyz.transpose(0, 2, 1) @ d
        require(np.all(np.linalg.det(j) > 0.), "folded or degenerate HEX8")
        norm = lambda a: np.linalg.norm(a, axis=(1, 2))
        worst = min(worst, float((3./(norm(j)*norm(np.linalg.inv(j)))).min()))
    require(worst >= .05, "poor HEX8 quality, scaled inverse condition below 0.05")
    return worst


def _integration(xyz):
    """Return gradients, differential volumes and engineering strain operators."""
    import numpy as np

    for point in np.array(CORNERS)/np.sqrt(3.):
        n, d = _shape(point)
        j = xyz.transpose(0, 2, 1) @ d
        dv = np.linalg.det(j)
        require(np.all(dv > 0.), "inverted HEX8 integration point")
        g = d @ np.linalg.inv(j)
        b = np.zeros((len(xyz), 6, 24))
        for i in range(3):
            h = (i+1) % 3
            b[:, i, i::3] = g[:, :, i]
            b[:, i+3, i::3] = g[:, :, h]
            b[:, i+3, h::3] = g[:, :, i]
        yield n, b, g, dv


class Assembly:
    """Body order is plate, negative-X support and positive-X support."""

    def __init__(self, model, materials, joint):
        import numpy as np
        from scipy.sparse import kron

        self.x, self.cells = model["nodes"], model["elements"]
        self.xyz = self.x[self.cells]
        self.quality = _quality(self.xyz)
        args = [_elasticity(materials[key]) for key in ("plate", "support", "support")]
        self.d = np.repeat([a[0] for a in args], model["sizes"], axis=0)
        density = np.repeat([a[1] for a in args], model["sizes"])
        count = len(self.cells)
        ke, me = np.zeros((count, 24, 24)), np.zeros((count, 8, 8))
        self.volumes = np.zeros(count)
        for n, b, _, dv in _integration(self.xyz):
            self.volumes += dv
            ke += (b.transpose(0, 2, 1) @ self.d @ b)*dv[:, None, None]
            me += np.outer(n, n)*(dv*density*1e-12)[:, None, None]
        dofs = (self.cells[:, :, None]*3+np.arange(3, dtype=np.int32)).reshape(-1, 24)
        k = _assemble(dofs, ke, self.x.size)
        self.m = kron(_assemble(self.cells, me, len(self.x)), np.eye(3), format="csr")
        self.mass_kg = density*self.volumes*1e-9
        self.springs = []
        if joint["kind"] == "elastic":
            # Lump the bilateral layer over the tributary areas of the matching
            # nodes. Both endpoints occupy the same point in the reference pose.
            kt = joint["shear_N_mm3"]
            per_area = np.array([kt, kt, joint["normal_N_mm3"]])
            block = np.array([[1., -1.], [-1., 1.]])
            for pair in model["interfaces"]:
                coeff = pair["area"][:, None]*per_area
                ends = np.column_stack((pair["plate"], pair["support"]))
                require(np.array_equal(self.x[ends[:, 0]], self.x[ends[:, 1]]), "offset joint")
                ids = (ends[:, None, :]*3+np.arange(3)[None, :, None]).reshape(-1, 2)
                k += _assemble(ids, coeff.reshape(-1, 1, 1)*block, self.x.size)
                self.springs.append((ends, coeff))
        self.k = (k+k.T)*.5

    def recover(self, u):
        """Direct stress integration also supplies each body's internal nodal forces."""
        import numpy as np

        vals = u[self.cells]
        local = vals.reshape(-1, 24, 1)
        internal = np.zeros_like(local)
        stresses, weights = [], []
        energy, gradient = np.zeros(len(local)), 0.
        for _, b, g, dv in _integration(self.xyz):
            strain = b @ local
            stress = self.d @ strain
            stresses.append(stress[:, :, 0])
            weights.append(dv)
            energy += .5*dv*(stress*strain).sum(axis=(1, 2))
            internal += (b.transpose(0, 2, 1) @ stress)*dv[:, None, None]
            grad = vals.transpose(0, 2, 1) @ g
            gradient = max(gradient, float(np.linalg.norm(grad, axis=(1, 2)).max()))
        sigma = np.stack(stresses, axis=1)
        normal = sigma[:, :, :3]
        vm = np.sqrt(.5*((normal-np.roll(normal, 1, axis=2))**2).sum(axis=2)
                     + 3*(sigma[:, :, 3:]**2).sum(axis=2))
        return dict(sigma=sigma, vm=vm, weights=np.stack(weights, axis=1), energy=energy,
                    max_gradient=gradient, internal=internal.reshape(-1, 8, 3))
