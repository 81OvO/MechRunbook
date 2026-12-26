"""Validate the complete spatial request before accepting any numerical result."""

from collections import deque
from dataclasses import asdict, dataclass
from fractions import Fraction
from math import isfinite

import numpy as np


UNITS = {"length": "m", "angle": "rad", "time": "s"}
BUDGET = {"poses": 100000, "attempts": 30000, "attempt_coordinates": 250000,
          "observations": 100000, "iteration_slots": 2000000}


@dataclass(frozen=True)
class Options:
    length_scale_m: float = 1.0
    tolerance_m: float = 1e-9
    tolerance_rad: float = 1e-9
    rank_tolerance: float = 1e-8
    singular_margin: float = 1e-5
    max_iterations: int = 80


@dataclass(frozen=True)
class Joint:
    id: str
    parent: str
    child: str
    type: str
    origin: np.ndarray
    rotation: np.ndarray
    axis: np.ndarray | None
    limits: tuple[float, float] | None
    max_step: float | None
    max_speed: float | None


@dataclass(frozen=True)
class Point:
    body: str
    offset: np.ndarray


@dataclass(frozen=True)
class Closure:
    id: str
    a: Point
    b: Point
    length: float | None


@dataclass(frozen=True)
class Branch:
    id: str
    points: tuple[Point, Point, Point, Point]
    sign: int


@dataclass(frozen=True)
class Target:
    id: str
    point: Point
    position: np.ndarray | None
    rotation: np.ndarray | None


@dataclass(frozen=True)
class Monitor:
    id: str
    type: str
    point: Point
    expected_rank: int


@dataclass(frozen=True)
class Frame:
    time: float
    given: dict[str, float]
    targets: list[Target]
    expected_passive_rank: int
    expected_task_rank: int


@dataclass(frozen=True)
class Model:
    tree: list[Joint]
    moving: dict[str, Joint]
    constraints: list[Closure]
    expected_closure_rank: int
    branches: list[Branch]
    monitors: list[Monitor]
    frames: list[Frame]
    seeds: list[np.ndarray]
    allow_redundancy: bool
    options: Options
    budget: dict[str, int]


def _fields(obj, required, optional=()):
    if type(obj) is not dict or any(type(k) is not str for k in obj):
        raise ValueError("spatial input requires objects with string keys")
    missing = set(required).difference(obj)
    extra = set(obj).difference(required, optional)
    if missing or extra:
        raise ValueError(f"spatial fields missing {sorted(missing)}, unexpected {sorted(extra)}")


def _list(values, name, maximum, minimum=0):
    if type(values) is not list or not minimum <= len(values) <= maximum:
        raise ValueError(f"{name} requires an array of length {minimum}..{maximum}")
    return values


def _number(value, name, low=-1e6, high=1e6):
    if type(value) not in (int, float) or not low <= value <= high or not isfinite(value):
        raise ValueError(f"{name} must be a finite number in [{low}, {high}]")
    if 0 < abs(value) < 1e-100:
        raise ValueError(f"{name} too small to resolve")
    return float(value)


