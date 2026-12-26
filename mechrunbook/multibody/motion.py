"""World Jacobians and analytic velocity/acceleration closure on solved poses."""
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np


class Unresolved(Exception):
    """A valid input cannot establish a unique, balanced dynamic state."""

    def __init__(self, reason, **details):
        super().__init__(reason)
        self.details = dict(reason=reason, **details)


def derivatives(frames, index, ids):
    """First and second derivatives of the local quadratic in actual sample time."""
    start = min(max(0, index-1), len(frames)-3)
    rows = frames[start:start+3]
    # Fit the round-trip decimal samples exactly. Subtracting binary floats can
    # otherwise create a fictitious acceleration or reverse friction at a stop.
    times = [Fraction(str(row["time_s"])) for row in rows]
    h1, h2 = times[1]-times[0], times[2]-times[1]
    offset = times[index-start]-times[0]-h1/2
    speed, accel = [], []
    for key in ids:
        x, y, z = (Fraction(str(row["q"][key])) for row in rows)
        u = (y-x)/h1
        a = 2*((z-y)/h2-u)/(h1+h2)
        speed.append(float(u+offset*a))
        accel.append(float(a))
    return np.array(speed), np.array(accel)


@dataclass
class Body:
    origin: np.ndarray
    rotation: np.ndarray
    linear: np.ndarray
    angular: np.ndarray
    axis: np.ndarray | None = None
    omega: np.ndarray = field(default_factory=lambda: np.zeros(3))
    # Bias accelerations for qdd=0, including transport and Coriolis terms.
    alpha: np.ndarray = field(default_factory=lambda: np.zeros(3))
    accel: np.ndarray = field(default_factory=lambda: np.zeros(3))

    def jacobian(self, arm):
        return self.linear + np.cross(self.angular.T, arm).T

    def bias(self, arm):
        return self.accel + np.cross(self.alpha, arm) + np.cross(self.omega,
                                                                 np.cross(self.omega, arm))


def _tree(joints, poses, columns):
    jac = np.zeros((3, len(columns)))
    bodies = {"world": Body(np.zeros(3), np.eye(3), jac, jac)}
    for j in joints:
        parent = bodies[j["parent"]]
        pose = poses[j["child"]]
        origin = np.asarray(pose["origin_m"], float)
        rotation = np.asarray(pose["rotation"], float)
        child = Body(origin, rotation, parent.jacobian(origin-parent.origin), parent.angular.copy())
        if j["type"] != "fixed":
            # Rotating about the local axis does not change that axis.
            child.axis = rotation @ j["axis"] / np.linalg.norm(j["axis"])
            target = child.angular if j["type"] == "R" else child.linear
            target[:, columns[j["id"]]] += child.axis
        bodies[j["child"]] = child
    return bodies


def _transport(joints, bodies, columns, speed):
    for j in joints:
        parent, child = bodies[j["parent"]], bodies[j["child"]]
        child.omega = child.angular @ speed
        child.alpha = parent.alpha
        child.accel = parent.bias(child.origin-parent.origin)
        if j["type"] != "fixed":
            transport = np.cross(parent.omega, child.axis) * speed[columns[j["id"]]]
            if j["type"] == "R":
                child.alpha = child.alpha + transport
            else:
                child.accel += 2*transport


@dataclass
class Closure:
    key: str
    a: Body
    b: Body
    arm_a: np.ndarray
    arm_b: np.ndarray
    directions: np.ndarray
    length: float
    jacobian: np.ndarray
    rows: slice

    def bias(self, speed):
        offset = self.a.bias(self.arm_a) - self.b.bias(self.arm_b)
        result = self.directions @ offset
        if self.length:
            # d²|r|/dt² has a transverse centripetal term as well as n dot r''.
            v = self.jacobian @ speed
            n = self.directions[0]
            tangent = v - n*(n @ v)
            result[0] += tangent @ tangent / self.length
        return result


def _closures(spec, bodies, n):
    rows, links = [], []
    for c in spec:
        a, b = (bodies[c[k]["body"]] for k in ("a", "b"))
        ra, rb = a.rotation @ c["a"]["point_m"], b.rotation @ c["b"]["point_m"]
        delta = (a.origin+ra) - (b.origin+rb)
        dist = float(np.linalg.norm(delta))
        length = c.get("length_m", 0)
        error = abs(dist-length)
        if error > 1e-7 or (length and (dist <= 1e-12 or error > 1e-6*length)):
            raise Unresolved("closure_geometry", interface=c["id"], error_m=error)
        directions = (delta/dist)[None, :] if length else np.eye(3)
        jac = a.jacobian(ra) - b.jacobian(rb)
        indices = slice(len(rows), len(rows)+len(directions))
        links.append(Closure(c["id"], a, b, ra, rb, directions, dist if length else 0,
                             jac, indices))
        rows.extend(directions @ jac)
    return links, np.asarray(rows).reshape(len(rows), n)


def resolve(joints, motion, frame, columns, active, passive, velocity, acceleration):
    """Map independent coordinate rates to the whole tree, testing uniqueness."""
    n = len(columns)
    bodies = _tree(joints, frame["poses"], columns)
    links, c = _closures(motion.get("constraints", []), bodies, n)
    passive_jac = c[:, passive]
    if not active or len(passive) != len(c):
        raise Unresolved("actuation_count", active=len(active), passive=len(passive),
                         closure_rows=len(c))
    mapping = np.eye(n)[:, active]
    report = dict(passive_count=len(passive), rank=len(passive), margin=None,
                  determinant_sign=None, velocity_error_m_s=0., acceleration_error_m_s2=0.)
    if passive:
        opts = motion.get("options", {})
        scale = opts.get("length_scale_m", 1.)
        kinds = [j["type"] for j in joints if j["type"] != "fixed"]
        factors = [1. if kinds[i] == "P" else 1./scale for i in passive]
        scaled = passive_jac*factors
        sv = np.linalg.svd(scaled, compute_uv=False)
        margin = float(sv[-1]/max(1., sv[0]))
        tolerance = max(1e-8, opts.get("singular_margin", 1e-5))
        rank = int(np.sum(sv > max(1., sv[0])*opts.get("rank_tolerance", 1e-8)))
        if rank != len(passive) or margin < tolerance or np.linalg.cond(passive_jac) > 1e10:
            raise Unresolved("passive_singular", rank=rank, margin=margin, minimum=tolerance)
        report.update(margin=margin, determinant_sign=int(np.linalg.slogdet(scaled)[0]))
        mapping[passive] = np.linalg.solve(passive_jac, -c[:, active])
    speed = mapping @ velocity
    _transport(joints, bodies, columns, speed)
    accel = mapping @ acceleration
    if passive:
        gamma = np.concatenate([link.bias(speed) for link in links])
        accel[passive] -= np.linalg.solve(passive_jac, gamma)
        v_error = float(np.linalg.norm(c @ speed, np.inf))
        a_error = float(np.linalg.norm(c @ accel + gamma, np.inf))
        report.update(velocity_error_m_s=v_error, acceleration_error_m_s2=a_error)
        if v_error > 1e-7 or a_error > 1e-7:
            raise Unresolved("closure_derivatives", **report)
    return bodies, links, c, mapping, speed, accel, report
