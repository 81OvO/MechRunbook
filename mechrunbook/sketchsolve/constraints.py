"""Scalar constraint equations with exact first derivatives in sketch coordinates."""
from math import atan2, cos, hypot, radians, sin

from ..featuretree.parameters import evaluate, identifier
from ..machine.expressions import number
from ..solid.spec import fields, require


# P denotes a point, C a circle. Segment endpoints need no separate line entity.
SIGNATURES = {
    "x": "P", "y": "P", "dx": "PP", "dy": "PP", "distance": "PP", "heading_deg": "PP",
    "radius": "C", "diameter": "C", "angle_deg": "PPPP",
    "horizontal": "PP", "vertical": "PP", "coincident": "PP", "midpoint": "PPP",
    "concentric": "CC", "equal_radius": "CC", "external_tangent": "CC",
    "on_circle": "PC", "on_line": "PPP", "left_tangent": "PPC",
    "parallel": "PPPP", "perpendicular": "PPPP", "equal_length": "PPPP",
}
DIMENSIONS = {"x", "y", "dx", "dy", "distance", "heading_deg", "radius", "diameter", "angle_deg"}
LINEAR = {"x", "y", "dx", "dy", "radius", "diameter", "horizontal", "vertical", "coincident",
          "midpoint", "concentric", "equal_radius"}
MIN_LENGTH = 1e-5


def seed(value):
    require(abs(number(value)) <= 1e7, "invalid initial sketch coordinate")
    return float(value)


def variables(request):
    """Coordinates are initial guesses, never dimensions unless explicitly constrained."""
    points, circles = request["points"], request.get("circles", {})
    require(type(points) is dict and points and type(circles) is dict,
            "expected points and optional circles objects")
    require(not points.keys() & circles.keys(), "point and circle names overlap")
    require(2 * len(points) + len(circles) <= 96, "at most 96 unknowns")
    values = {}
    for p in sorted(points):
        xy = points[identifier(p)]
        require(type(xy) is list and len(xy) == 2, f"expected [x,y] for {p}")
        values["x_" + p], values["y_" + p] = map(seed, xy)
    for c in sorted(circles):
        circle = circles[identifier(c)]
        fields(circle, {"center", "radius"})
        require(identifier(circle["center"]) in points, f"unknown center for {c}")
        radius = seed(circle["radius"])
        require(radius >= MIN_LENGTH, f"invalid initial radius for {c}")
        values["r_" + c] = radius
    return values


def constraints(request, params):
    items = request["constraints"]
    require(type(items) is list and len(items) <= 144, "expected up to 144 constraints")
    rows, seen, dependencies = [], set(), {}
    for raw in items:
        require(type(raw) is dict and type(raw.get("kind")) is str and raw["kind"] in SIGNATURES,
                "unknown constraint kind")
        k = raw["kind"]
        fields(raw, {"id", "kind", "refs"} | ({"value"} if k in DIMENSIONS else set()))
        label, refs = identifier(raw["id"]), raw["refs"]
        require(label not in seen, "duplicate constraint " + label)
        seen.add(label)
        signature = SIGNATURES[k]
        require(type(refs) is list and len(refs) == len(signature), f"{label} expects {signature}")
        for name, role in zip(refs, signature):
            pool = request["points"] if role == "P" else request.get("circles", {})
            require(identifier(name) in pool, f"{label} references unknown entity {name}")
        if len(refs) == 4:
            require(refs[0] != refs[1] and refs[2] != refs[3], f"repeated endpoint in {label}")
        else:
            require(len(set(refs)) == len(refs), f"repeated entity in {label}")
        used = set()
        value = evaluate(raw["value"], params, used) if k in DIMENSIONS else None
        if k in ("distance", "radius", "diameter"):
            require(value >= MIN_LENGTH, f"nonpositive or tiny dimension in {label}")
        dependencies[label] = sorted(used)
        rows.append((label, k, refs, value))
    return rows, dependencies


