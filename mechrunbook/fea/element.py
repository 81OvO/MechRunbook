"""Uniform Hermite beam operators in s = z/L, using translations and d(u)/ds."""

from functools import lru_cache
from math import fsum, hypot, sqrt


def _assemble(n):
    h = 1 / n
    h2 = h*h
    # Local ordering [u0, du0/ds, u1, du1/ds]. Unit rigidity, line mass and thrust.
    elastic = [[12, 6*h, -12, 6*h], [6*h, 4*h2, -6*h, 2*h2],
               [-12, -6*h, 12, -6*h], [6*h, 2*h2, -6*h, 4*h2]]
    mass = [[156, 22*h, 54, -13*h], [22*h, 4*h2, 13*h, -3*h2],
            [54, 13*h, 156, -22*h], [-13*h, -3*h2, -22*h, 4*h2]]
    geometric = [[36, 3*h, -36, 3*h], [3*h, 4*h2, -3*h, -h2],
                 [-36, -3*h, 36, -3*h], [3*h, -h2, -3*h, 4*h2]]
    for scale, local in ((1/h**3, elastic), (h/420, mass), (1/(30*h), geometric)):
        # Clamp the two root DOFs by elimination. Each element spans four DOFs.
        total = [[0.0]*(2*n) for _ in range(2*n)]
        for element in range(n):
            start = 2*element - 2
            for i in range(max(0, -start), 4):
                for j in range(max(0, -start), 4):
                    total[start+i][start+j] += scale*local[i][j]
        yield total


def _factor(k):
    """Banded Cholesky factor of the reduced elastic matrix."""
    lower = [[0.0]*len(k) for _ in k]
    for i in range(len(k)):
        start = max(0, i-3)
        for j in range(start, i+1):
            value = k[i][j] - fsum(lower[i][t]*lower[j][t] for t in range(start, j))
            lower[i][j] = sqrt(value) if i == j else value/lower[j][j]
    return lower


def _forward(lower, b):
    x = [0.0]*len(b)
    for i, row in enumerate(lower):
        x[i] = (b[i] - fsum(row[j]*x[j] for j in range(max(0, i-3), i)))/row[i]
    return x


def _back(lower, b):
    x = [0.0]*len(b)
    for i in reversed(range(len(b))):
        x[i] = (b[i] - fsum(lower[j][i]*x[j] for j in range(i+1, min(len(b), i+4))))/lower[i][i]
    return x


def _apply(a, x):
    return [fsum(row[j]*x[j] for j in range(max(0, i-3), min(len(x), i+4)))
            for i, row in enumerate(a)]


def _dot(a, b):
    return fsum(x*y for x, y in zip(a, b, strict=True))


def _residual(lhs, rhs):
    # Relative Euclidean norm of the residual on free DOFs only.
    return hypot(*(x-y for x, y in zip(lhs, rhs, strict=True)))/hypot(*rhs)


def _modes(k, lower, weight, seed):
    """Solve K u = lambda W u with deflated iteration on L^-1 W L^-T, K=L L^T."""
    basis = []
    for _ in range(3):
        q = seed
        for iteration in range(1, 161):
            w = _forward(lower, _apply(weight, _back(lower, q)))
            for prev in basis:
                projection = _dot(w, prev)
                w = [v-projection*p for v, p in zip(w, prev)]
            scale = hypot(*w)
            w = [v/scale for v in w]
            change = hypot(*(v-u for v, u in zip(w, q)))
            q = w
            if change < 2e-14:
                break
        else:
            raise ArithmeticError("beam eigenvector iteration did not converge")
        basis.append(q)
        u = _back(lower, q)
        rhs = _apply(weight, u)
        value = 1/_dot(u, rhs)  # q is unit length, hence u^T K u = 1.
        residual = _residual(_apply(k, u), [value*v for v in rhs])
        # Positive tip, maximum absolute nodal translation one.
        peak = max(map(abs, u[::2])) * (1 if u[-2] > 0 else -1)
        yield value, (0.0, *(v/peak for v in u[::2])), residual, iteration


@lru_cache(maxsize=32)
def operators(n):
    """Cache only immutable, dimensionless solutions shared by all uniform sections."""
    k, m, g = _assemble(n)
    lower = _factor(k)
    load = [0.0]*(2*n)
    load[-2] = 1.0
    seed = _forward(lower, load)
    u = _back(lower, seed)
    residual = _residual(_apply(k, u), load)
    displacement = (0.0, 0.0, *u)
    # Nodal second derivatives from the outgoing element, last from the incoming one.
    curvature = []
    for i in range(n):
        a, b, c, d = displacement[2*i:2*i+4]
        curvature.append(6*n*n*(c-a) - n*(4*b+2*d))
    curvature.append(6*n*n*(a-c) + n*(2*b+4*d))
    return (displacement, tuple(curvature), residual,
            tuple(_modes(k, lower, m, seed)), tuple(_modes(k, lower, g, seed)))
