"""Mapped annulus and conforming rectangular end strips, extruded in +Z."""

from math import pi

from ..structural.numerics import require


def _strip(grid):
    import numpy as np

    return np.stack((grid[:-1, :-1], grid[1:, :-1],
                     grid[1:, 1:], grid[:-1, 1:]), axis=-1).reshape(-1, 4)


def _extrude(layers, faces):
    import numpy as np

    return np.concatenate((layers[:-1, faces], layers[1:, faces]), axis=-1).reshape(-1, 8)


def mesh(request, n):
    """One index space for all bodies. Ties use identical indices at the joint."""
    import numpy as np

    g, load = request["geometry"], request["load"]
    h, t, w = g["support_height_mm"], g["thickness_mm"], g["support_length_mm"]
    a, b = g["length_mm"]/2-w, g["width_mm"]/2
    r0 = g["hole_diameter_mm"]/2
    r1, r2 = load["inner_diameter_mm"]/2, load["outer_diameter_mm"]/2
    side, rays = 4*n, 16*n
    # Start at (+a,-b), walk counterclockwise. The last ray wraps onto the first.
    s = np.linspace(-1., 1., side+1)[:-1]
    u = np.ones_like(s)
    rim = np.vstack([np.column_stack((x*a, y*b)) for x, y in
                     ((u, s), (-s, u), (-u, -s), (s, -u))])
    direction = rim/np.linalg.norm(rim, axis=1)[:, None]
    rings = [r0*direction, r1*direction, r2*direction, rim]
    xy = np.vstack([np.linspace(x, y, count, endpoint=False).reshape(-1, 2)
                    for x, y, count in zip(rings, rings[1:], (n, n, 2*n))] + [rim])
    ids = np.arange(len(xy), dtype=np.int32).reshape(-1, rays)
    faces = _strip(np.column_stack((ids, ids[:, 0])))
    patches = []
    for sign, start in ((-1, 2*side), (1, 0)):
        edge = ids[-1, start:start+side+1]
        grid = np.vstack((edge, np.arange(len(xy), len(xy)+n*(side+1),
                                          dtype=np.int32).reshape(n, -1)))
        extension = [xy[edge]+[sign*w*j/n, 0.] for j in range(1, n+1)]
        xy = np.vstack([xy, *extension])
        faces = np.vstack((faces, _strip(grid)))
        patches.append(grid.ravel())

    def layer(indices, z):
        return np.column_stack((xy[indices], np.full(len(xy[indices]), z)))

    nodes = np.vstack([layer(slice(None), z) for z in np.linspace(h, h+t, n+1)])
    layers = np.arange(len(nodes), dtype=np.int32).reshape(n+1, -1)
    plate = _extrude(layers, faces)
    pressure = layers[-1, faces[n*rays:2*n*rays]]
    # The observation region covers a fixed physical band on every refinement.
    band = (np.arange(len(plate)) % len(faces)) < n*rays
    parts = [plate]
    interfaces = []
    tied = request["joint"]["kind"] == "tied"
    for partner in patches:
        rows = 2*n if tied else 2*n+1
        grid = np.arange(len(nodes), len(nodes)+rows*len(partner), dtype=np.int32).reshape(rows, -1)
        nodes = np.vstack([nodes, *(layer(partner, z) for z in np.linspace(0., h, 2*n+1)[:rows])])
        if tied:
            grid = np.vstack((grid, partner))
        quads = _strip(np.arange(len(partner)).reshape(n+1, side+1))
        parts.append(_extrude(grid, quads))
        area = np.bincount(quads.ravel())*(w*2*b/(4*n*side))
        interfaces.append(dict(plate=partner, support=grid[-1], base=grid[0], area=area))
    sizes = [len(p) for p in parts]
    return dict(nodes=nodes, elements=np.vstack(parts), sizes=sizes, interfaces=interfaces,
                pressure=pressure, band=np.flatnonzero(band), sides=rays,
                probes=layers[-1, ids[[0, n, 2*n, -1], ::2*n]].ravel(),
                volume_exact=[(g["length_mm"]*g["width_mm"]-pi*r0*r0)*t, *[w*2*b*h]*2])


def apply_pressure(model, load):
    """Integrate affine pressure on the flat polygon with exact resultant and moment."""
    import numpy as np

    x, faces = model["nodes"], model["pressure"]
    p = x[faces, :2]
    corners = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
    shape = np.zeros((len(x), 3))
    for xi, eta in corners/np.sqrt(3.):
        nx, ny = corners.T
        n = (1+nx*xi)*(1+ny*eta)/4
        dn = np.column_stack((nx*(1+ny*eta), ny*(1+nx*xi)))/4
        da = np.linalg.det(p.transpose(0, 2, 1) @ dn)
        require(np.min(da) > 0, "invalid pressure face")
        points = n @ p
        basis = np.column_stack((np.ones(len(points)), points))
        np.add.at(shape, faces, n[None, :, None]*(basis*da[:, None])[:, None, :])
    basis = np.column_stack((np.ones(len(x)), x[:, :2]))
    resultant = load["down_N"]*np.array([1., *load["center_of_pressure_mm"]])
    # The Q4 interpolation reproduces 1, x and y exactly. The three equations
    # enforce force, first moment about y, and first moment about x.
    gram = basis.T @ shape
    coefficients = np.linalg.solve(gram, resultant)
    pressure = basis[np.unique(faces)] @ coefficients
    require(pressure.min() >= 0., "eccentric load requires tensile pressure on the polygon")
    forces = np.zeros_like(x)
    forces[:, 2] = -(shape @ coefficients)
    require(np.max(np.abs(basis.T @ (-forces[:, 2])-resultant)) <=
            1e-10*load["down_N"]*max(1., abs(x).max()), "pressure equilibrium error")
    exact = pi/4*(load["outer_diameter_mm"]**2-load["inner_diameter_mm"]**2)
    return forces, dict(area_mm2=float(gram[0, 0]), exact_area_mm2=exact,
                        area_error_fraction=float(1.-gram[0, 0]/exact),
                        nominal_mean_MPa=load["down_N"]/exact,
                        affine_MPa_MPa_per_mm=coefficients.tolist(),
                        min_MPa=float(pressure.min()), max_MPa=float(pressure.max()),
                        force_N=forces.sum(axis=0).tolist(),
                        moment_N_mm=np.cross(x, forces).sum(axis=0).tolist())
