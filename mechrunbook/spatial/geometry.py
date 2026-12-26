"""World-frame rigid transforms, point Jacobians and SO(3) residuals."""

from dataclasses import dataclass
from math import atan2, sin, tan

import numpy as np

from .model import Frame, Model, Point


def skew(v):
    x, y, z = v
    return np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])


def _rotate(axis, q):
    k = skew(axis)
    return np.eye(3) + sin(q) * k + (2 * sin(0.5 * q)**2) * (k @ k)


def _rotation_error(matrix):
    """Principal world rotation vector, including exact half turns."""
    v = 0.5 * np.array([matrix[2, 1] - matrix[1, 2], matrix[0, 2] - matrix[2, 0],
                        matrix[1, 0] - matrix[0, 1]])
    s = np.linalg.norm(v)
    c = max(-1.0, min(1.0, (np.trace(matrix) - 1) / 2))
    theta = atan2(s, c)
    if c >= 0 and s < 1e-10:
        return v
    if c < 0 and s < 1e-5:
        symmetric = 0.5 * (matrix + matrix.T) - c * np.eye(3)
        axis = symmetric[:, np.argmax(np.diag(symmetric))]
        axis = axis / np.linalg.norm(axis)
        if axis @ v < 0.0:
            axis = -axis
        return axis * theta
    return (theta / s) * v


def _log_derivative(vector):
    """d log(Exp(delta) R) / d delta at zero, in the current world frame."""
    theta = np.linalg.norm(vector)
    scale = 1.0 / 12 if theta < 1e-4 else (1 - theta / (2 * tan(0.5 * theta))) / theta**2
    k = skew(vector)
    return np.eye(3) - 0.5 * k + scale * (k @ k)


@dataclass
class Pose:
    p: np.ndarray
    rotation: np.ndarray
    linear: np.ndarray
    angular: np.ndarray
    path_scale: float

    def point(self, offset):
        r = self.rotation @ offset
        return self.p + r, self.linear - skew(r) @ self.angular

    def report(self):
        return {"origin_m": self.p.tolist(), "rotation": self.rotation.tolist()}

    def resolution(self, point):
        # A precision screen, not a rigorous bound on accumulated error.
        return 8 * np.finfo(float).eps * (self.path_scale + np.linalg.norm(point.offset))


def forward(model: Model, q: np.ndarray) -> dict[str, Pose]:
    """Propagate spatial twists at the moving body origins, not at the world origin."""
    columns = {k: i for i, k in enumerate(model.moving)}
    zeros = np.zeros((3, len(q)))
    poses = {"world": Pose(np.zeros(3), np.eye(3), zeros, zeros, 0.0)}
    for joint in model.tree:
        parent = poses[joint.parent]
        r = parent.rotation @ joint.origin
        path_scale = parent.path_scale + np.linalg.norm(joint.origin)
        rotation = parent.rotation @ joint.rotation
        angular = parent.angular.copy()
        if joint.type != "fixed":
            axis = rotation @ joint.axis
            column = columns[joint.id]
            if joint.type == "R":
                rotation = rotation @ _rotate(joint.axis, q[column])
                angular[:, column] = axis
            else:
                r += axis * q[column]
                path_scale += abs(q[column])
        linear = parent.linear - skew(r) @ parent.angular
        if joint.type == "P":
            linear[:, column] = axis
        poses[joint.child] = Pose(parent.p + r, rotation, linear, angular, path_scale)
    return poses


@dataclass
class State:
    poses: dict[str, Pose]
    residuals: list[dict]
    max_error_m: float
    max_error_rad: float
    resolution_m: float
    degenerate: list[str]
    errors: np.ndarray
    jacobian: np.ndarray
    closure: np.ndarray
    task: np.ndarray


