"""Transverse static bending of a solid, linearly tapered circular cantilever."""

from math import fsum, isfinite, pi, sqrt


_FIELDS = {"length_mm", "root_d_mm", "tip_d_mm", "E_MPa", "limit_MPa", "limit_mm"}
_MESHES = (8, 16, 32, 64)
# Four Gauss points on [0,1] integrate the degree-six stiffness integrand exactly.
_GAUSS = tuple(((1 + sign*x)/2, w/2)
               for x, w in ((0.8611363115940526, 0.34785484513745385),
                            (0.3399810435848563, 0.6521451548625461))
               for sign in (-1, 1))


def _number(value, name, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{name} must be a finite number in [{low}, {high}]")
    return float(value)


def _assemble(n, ratio):
    # Lower triangle K[i,j] in band[i][i-j]. DOFs are [w, h*theta] at each
    # node, h=L/n. Divide stiffness by E*I_root/h^3 before assembly.
    band = [[0.0]*4 for _ in range(2*n+2)]
    for e in range(n):
        for r, weight in _GAUSS:
            b = (12*r-6, 6*r-4, 6-12*r, 6*r-2)
            factor = weight*(1 + (ratio-1)*(e+r)/n)**4
            for i in range(4):
                for j in range(i+1):
                    band[2*e+i][i-j] += factor*b[i]*b[j]
    return band


def _displacements(band, load):
    """Eliminate root displacement and rotation, then solve by band Cholesky."""
    size = len(band)
    lower = [[0.0]*4 for _ in band]
    u = [0.0]*size
    for i in range(2, size):
        start = max(2, i-3)
        for j in range(start, i+1):
            v = band[i][i-j] - fsum(lower[i][i-k]*lower[j][j-k] for k in range(start, j))
            if i == j:
                if not isfinite(v) or v <= 1e-14*band[i][0]:
                    raise ArithmeticError("unreliable stiffness pivot")
                lower[i][0] = sqrt(v)
            else:
                lower[i][i-j] = v/lower[j][0]
        rhs = load if i == size-2 else 0.0
        u[i] = (rhs-fsum(lower[i][i-j]*u[j] for j in range(start, i)))/lower[i][0]
    for i in reversed(range(2, size)):
        u[i] = (u[i]-fsum(lower[j][j-i]*u[j] for j in range(i+1, min(size, i+4))))/lower[i][0]
    return u


def _peak(u, n, ratio):
    # Surface stress is proportional to d*kappa, quadratic on each element.
    # Test both ends of every element (including both sides of shared nodes)
    # and every interior stationary point. Curvature is piecewise linear.
    peak, station = 0.0, 0.0
    step = (ratio-1)/n
    for e in range(n):
        a, b, c, d = u[2*e:2*e+4]
        d0 = 1 + e*step
        k0 = 6*(c-a) - 4*b - 2*d
        dk = 12*(a-c) + 6*(b+d)
        points = [0.0, 1.0]
        if step*dk:
            r = -(d0*dk + step*k0)/(2*step*dk)
            if 0 < r < 1:
                points.append(r)
        for r in points:
            value = abs((d0+step*r)*(k0+dk*r))*n*n
            if value > peak:
                peak, station = value, (e+r)/n
    return peak, station


def _mesh(n, ratio):
    # Unit force and length, unit root EI. Physical scales are restored once
    # the residual and equilibrium checks have been made, even for zero load.
    band = _assemble(n, ratio)
    load = 1/n**3
    u = _displacements(band, load)
    actions = [fsum(band[max(i,j)][abs(i-j)]*u[j]
                    for j in range(max(0,i-3), min(len(u),i+4)))/load for i in range(len(u))]
    actions[-2] -= 1
    peak, station = _peak(u, n, ratio)
    if u[-2] <= 0 or peak <= 0 or not all(map(isfinite, (*actions, *u, peak, station))):
        raise ArithmeticError("invalid beam response")
    return dict(tip=u[-2], rotation=n*u[-1], stress=peak, station=station,
                shear=actions[0], moment=actions[1]/n, residual=max(map(abs, actions[2:])))


def solve(probe, force_N):
    """Screen a clamped probe under a nonnegative transverse tip force in N."""
    if type(probe) is not dict or set(probe) != _FIELDS:
        raise ValueError("probe requires exactly " + ", ".join(sorted(_FIELDS)))
    length = _number(probe["length_mm"], "length_mm", 1, 5000)
    root = _number(probe["root_d_mm"], "root_d_mm", .1, 500)
    tip = _number(probe["tip_d_mm"], "tip_d_mm", .1, root)
    modulus = _number(probe["E_MPa"], "E_MPa", 1, 1e6)
    force = _number(force_N, "force_N", 0, 1e6)
    for name in ("limit_mm", "limit_MPa"):
        if _number(probe[name], name, 0, 1e9) <= 0:
            raise ValueError(name + " must be positive")

    # Castigliano integral and the global extremum of M(x)/Z(x), independent
    # of the Galerkin assembly. A sufficiently steep taper peaks away from x=0.
    ratio = tip/root
    x = 1-tip/(2*(root-tip)) if 3*tip < 2*root else 0.0
    d = root + (tip-root)*x
    reference = dict(deflection_mm=64*force*length**3/(3*pi*modulus*root**3*tip),
                     stress_MPa=32*force*length*(1-x)/(pi*d**3),
                     peak_x_mm=x*length if force else None)
    limits = {"deflection_mm": probe["limit_mm"], "stress_MPa": probe["limit_MPa"]}
    failed = [field for field, limit in limits.items() if reference[field] > limit]
    unresolved = []
    if length < 5*root:
        unresolved.append("short_beam")
    if reference["deflection_mm"] > .05*length:
        unresolved.append("large_displacement")

    inertia = pi*root**4/64
    scale = length**3/(modulus*inertia)
    stress_scale = length*root/(2*inertia)
    meshes = []
    previous = None
    for n in _MESHES:
        try:
            m = _mesh(n, ratio)
        except ArithmeticError:
            unresolved.append("stiffness_solve")
            break
        row = dict(elements=n, free_dofs=2*n, element_mm=length/n,
                   deflection_mm=m["tip"]*scale*force, tip_rotation_rad=m["rotation"]*(scale/length)*force,
                   stress_MPa=m["stress"]*stress_scale*force, peak_x_mm=m["station"]*length if force else None,
                   reaction_N=m["shear"]*force, reaction_Nmm=m["moment"]*length*force,
                   relative_residual=m["residual"], equilibrium_error=max(abs(m["shear"]+1), abs(m["moment"]+1)),
                   deflection_error=abs(m["tip"]*3*ratio-1),
                   stress_error=abs(m["stress"]*(d/root)**3/(1-x)-1))
        if previous:
            for key, label in (("tip", "deflection_change"), ("stress", "stress_change")):
                row[label] = abs(previous[key]/m[key]-1)
        meshes.append(row)
        previous = m

    tolerances = dict(relative_residual=1e-7, equilibrium_error=1e-6, deflection_error=1e-5,
                      stress_error=1e-3, deflection_change=1e-5, stress_change=3e-3)
    converged = (len(meshes) == len(_MESHES) and
                 all(row[k] <= tolerances[k] for row in meshes for k in ("relative_residual", "equilibrium_error")) and
                 all(meshes[-1][k] <= v for k, v in tolerances.items()))
    fine = meshes[-1] if len(meshes) == len(_MESHES) else {}
    if not converged:
        unresolved.append("mesh_verification")
    if fine and any(fine[k] > limit >= reference[k] for k, limit in limits.items()):
        unresolved.append("mesh_limit_disagreement")
    if force > 0 and fine and any(not fine[k] or not reference[k] for k in limits):
        unresolved.append("response_underflow")
    return dict(status="FAIL" if failed else "UNVERIFIED" if unresolved else "PASS",
                force_N=force, model="linear_tapered_euler_bernoulli", boundary="clamped_root_transverse_tip_load",
                engineering_release=False, inputs=dict(probe), meshes=meshes, converged=converged,
                tolerances=tolerances, reference=reference, limit_basis="reference", failed=failed,
                unresolved=unresolved, **{k: fine.get(k) for k in
                    ("deflection_mm", "stress_MPa", "peak_x_mm", "reaction_N", "reaction_Nmm")})
