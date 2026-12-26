"""Four-node solid tetrahedra. Lengths in mm, forces in N, stresses in MPa."""

from math import isfinite


def array(value, name, kind="fiu"):
    """Reject mixed Boolean/numeric lists before NumPy promotes their entries."""
    import numpy as np

    if not isinstance(value, np.ndarray) and kind != "b":
        entries = np.asarray(value, dtype=object)
        if any(isinstance(v, (bool, np.bool_)) for v in entries.flat):
            raise ValueError(f"invalid Boolean in {name}")
    a = np.asarray(value)
    if a.dtype.kind not in kind or not np.isfinite(a).all():
        raise ValueError(f"invalid type or nonfinite {name}")
    if "f" in kind:
        a = a.astype(float, copy=False)
        if (np.abs(a) > 1e15).any():
            raise ValueError(f"excessive {name}")
    return a


def scalar(value, name):
    import numpy as np

    if (isinstance(value, (bool, np.bool_))
            or not isinstance(value, (float, int, np.floating, np.integer))
            or not isfinite(value) or abs(float(value)) > 1e15):
        raise ValueError(f"invalid {name}")
    return float(value)


def _elasticity(material):
    import numpy as np

    if not isinstance(material, dict):
        raise ValueError("expected one isotropic material")
    e, nu, rho = [scalar(material.get(key), key)
                  for key in ("E_MPa", "nu", "density_kg_m3")]
    if not (1e-3 <= e <= 1e7 and -1 < nu < .4999 and .01 <= rho <= 1e6):
        raise ValueError("material outside supported elastic range")
    mu = e/(2*(1 + nu))
    d = np.diag([2*mu]*3 + [mu]*3)
    d[:3, :3] += 2*mu*nu/(1 - 2*nu)
    return d, rho


def _faces(tets):
    """A shared face of positively oriented tets must have opposite windings."""
    import numpy as np

    f = tets[:, [[1, 2, 3], [0, 3, 2], [0, 1, 3], [0, 2, 1]]].reshape(-1, 3)
    parity = (f[:, 0] < f[:, 1]) ^ (f[:, 0] < f[:, 2]) ^ (f[:, 1] < f[:, 2])
    _, ix, ids, counts = np.unique(np.sort(f, axis=1), axis=0, return_index=True,
                                   return_inverse=True, return_counts=True)
    if counts.max() > 2 or np.abs(np.bincount(ids.ravel(), weights=2*parity - 1)).max() > 1:
        raise ValueError("nonmanifold, duplicate or folded tetrahedra")
    return f[ix[counts == 1]]


def _geometry(x, tets):
    import numpy as np

    if (x.ndim != 2 or x.shape[1] != 3 or not 4 <= len(x) <= 12000 or
            tets.ndim != 2 or tets.shape[1] != 4 or not 1 <= len(tets) <= 60000 or
            tets.min() < 0 or tets.max() >= len(x) or len(np.unique(tets)) != len(x)):
        raise ValueError("invalid TET4 mesh, node indices or unused nodes")
    corners = x[tets]
    j = corners[:, 1:] - corners[:, :1]
    det = np.linalg.det(j)
    if not (np.isfinite(det) & (det > 1e-24)).all():
        raise ValueError("inverted or degenerate TET4")
    # Mean ratio 12 (3 V)^(2/3) / sum(edge^2), unity for a regular tet.
    edges = corners[:, [1, 2, 3, 2, 3, 3]] - corners[:, [0, 0, 0, 1, 1, 2]]
    quality = 12*(det/2)**(2/3)/np.sum(edges**2, axis=(1, 2))
    if not (quality >= .001).all():
        raise ValueError("poor TET4 mean ratio below 0.001")
    _faces(tets)
    # The columns of J^-1 are the physical gradients of N1, N2, N3.
    g = np.linalg.inv(j).transpose(0, 2, 1)
    g = np.concatenate((-g.sum(axis=1, keepdims=True), g), axis=1)
    return det/6, quality, g


def _strain_matrix(g):
    """Engineering strains xx, yy, zz, gamma_xy, gamma_yz, gamma_zx."""
    import numpy as np

    b = np.zeros((len(g), 6, 12))
    for i in range(3):
        j = (i+1) % 3
        b[:, i, i::3] = g[:, :, i]
        b[:, i+3, i::3] = g[:, :, j]
        b[:, i+3, j::3] = g[:, :, i]
    return b


def _assemble(indices, values, size):
    import numpy as np
    from scipy.sparse import coo_matrix

    row = np.broadcast_to(indices[:, :, None], values.shape)
    col = np.broadcast_to(indices[:, None, :], values.shape)
    a = coo_matrix((values.ravel(), (row.ravel(), col.ravel())), shape=(size, size)).tocsr()
    a.eliminate_zeros()
    return a


class Tet4:
    """Uniform isotropic material with one constant stress tensor per element."""

    def __init__(self, nodes_mm, tets, material):
        import numpy as np
        from scipy.sparse import kron

        self.x = array(nodes_mm, "nodes_mm")
        self.t = array(tets, "tets", "iu")
        self.volume, self.quality, self.g = _geometry(self.x, self.t)
        self.t = self.t.astype(np.int32, copy=False)
        self.d, rho = _elasticity(material)
        self.b = _strain_matrix(self.g)
        dof = (3*self.t[:, :, None] + np.arange(3, dtype=np.int32)).reshape(-1, 12)
        ke = (self.b.transpose(0, 2, 1) @ self.d @ self.b)*self.volume[:, None, None]
        k = _assemble(dof, ke, self.x.size)
        self.k = (k + k.T)*.5
        # Consistent mass. One kg corresponds to 0.001 N s^2/mm.
        kg = self.volume*rho*1e-9
        self.mass_kg = float(kg.sum())
        me = kg[:, None, None]*(np.eye(4) + 1)/20000
        self.m = kron(_assemble(self.t, me, len(self.x)), np.eye(3), format="csr")

    def recover(self, u):
        import numpy as np

        nodal = u.reshape(-1, 3)[self.t]
        strain = np.einsum("eij,ej->ei", self.b, nodal.reshape(-1, 12))
        stress = strain @ self.d.T
        normal = stress[:, :3]
        vm = np.sqrt(.5*((normal - np.roll(normal, 1, axis=1))**2).sum(axis=1)
                     + 3*(stress[:, 3:]**2).sum(axis=1))
        energy = float(.5*np.dot(self.volume, (strain*stress).sum(axis=1)))
        gradient = nodal.transpose(0, 2, 1) @ self.g
        max_grad = float(np.linalg.norm(gradient, axis=(1, 2)).max())
        return stress, vm, energy, max_grad