class Equations:
    """Evaluate residuals and derivatives together, retaining scalar provenance."""

    def __init__(self, np, variables, circles, constraints):
        self.np = np
        self.names = list(variables)
        self.index = {name: i for i, name in enumerate(self.names)}
        self.centers = {c: entity["center"] for c, entity in circles.items()}
        self.constraints = constraints
        self.eye = np.eye(len(variables))
        self.ids, self.units, self.linear = [], [], []
        for name, kind, *_ in constraints:
            count = 2 if kind in ("concentric", "coincident", "midpoint") else 1
            self.ids.extend([name] * count)
            self.linear.extend([kind in LINEAR] * count)
            unit = ("rad" if kind.endswith("_deg") else
                    "ratio" if kind in ("parallel", "perpendicular") else "mm")
            self.units.extend([unit] * count)
        self.weights = np.array([1. if unit == "mm" else 10. for unit in self.units])

    def __call__(self, vector):
        np, eye = self.np, self.eye
        errors, jacobian, collapsed = [], [], []

        def emit(residual, derivative):
            errors.append(residual)
            jacobian.append(derivative)

        def point(name):
            i = self.index["x_" + self.centers.get(name, name)]
            return vector[i:i + 2], eye[i:i + 2]

        def delta(a, b):
            pa, ja = point(a)
            pb, jb = point(b)
            return pb - pa, jb - ja

        def segment(a, b):
            v, dv = delta(a, b)
            length = hypot(*v)
            if length < MIN_LENGTH:
                collapsed.append(label)
            # A zero vector has no well-defined direction. Keep the residual finite,
            # report the degeneracy and never certify its linearization.
            ux, uy = v / length if length > 1e-12 else (1., 0.)
            dl = ux * dv[0] + uy * dv[1]
            da = (-uy * dv[0] + ux * dv[1]) / max(length, 1e-12)
            return length, dl, atan2(uy, ux), da

        def radius(c):
            i = self.index["r_" + c]
            return vector[i], eye[i]

        for label, kind, refs, target in self.constraints:
            a = refs[0]
            if kind in ("x", "y", "dx", "dy", "horizontal", "vertical"):
                value, jac = point(a) if len(refs) == 1 else delta(*refs)
                axis = int(kind in ("y", "dy", "horizontal"))
                emit(value[axis] - (target or 0.), jac[axis])
            elif kind in ("coincident", "concentric", "midpoint"):
                value, jac = delta(a, refs[1])
                if kind == "midpoint":
                    v, j = delta(a, refs[2])
                    value, jac = (value + v) / 2, (jac + j) / 2
                for index in (0, 1):
                    emit(value[index], jac[index])
            elif kind in ("radius", "diameter", "equal_radius"):
                r, dr = radius(a)
                if kind == "equal_radius":
                    s, ds = radius(refs[1])
                    emit(r - s, dr - ds)
                else:
                    scale = 2 if kind == "diameter" else 1
                    emit(scale * r - target, scale * dr)
            elif kind in ("distance", "on_circle", "external_tangent"):
                length, dl, _, _ = segment(*refs)
                if kind != "distance":
                    target, dr = radius(refs[1])
                    dl = dl - dr
                    if kind == "external_tangent":
                        r, dr = radius(a)
                        target, dl = target + r, dl - dr
                emit(length - target, dl)
            elif kind in ("on_line", "left_tangent"):
                p, start, end = refs if kind == "on_line" else (refs[2], refs[0], refs[1])
                _, _, angle, da = segment(start, end)
                v, dv = delta(start, p)
                c, s = cos(angle), sin(angle)
                offset = c * v[1] - s * v[0]
                jac = c * dv[1] - s * dv[0] - (c * v[0] + s * v[1]) * da
                if kind == "left_tangent":
                    r, dr = radius(p)
                    offset, jac = offset - r, jac - dr
                emit(offset, jac)
            else:
                length, dl, angle, da = segment(*refs[:2])
                if len(refs) == 4:
                    other, do, b, db = segment(*refs[2:])
                    angle, da = b - angle, db - da
                if kind == "equal_length":
                    emit(other - length, do - dl)
                elif kind == "parallel":
                    emit(sin(angle), cos(angle) * da)
                elif kind == "perpendicular":
                    emit(cos(angle), -sin(angle) * da)
                else:
                    error = angle - radians(target)
                    emit(atan2(sin(error), cos(error)), da)
        return (np.asarray(errors), np.asarray(jacobian).reshape((-1, len(vector))),
                sorted(set(collapsed)))
