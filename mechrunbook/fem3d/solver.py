"""Sparse TET4 statics and consistent-mass normal modes. No CAD dependencies."""

from math import pi, sqrt

from .contact import Factor, System
from .elements import Tet4, array


def _modes(system, count):
    import numpy as np
    from scipy.linalg import eigh
    from scipy.sparse.linalg import LinearOperator, eigsh

    n = len(system.free)
    if type(count) is not int or not 0 <= count <= min(n, 64):
        raise ValueError("invalid number of modes")
    if not count:
        return []
    k = system.open_k
    m = system.solid.m[system.free][:, system.free]
    if n <= 256:
        lam, q = eigh(k.toarray(), m.toarray(), subset_by_index=(0, count-1))
    else:
        inv = LinearOperator(k.shape, matvec=system.open_factor.solve, dtype=float)
        start = np.random.default_rng(0).standard_normal(n)
        lam, q = eigsh(k, M=m, k=count+4, sigma=0., which="LM", OPinv=inv,
                       v0=start, ncv=min(n, max(40, 2*(count+4)+1)), tol=1e-11)
        order = np.argsort(lam)[:count]
        lam, q = lam[order], q[:, order]
    if not (np.isfinite(lam) & (lam > 0)).all():
        raise ValueError("nonpositive or nonfinite modal eigenvalue")
    # A higher eigenpair can have a small residual too. Verify the absence
    # of a lower mode outside the stated tolerance by a shifted SPD test.
    try:
        Factor(k - lam[0]*(1 - 1e-6)*m)
    except ValueError as exc:
        raise ValueError("first modal lower bound could not be certified") from exc
    q /= np.sqrt(np.sum(q*(m @ q), axis=0))
    if not np.max(np.abs(q.T @ (m @ q) - np.eye(count))) <= 1e-7:
        raise ValueError("modal mass orthogonality check failed")
    records = []
    for value, mode in zip(lam, q.T):
        if mode[np.argmax(np.abs(mode))] < 0:
            mode = -mode
        elastic, inertia = k @ mode, value*(m @ mode)
        norm = np.linalg.norm
        error = norm(elastic - inertia)/(norm(elastic) + norm(inertia))
        if not error <= 1e-7:
            raise ValueError(f"modal residual too large, {error}")
        shape = np.zeros(system.solid.x.size)
        shape[system.free] = mode
        records.append(dict(frequency_Hz=sqrt(value)/(2*pi), eigenvalue_s2=float(value),
                            shape=shape.reshape(-1, 3).tolist(), relative_residual=float(error)))
    return records


def _step(system, force):
    import numpy as np

    solid = system.solid
    u, constraint, ground, step = system.solve(force.ravel())
    stress, vm, solid_energy, gradient = solid.recover(u)
    displacement = u.reshape(-1, 3)
    distance = np.linalg.norm(displacement, axis=1)
    reactions = (constraint + ground).reshape(-1, 3)
    net = force + reactions
    ref = solid.x.mean(axis=0)
    arms = solid.x - ref
    df = net.sum(axis=0)
    dm = np.cross(arms, net).sum(axis=0)
    scale = np.linalg.norm(force, axis=1).sum() + np.linalg.norm(reactions, axis=1).sum()
    f_error = np.linalg.norm(df)/(scale or 1.)
    m_error = np.linalg.norm(dm)/((scale or 1.)*np.linalg.norm(arms, axis=1).max())
    # External work here is the final load displacement product. For a spring
    # with a gap, this exceeds twice the stored energy by its force times gap.
    fu = float(force.ravel() @ u)
    expected = 2*(solid_energy + step["link_energy_N_mm"]) + step["gap_work_N_mm"]
    e_error = abs(fu - expected)/(max(abs(fu), abs(expected)) or 1.)
    if ((force.ravel()[system.free].any() and fu <= 0)
            or not np.isfinite([gradient, solid_energy, fu, expected]).all()
            or not np.all(np.array([f_error, m_error, e_error]) <= 1e-7)):
        raise ValueError("force, moment or strain-energy balance check failed")
    step.update(
        displacements_mm=displacement.tolist(), reactions_N=reactions.tolist(),
        fixed_reactions_N=constraint.reshape(-1, 3).tolist(),
        ground_reactions_N=ground.reshape(-1, 3).tolist(),
        stress_MPa=stress.tolist(), von_mises_MPa=vm.tolist(),
        peak_displacement_mm=float(distance.max()), peak_node=int(distance.argmax()),
        peak_von_mises_MPa=float(vm.max()), peak_element=int(vm.argmax()),
        max_displacement_gradient=gradient,
        force_imbalance_N=df.tolist(), moment_imbalance_N_mm=dm.tolist(),
        moment_reference_mm=ref.tolist(), force_residual=float(f_error),
        moment_residual=float(m_error), energy_residual=float(e_error),
        force_displacement_N_mm=fu, strain_energy_N_mm=solid_energy)
    return step


def solve(nodes_mm, tets, material, fixed, links, forces_N, modes):
    """Solve independent small-strain states and optional unloaded open modes.

    Coordinates, supports and forces refer to the same Cartesian frame.
    fixed is an N x 3 Boolean mask. forces_N is T x N x 3. Indices start at
    zero. A link closes for (u_node - u_other) dot direction > gap_mm. Null
    other is ground, null gap is bilateral. Positive gap deflection is elastic
    overtravel, not a hard nonpenetration constraint. Modes use the separated
    tangent even at zero gap, where the directional derivative is one-sided.
    """
    try:
        import numpy as np
        import scipy
    except ImportError as exc:
        raise ValueError("fem3d solve requires NumPy and SciPy") from exc
    try:
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            solid = Tet4(nodes_mm, tets, material)
            forces = array(forces_N, "forces_N")
            if (forces.ndim != 3 or forces.shape[1:] != solid.x.shape or not len(forces)
                    or len(forces)*len(solid.t) > 300000):
                raise ValueError("expected T x N x 3 forces and at most 300000 element states")
            if len(forces)*max(len(solid.x), len(links)) > 1000000:
                raise ValueError("expected at most 1000000 node states and 1000000 link states")
            system = System(solid, fixed, links)
            return dict(
                backend="scipy", scipy_version=scipy.__version__, numpy_version=np.__version__,
                mass_kg=solid.mass_kg, volume_mm3=float(solid.volume.sum()),
                min_mean_ratio=float(solid.quality.min()), free_dof=len(system.free),
                min_scaled_pivot=system.open_factor.min_pivot,
                modal_state="unloaded_open_contacts", mass_matrix="consistent_N_s2_per_mm",
                normalization="unit_modal_mass", modes=_modes(system, modes),
                steps=[_step(system, force) for force in forces])
    except (ArithmeticError, RuntimeError, TypeError, np.linalg.LinAlgError) as exc:
        raise ValueError(f"failed TET4 analysis, {exc}") from exc