def evaluate(model: Model, frame: Frame, q: np.ndarray, scales: np.ndarray) -> State:
    """Use dimensionless rows (m/L, rad) and columns (P/L, R) for SVD and search."""
    poses = forward(model, q)
    length_scale = model.options.length_scale_m
    closure, task, search, errors, residuals, degenerate = [], [], [], [], [], []
    max_m = max_rad = resolution = 0.0
    for constraint in model.constraints:
        pa, ja = poses[constraint.a.body].point(constraint.a.offset)
        pb, jb = poses[constraint.b.body].point(constraint.b.offset)
        resolution = max(resolution, poses[constraint.a.body].resolution(constraint.a),
                         poses[constraint.b.body].resolution(constraint.b))
        error, jac = pa - pb, ja - jb
        row = {"id": constraint.id, "source": "closure"}
        if constraint.length is None:
            row["type"] = "coincident"
        else:
            row["type"] = "distance"
            distance = float(np.linalg.norm(error))
            if distance <= 8 * np.finfo(float).eps * max(1.0, np.linalg.norm(pa), np.linalg.norm(pb)):
                degenerate.append(constraint.id)
                jac = np.zeros((1, len(q)))
            else:
                jac = (error[None, :] / distance) @ jac
            error = np.array([distance - constraint.length])
        row["residual_m"] = error.tolist()
        row["error_m"] = float(np.linalg.norm(error))
        max_m = max(max_m, row["error_m"])
        residuals.append(row)
        closure.append(jac * scales / length_scale)
        errors.append(error / length_scale)

    for target in frame.targets:
        pose = poses[target.point.body]
        row = {"id": target.id, "source": "target"}
        if target.position is not None:
            p, jac = pose.point(target.point.offset)
            resolution = max(resolution, pose.resolution(target.point))
            error = p - target.position
            row["residual_m"] = error.tolist()
            row["error_m"] = float(np.linalg.norm(error))
            max_m = max(max_m, row["error_m"])
            task.append(jac * scales / length_scale)
            search.append(task[-1])
            errors.append(error / length_scale)
        if target.rotation is not None:
            error = _rotation_error(pose.rotation @ target.rotation.T)
            row["residual_rad"] = error.tolist()
            row["error_rad"] = float(np.linalg.norm(error))
            max_rad = max(max_rad, row["error_rad"])
            task.append(pose.angular * scales)
            search.append(_log_derivative(error) @ task[-1])
            errors.append(error)
        residuals.append(row)

    def stack(blocks):
        return np.vstack(blocks) if blocks else np.empty((0, len(q)))

    return State(poses, residuals, max_m, max_rad, float(resolution), degenerate,
                 np.concatenate(errors) if errors else np.empty(0),
                 stack(closure + search), stack(closure), stack(task))


def branch_report(model: Model, poses: dict[str, Pose]) -> list[dict]:
    reports = []
    for branch in model.branches:
        a, b, c, d = (poses[p.body].point(p.offset)[0] for p in branch.points)
        u, v, w = b - a, c - a, d - a
        volume = float(np.cross(u, v) @ w)
        denominator = float(np.linalg.norm(u) * np.linalg.norm(v) * np.linalg.norm(w))
        normalized = volume / denominator if denominator else 0.0
        resolution = max(poses[p.body].resolution(p) for p in branch.points)
        shortest = min(np.linalg.norm(r) for r in (u, v, w))
        reliable = abs(normalized) > 1e-12 and abs(normalized) * shortest > resolution
        sign = int(np.sign(normalized)) if reliable else 0
        reports.append({"id": branch.id, "expected_sign": branch.sign, "sign": sign,
                        "triple_product_m3": volume, "normalized": normalized})
    return reports


def reach_violations(model: Model, frame: Frame):
    """Necessary upper bounds only. Each body's ball is centred at its first joint."""
    balls = {"world": (np.zeros(3), 0.0)}
    for joint in model.tree:
        center, radius = balls[joint.parent]
        if joint.parent == "world":
            center = joint.origin
        else:
            radius += np.linalg.norm(joint.origin)
        if joint.type == "P":
            radius += abs(frame.given[joint.id]) if joint.id in frame.given else max(map(abs, joint.limits))
        balls[joint.child] = (center, radius)

    def ball(point: Point):
        center, radius = balls[point.body]
        if point.body == "world":
            return point.offset, 0.0
        return center, radius + np.linalg.norm(point.offset)

    def beyond(distance, bound):
        return distance > bound * (1 + 1e-10) + model.options.tolerance_m

    failed = []
    for target in frame.targets:
        if target.position is not None:
            center, radius = ball(target.point)
            if beyond(np.linalg.norm(target.position - center), radius):
                failed.append({"source": "target", "id": target.id})
    for closure in model.constraints:
        a, ra = ball(closure.a)
        b, rb = ball(closure.b)
        distance = np.linalg.norm(a - b)
        length = closure.length or 0.0
        if beyond(distance, ra + rb + length) or beyond(length, ra + rb + distance):
            failed.append({"source": "closure", "id": closure.id})
    return failed