def _integer(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer in [{low}, {high}]")
    return value


def _id(value):
    if (type(value) is not str or not value or len(value) > 128
            or not value.isprintable() or value != value.strip()):
        raise ValueError("expected a printable identifier without surrounding whitespace")
    return value


def _unique(items, name):
    if len({x.id for x in items}) != len(items):
        raise ValueError(f"duplicate {name} id")
    return items


def _vector(values, name):
    return np.array([_number(x, name) for x in _list(values, name, 3, 3)])


def _rotation(values):
    matrix = np.array([_vector(row, "rotation") for row in _list(values, "rotation", 3, 3)])
    if (np.linalg.norm(matrix.T @ matrix - np.eye(3)) > 1e-10
            or abs(np.linalg.det(matrix) - 1) > 1e-10):
        raise ValueError("rotation must be a right-handed orthonormal matrix")
    u, _, vt = np.linalg.svd(matrix)
    return u @ vt


def _options(raw):
    defaults = asdict(Options())
    _fields(raw, (), defaults)
    values = defaults | raw
    rank_tolerance = _number(values["rank_tolerance"], "rank_tolerance", 1e-12, 1e-3)
    return Options(
        _number(values["length_scale_m"], "length_scale_m", 1e-6, 1e6),
        _number(values["tolerance_m"], "tolerance_m", 1e-12, 1e-3),
        _number(values["tolerance_rad"], "tolerance_rad", 1e-12, 1e-3),
        rank_tolerance,
        _number(values["singular_margin"], "singular_margin", rank_tolerance, 1.0),
        _integer(values["max_iterations"], "max_iterations", 1, 500),
    )


def _joint(raw):
    base = {"id", "parent", "child", "type", "origin_m"}
    _fields(raw, base, ("rotation", "axis", "limits", "max_step", "max_speed"))
    kind = raw["type"]
    if kind not in ("R", "P", "fixed"):
        raise ValueError("joint type must be R, P or fixed")
    axis = limits = step = speed = None
    if kind == "fixed":
        _fields(raw, base, ("rotation",))
    else:
        _fields(raw, base | {"axis", "limits"}, ("rotation", "max_step", "max_speed"))
        axis = _vector(raw["axis"], "axis")
        length = np.linalg.norm(axis)
        if abs(length - 1.0) > 1e-10:
            raise ValueError("axis must be a unit vector")
        axis /= length
        limits = tuple(_number(x, "joint limit") for x in _list(raw["limits"], "limits", 2, 2))
        if limits[0] >= limits[1]:
            raise ValueError("joint limits must increase strictly")
        if "max_step" in raw:
            step = _number(raw["max_step"], "max_step", 1e-12, 1e12)
        if "max_speed" in raw:
            speed = _number(raw["max_speed"], "max_speed", 1e-12, 1e12)
    return Joint(_id(raw["id"]), _id(raw["parent"]), _id(raw["child"]), kind,
                 _vector(raw["origin_m"], "origin_m"),
                 _rotation(raw["rotation"]) if "rotation" in raw else np.eye(3),
                 axis, limits, step, speed)


def _tree(joints):
    children = {}
    bodies = {"world"}
    for joint in joints:
        if joint.child in bodies:
            raise ValueError("every non-world body must have exactly one incoming joint")
        bodies.add(joint.child)
        children.setdefault(joint.parent, []).append(joint)
    ordered = []
    queue = deque(["world"])
    while queue:
        for child in children.get(queue.popleft(), []):
            ordered.append(child)
            queue.append(child.child)
    if len(ordered) != len(joints):
        raise ValueError("joint graph must be a tree rooted at world")
    return ordered, bodies


def _point(raw, bodies):
    _fields(raw, ("body", "point_m"))
    if _id(raw["body"]) not in bodies:
        raise ValueError("unknown point body")
    return Point(raw["body"], _vector(raw["point_m"], "point_m"))


def _closure(raw, bodies):
    base = {"id", "type", "a", "b"}
    _fields(raw, base, ("length_m",))
    if raw["type"] == "coincident":
        _fields(raw, base)
        length = None
    elif raw["type"] == "distance":
        _fields(raw, base | {"length_m"})
        length = _number(raw["length_m"], "length_m", 1e-12, 1e6)
    else:
        raise ValueError("closure must be distance or coincident")
    a, b = _point(raw["a"], bodies), _point(raw["b"], bodies)
    if a.body == b.body:
        raise ValueError("closure must connect distinct bodies")
    return Closure(_id(raw["id"]), a, b, length)


def _branch(raw, bodies):
    _fields(raw, ("id", "a", "b", "c", "d", "sign"))
    if type(raw["sign"]) is not int or raw["sign"] not in (-1, 1):
        raise ValueError("branch sign must be -1 or +1")
    return Branch(_id(raw["id"]), tuple(_point(raw[k], bodies) for k in "abcd"), raw["sign"])


def _target(raw, bodies):
    _fields(raw, ("id", "body"), ("point_m", "position_m", "rotation"))
    if "position_m" not in raw and ("rotation" not in raw or "point_m" in raw):
        raise ValueError("target requires position_m and/or rotation, point_m requires position_m")
    point = _point({"body": raw["body"], "point_m": raw.get("point_m", [0, 0, 0])}, bodies)
    if point.body == "world":
        raise ValueError("target must reference a non-world body")
    position = _vector(raw["position_m"], "position_m") if "position_m" in raw else None
    rotation = _rotation(raw["rotation"]) if "rotation" in raw else None
    return Target(_id(raw["id"]), point, position, rotation)


def _monitor(raw, bodies):
    _fields(raw, ("id", "body", "type", "expected_rank"), ("point_m",))
    kind = raw["type"]
    if kind not in ("position", "orientation", "pose"):
        raise ValueError("monitor type must be position, orientation or pose")
    if kind == "orientation" and "point_m" in raw:
        raise ValueError("orientation monitor cannot use point_m")
    point = _point({"body": raw["body"], "point_m": raw.get("point_m", [0, 0, 0])}, bodies)
    if point.body == "world":
        raise ValueError("monitor must reference a non-world body")
    rank = _integer(raw["expected_rank"], "expected_rank", 1, 6 if kind == "pose" else 3)
    return Monitor(_id(raw["id"]), kind, point, rank)


def _coordinates(raw, moving, *, seed=False):
    _fields(raw, (), moving)
    values = {k: _number(v, k) for k, v in raw.items()}
    for key, value in values.items():
        lo, hi = moving[key].limits
        if seed and not lo <= value <= hi:
            raise ValueError(f"seed for {key} violates joint limits")
    return values


def _frame(raw, moving, bodies, closure_rank):
    _fields(raw, ("time_s",), ("given", "targets", "expected_passive_rank", "expected_task_rank"))
    time = _number(raw["time_s"], "time_s", -1e12, 1e12)
    given = _coordinates(raw.get("given", {}), moving)
    targets = _unique([_target(x, bodies) for x in _list(raw.get("targets", []), "targets", 128)], "target")
    passive_max = min(closure_rank, len(moving) - len(given))
    passive = _integer(raw.get("expected_passive_rank", passive_max), "expected_passive_rank", 0, passive_max)
    target_rows = 3 * sum((x.position is not None) + (x.rotation is not None) for x in targets)
    task_max = min(target_rows, len(moving) - len(given) - passive)
    task = _integer(raw.get("expected_task_rank", task_max), "expected_task_rank", 0, task_max)
    return Frame(time, given, targets, passive, task)


def _budget(frames, tree, moving, options, starts, closures, observations):
    # Bound the cumulative report and repeated starts before allocating per-frame
    # matrices. With all coordinates given, all starts reduce to one evaluation.
    counts = {"poses": len(frames) * (len(tree) + 1), "attempts": 0,
              "attempt_coordinates": 0, "observations": observations * len(frames),
              "iteration_slots": 0}
    for i, frame in enumerate(frames):
        if type(frame) is not dict or type(frame.get("given", {})) is not dict:
            raise ValueError("each frame and each given map must be objects")
        targets = len(_list(frame.get("targets", []), "targets", 128))
        free = len(frame.get("given", {})) < len(moving)
        attempts = starts + int(i > 0) if free else 1
        counts["attempts"] += attempts
        counts["attempt_coordinates"] += attempts * len(moving)
        counts["observations"] += targets
        if free and (closures or targets):
            counts["iteration_slots"] += attempts * options.max_iterations
    for key, count in counts.items():
        if count > BUDGET[key]:
            raise ValueError(f"spatial budget {key} requires {count}, maximum {BUDGET[key]}")
    return counts


def parse(request):
    _fields(request, ("schema", "units", "joints", "frames"),
            ("options", "constraints", "branches", "monitors", "expected_closure_rank",
             "allow_redundancy", "seed", "seeds"))
    _integer(request["schema"], "schema", 1, 1)
    _fields(request["units"], UNITS)
    if request["units"] != UNITS:
        raise ValueError("spatial units must be m, rad and s")
    options = _options(request.get("options", {}))
    joints = _unique([_joint(x) for x in _list(request["joints"], "joints", 512, 1)], "joint")
    tree, bodies = _tree(joints)
    moving = {j.id: j for j in joints if j.type != "fixed"}
    if len(moving) > 128:
        raise ValueError("at most 128 moving joints")
    constraints = _unique([_closure(x, bodies) for x in
                           _list(request.get("constraints", []), "constraints", 128)], "constraint")
    rows = sum(3 if c.length is None else 1 for c in constraints)
    closure_rank = _integer(request.get("expected_closure_rank", rows), "expected_closure_rank", 0, rows)
    branches = _unique([_branch(x, bodies) for x in
                        _list(request.get("branches", []), "branches", 64)], "branch")
    monitors = _unique([_monitor(x, bodies) for x in
                        _list(request.get("monitors", []), "monitors", 64)], "monitor")
    raw_frames = _list(request["frames"], "frames", 10000, 1)
    alternates = _list(request.get("seeds", []), "seeds", 16)
    budget = _budget(raw_frames, tree, moving, options, len(alternates) + 1,
                     len(constraints), len(constraints) + len(monitors) + len(branches))
    frames = [_frame(x, moving, bodies, closure_rank) for x in raw_frames]
    if any(Fraction(str(b.time)) - Fraction(str(a.time)) < Fraction(1, 10**12)
           for a, b in zip(frames, frames[1:])):
        raise ValueError("time_s must increase by at least 1e-12 s")
    base = {k: (j.limits[0] + j.limits[1]) / 2 for k, j in moving.items()}
    base.update(_coordinates(request.get("seed", {}), moving, seed=True))
    seeds = [np.array(list(base.values()), dtype=float)]
    for raw in alternates:
        alternate = base | _coordinates(raw, moving, seed=True)
        seeds.append(np.array(list(alternate.values()), dtype=float))
    redundant = request.get("allow_redundancy", False)
    if type(redundant) is not bool:
        raise ValueError("allow_redundancy must be boolean")
    return Model(tree, moving, constraints, closure_rank, branches, monitors,
                 frames, seeds, redundant, options, budget)

