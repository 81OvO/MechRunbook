"""Small-strain and frozen-mode checks on supplied numerical witnesses."""

from math import dist, fsum, hypot, isclose, pi, sqrt


def require(test, message):
    if not test:
        raise ValueError(message)


def fields(obj, keys, name):
    require(type(obj) is dict and set(obj) == set(keys.split()), f"{name} expects {keys}")


def number(value, name, lo=-1e15, hi=1e15):
    require(type(value) in (float, int) and lo <= value <= hi, f"invalid {name}")
    return value


def vector(vals, n, name):
    require(type(vals) is list and len(vals) == n, f"{name} requires {n} components")
    for v in vals:
        number(v, name)
    return vals


def index(i, n):
    require(type(i) is int and 0 <= i < n, "frame out of range")
    return i


def dot(a, b):
    return fsum(x*y for x, y in zip(a, b))


def cross(a, b):
    return [a[(i+1) % 3]*b[(i+2) % 3] - a[(i+2) % 3]*b[(i+1) % 3] for i in range(3)]


def _positive(a):
    """Diagonally equilibrated Cholesky. Reject effectively singular pivots."""
    if any(row[i] <= 0 for i, row in enumerate(a)):
        return False
    scales = [sqrt(row[i]) for i, row in enumerate(a)]
    l = []
    for i, row in enumerate(a):
        line = []
        for j in range(i):
            value = row[j]/scales[i]/scales[j] - dot(line, l[j])
            line.append(value/l[j][j])
        pivot = 1 - dot(line, line)
        if pivot <= 1e-13:
            return False
        l.append(line + [sqrt(pivot)])
    return True


def mode_check(data, frequencies):
    """Rayleigh quotient, eigenpair residual and lower bound excluding a skipped mode."""
    fields(data, "frame K M shape", "mode")
    i = index(data["frame"], len(frequencies))
    phi = data["shape"]
    require(type(phi) is list and 1 <= len(phi) <= 160, "invalid modal dimension")
    n = len(phi)
    scale = hypot(*vector(phi, n, "shape"))
    require(scale > 1e-20, "zero or poorly scaled shape")
    phi = [v/scale for v in phi]
    k, m = data["K"], data["M"]
    for a in (k, m):
        require(type(a) is list and len(a) == n, "K and M must be square")
        for row in a:
            vector(row, n, "matrix row")
        for j in range(n):
            for h in range(j):
                require(isclose(a[j][h], a[h][j], rel_tol=1e-9, abs_tol=1e-12),
                        "K and M must be symmetric")
        require(_positive(a), "K and M must be positive definite")
    kx, mx = [[dot(row, phi) for row in a] for a in (k, m)]
    mass, stiffness = dot(mx, phi), dot(kx, phi)
    require(mass > 1e-24 and stiffness > 1e-24, "ill-scaled modal forms")
    lam = stiffness/mass
    hz = sqrt(lam)/(2*pi)
    residual = dist(kx, [lam*x for x in mx])/(hypot(*kx)+lam*hypot(*mx))
    # A higher eigenvector also has a small residual. Test K - lambda_lower*M.
    lower = lam*(1-1e-6)
    first = _positive([[a-lower*b for a, b in zip(r, s)] for r, s in zip(k, m)])
    observed = frequencies[i]
    matches = None if observed is None else isclose(hz, observed, rel_tol=1e-6)
    minimum = None
    if observed is not None:
        low = min(f for f in frequencies if f is not None)
        if not isclose(observed, low, rel_tol=1e-9):
            minimum = False
        elif None not in frequencies:
            minimum = True
    return dict(frame=i, dof=n, rayleigh_Hz=hz, residual=residual, first=first,
                matches_history=matches, at_minimum=minimum)


def recover(element, material, history, frame_count):
    """TET4 or straight-sided TET10. Vertices then edges 01 12 02 03 13 23."""
    fields(element, "frame nodes_mm u_mm barycentric", "element")
    frame = index(element["frame"], frame_count)
    x, u = element["nodes_mm"], element["u_mm"]
    require(type(x) is list and len(x) in (4, 10) and type(u) is list and len(u) == len(x),
            "expected TET4 or TET10 with one displacement per node")
    for a in x + u:
        vector(a, 3, "node")
    b = vector(element["barycentric"], 4, "barycentric")
    require(min(b) >= 0 and abs(sum(b)-1) < 1e-10, "invalid material point")
    sides = [[v-w for v, w in zip(r, x[0])] for r in x[1:4]]
    cof = [cross(sides[(i+1) % 3], sides[(i+2) % 3]) for i in range(3)]
    det = dot(sides[0], cof[0])
    size = max(hypot(*r) for r in sides)
    require(det > max(1e-24, 1e-10*size**3), "inverted or degenerate element")
    grads = [[v/det for v in row] for row in cof]
    grads.insert(0, [-fsum(col) for col in zip(*grads)])
    d = grads
    if len(x) == 10:
        d = [[(4*b[i]-1)*v for v in r] for i, r in enumerate(grads)]
        for q, (i, j) in enumerate(((0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3)), 4):
            mid = [(a+c)/2 for a, c in zip(x[i], x[j])]
            require(dist(mid, x[q]) <= 1e-7*size, "only straight-sided TET10 supported")
            d.append([4*(b[j]*s + b[i]*t) for s, t in zip(grads[i], grads[j])])
    grad = [[dot(col, deriv) for deriv in zip(*d)] for col in zip(*u)]
    e, nu = material["E_MPa"], material["nu"]
    shear2 = e/(1+nu)
    hydro = nu/(1-2*nu)*fsum(grad[i][i] for i in range(3))
    stress = [shear2*(hydro+grad[i][i]) for i in range(3)]
    stress += [shear2*(grad[i][j]+grad[j][i])/2 for i, j in ((0, 1), (1, 2), (2, 0))]
    err = dist(stress, history[frame]) if frame < len(history) else None
    return dict(frame=frame, nodes=len(x), stress_MPa=stress, error_MPa=err,
                matches=None if err is None else err <= 1e-6 + 1e-7*hypot(*stress))
