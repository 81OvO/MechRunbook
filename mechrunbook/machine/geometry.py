"""Small rigid-body kernel. Bases store local X, Y, Z as world vectors."""
from dataclasses import dataclass
from math import cos, sin, radians, sqrt, hypot

I = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))
O = (0., 0., 0.)
EPS = 1e-8  # mm, for geometric contact only


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def scale(a, v):
    return tuple(x * v for x in a)


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def cross(a, b):
    return (a[1]*b[2] - a[2]*b[1],
            a[2]*b[0] - a[0]*b[2],
            a[0]*b[1] - a[1]*b[0])


def rotate(basis, vec):
    return tuple(dot(row, vec) for row in zip(*basis))


def compose(parent, local):
    return tuple(rotate(parent, col) for col in local)


def turn(axis, angle):
    theta = radians(angle % 360)
    c, s = cos(theta), sin(theta)
    if axis == "x":
        return I[0], (0., c, s), (0., -s, c)
    if axis == "y":
        return (c, 0., -s), I[1], (s, 0., c)
    return (c, s, 0.), (-s, c, 0.), I[2]


def locate(nodes, q):
    """Forward kinematics for a topologically ordered forest."""
    origins, axes = {}, {}
    for key, node in nodes.items():
        parent = node.get("parent")
        r = axes.get(parent, I)
        p = add(origins.get(parent, O), rotate(r, node.get("xyz_mm", O)))
        for axis, angle in zip("zyx", reversed(node.get("rpy_deg", O))):
            if angle:
                r = compose(r, turn(axis, angle))
        if "joint" in node:
            j = node["joint"]
            if j["kind"] == "linear":
                p = add(p, scale(r["xyz".index(j["axis"])], q[key]))
            else:
                r = compose(r, turn(j["axis"], q[key]))
        origins[key], axes[key] = p, r
    return origins, axes


@dataclass
class Body:
    center: tuple
    axes: tuple
    half: tuple
    cylinder: bool

    def extent(self, axis):
        """Analytic support radius along a unit direction."""
        x, y, z = self.axes
        a, b, c = self.half
        axial = c * abs(dot(z, axis))
        if self.cylinder:
            return axial + a * hypot(dot(x, axis), dot(y, axis))
        return axial + a * abs(dot(x, axis)) + b * abs(dot(y, axis))

    def bounds(self):
        h = tuple(self.extent(u) for u in I)
        return sub(self.center, h), add(self.center, h)


def body(part, point, basis):
    cylinder = part["shape"] == "cylinder"
    if cylinder:
        half = (part["radius_mm"], part["radius_mm"], part["height_mm"] / 2)
    else:
        half = scale(part["size_mm"], .5)
    return Body(point, basis, half, cylinder)


def _directions(a, b, delta):
    # Include the same world projections used in the broad phase.
    yield from I
    yield from a.axes
    yield from b.axes
    for u in a.axes:
        for v in b.axes:
            yield cross(u, v)
    yield delta
    # Radial separation for parallel cylinders and the line from a
    # cylinder axis to the closest transverse point of an aligned box.
    for c, other in ((a, b), (b, a)):
        if c.cylinder:
            v = sub(c.center, other.center)
            if not other.cylinder:
                for axis, half in zip(other.axes, other.half):
                    v = sub(v, scale(axis, max(-half, min(half, dot(v, axis)))))
            yield cross(c.axes[2], cross(v, c.axes[2]))


def separation(a, b):
    """Best projected gap. A separating axis is a sufficient certificate.

    SAT is complete for boxes. Curved bodies use exact supports along a
    finite candidate set; no separation found means a possible conflict.
    """
    delta = sub(b.center, a.center)
    best = -float("inf")
    for u in _directions(a, b, delta):
        norm = sqrt(dot(u, u))
        if norm > 1e-12:
            u = scale(u, 1 / norm)
            best = max(best, abs(dot(delta, u)) - a.extent(u) - b.extent(u))
    return 0. if abs(best) <= EPS else best


def quick_bound(a, b):
    """Each world-axis gap alone certifies at least that separation."""
    lo, hi = a
    low, high = b
    return max(low[0]-hi[0], lo[0]-high[0], low[1]-hi[1], lo[1]-high[1],
               low[2]-hi[2], lo[2]-high[2])
