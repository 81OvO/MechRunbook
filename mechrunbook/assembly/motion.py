"""Tree kinematics with affine joint relations. Millimetres, degrees, column bases."""
from fractions import Fraction
from math import dist, fsum, hypot, radians, remainder, sin

from ..solid.spec import fields, identifier, require, scalar


def _vector(value):
    require(type(value) is list and len(value) == 3, "expected a three-vector")
    return [float(scalar(x)) for x in value]


def _add(u, v, factor=1):
    return [a + factor*b for a, b in zip(u, v)]


def _cross(u, v):
    x, y, z = u
    a, b, c = v
    return [y*c-z*b, z*a-x*c, x*b-y*a]


def _basis(value):
    require(type(value) is list and len(value) == 3, "basis must have three columns")
    x, y, z = map(_vector, value)
    require(all(abs(hypot(*col)-1) <= 1e-10 for col in (x, y, z))
            and abs(fsum(a*b for a, b in zip(x, y))) <= 1e-10 and dist(_cross(x, y), z) <= 1e-10,
            "expected a right-handed orthonormal basis")
    return [x, y, z]


def _oriented(columns, vector):
    return [fsum(a*b for a, b in zip(row, vector)) for row in zip(*columns)]


def _rotate(axis, vector, angle):
    # Rodrigues' formula. Use signed remainder to preserve small negative rotations.
    degrees = remainder(angle, 360)
    if degrees == 0:
        return vector
    if abs(degrees) == 90:
        sine, versine = degrees/90, 1
    elif abs(degrees) == 180:
        sine, versine = 0, 2
    else:
        theta = radians(degrees)
        sine, versine = sin(theta), 2*sin(theta/2)**2
    tangent = _cross(axis, vector)
    return _add(_add(vector, tangent, sine), _cross(axis, tangent), versine)


def _node(row):
    fields(row, {"id", "part", "parent"}, {"xyz", "basis", "joint"})
    parent = None if row["parent"] is None else identifier(row["parent"])
    node = dict(id=identifier(row["id"]), part=identifier(row["part"]), parent=parent,
                xyz=_vector(row.get("xyz", [0, 0, 0])),
                basis=_basis(row.get("basis", [[1, 0, 0], [0, 1, 0], [0, 0, 1]])))
    if "joint" in row:
        require(parent is not None, "root must be fixed")
        joint = row["joint"]
        fields(joint, {"type", "axis"}, {"limits", "pivot"})
        require(joint["type"] in ("slide", "turn"), "joint type must be slide or turn")
        axis = _vector(joint["axis"])
        length = hypot(*axis)
        require(length > 1e-10, "zero or near-zero joint axis")
        node["axis"] = [x/length for x in axis]
        if joint["type"] == "turn":
            node["pivot"] = _vector(joint.get("pivot", node["xyz"]))
        else:
            require("pivot" not in joint, "a slide has no rotation pivot")
        if "limits" in joint:
            limits = joint["limits"]
            require(type(limits) is list and len(limits) == 2 and scalar(limits[0]) < scalar(limits[1]),
                    "limits must be [lower, upper] with lower < upper")
            node["limits"] = limits
    return node


def _tree(nodes):
    require(type(nodes) is list and 1 <= len(nodes) <= 64, "expected 1 to 64 nodes")
    by_name = {}
    for i, row in enumerate(nodes):
        try:
            node = _node(row)
            require(node["id"] not in by_name, "duplicate node id")
            by_name[node["id"]] = node
        except (ValueError, ArithmeticError, TypeError) as exc:
            raise ValueError(f"nodes[{i}]: {exc}") from exc
    require(sum(n["parent"] is None for n in by_name.values()) == 1, "expected one fixed root")
    for name, node in by_name.items():
        require(node["parent"] is None or node["parent"] in by_name, f"{name}: unknown parent")
    order = {}
    while len(order) < len(by_name):
        ready = sorted(k for k, n in by_name.items()
                       if k not in order and (n["parent"] is None or n["parent"] in order))
        require(ready, "cycle in node tree")
        order.update((k, by_name[k]) for k in ready)
    return order


def _poses(order, q):
    poses = {}
    for name, node in order.items():
        origin, basis = node["xyz"], node["basis"]
        if name in q:
            axis, value = node["axis"], q[name]
            if "pivot" in node:
                pivot = node["pivot"]
                origin = _add(pivot, _rotate(axis, _add(origin, pivot, -1), value))
                basis = [_rotate(axis, col, value) for col in basis]
            else:
                origin = _add(origin, axis, value)
        if node["parent"] is not None:
            xyz, frame = poses[node["parent"]]
            origin = _add(xyz, _oriented(frame, origin))
            basis = [_oriented(frame, col) for col in basis]
        poses[name] = [origin, basis]
    return poses


def _fraction(value):
    try:
        return Fraction(str(scalar(value)))
    except OverflowError as exc:
        raise ValueError("numeric input overflow") from exc


def _subtract(target, source, factor):
    for key, value in source.items():
        result = target.get(key, 0) - factor*value
        if result:
            target[key] = result
        else:
            target.pop(key, None)


def _insert(system, left, right):
    """Incremental reduced form, including affine driver symbols on the right.

    Each row stores its implicit unit pivot separately. A dependent row
    returns its residual, including an empty dict for an exact duplicate.
    """
    for name, (terms, values) in system.items():
        if name in left:
            factor = left.pop(name)
            _subtract(left, terms, factor)
            _subtract(right, values, factor)
    if not left:
        return right
    pivot = min(left)
    scale = left.pop(pivot)
    left = {k: a/scale for k, a in left.items()}
    right = {k: a/scale for k, a in right.items()}
    for terms, values in system.values():
        if pivot in terms:
            factor = terms.pop(pivot)
            _subtract(terms, left, factor)
            _subtract(values, right, factor)
    system[pivot] = left, right
    return None


def _relations(relations, joints, issues):
    require(type(relations) is list and len(relations) <= 128, "expected up to 128 relations")
    system, redundant, conflicts = {}, [], []
    for i, row in enumerate(relations):
        try:
            fields(row, {"terms", "rhs"})
            terms = row["terms"]
            require(type(terms) is dict and terms.keys() <= joints.keys(), "unknown joint or invalid terms")
            coefficients = {k: _fraction(v) for k, v in terms.items()}
            coefficients = {k: v for k, v in coefficients.items() if v}
            require(coefficients, "expected at least one nonzero joint coefficient")
            rhs = _fraction(row["rhs"])
        except (ValueError, ArithmeticError, TypeError) as exc:
            raise ValueError(f"relations[{i}]: {exc}") from exc
        residual = _insert(system, coefficients, {"": rhs} if rhs else {})
        if residual is not None:
            if residual:
                conflicts.append(i)
                issues.append(dict(code="INCONSISTENT_RELATION", relation=i))
            else:
                redundant.append(i)
                issues.append(dict(code="REDUNDANT_RELATION", relation=i))
    return system, redundant, conflicts


def _drivers(drives, joints):
    require(type(drives) is dict and drives.keys() <= joints.keys(), "expected drives keyed by joint id")
    values, count = {}, None
    for key in sorted(drives):
        samples = drives[key]
        require(type(samples) is list and 1 <= len(samples) <= 128, f"{key}: expected 1 to 128 samples")
        require(count is None or count == len(samples), "drive sample counts must match")
        count = len(samples)
        values[key] = [_fraction(x) for x in samples]
    return values, count or 1


def _value(expression, commands, i):
    return sum((a*commands[key][i] for key, a in expression.items() if key),
               expression.get("", Fraction(0)))


def solve(nodes, relations, drives, expected_dof):
    """Report unconstrained mobility before drives and solve all requested frames.

    Empty frames mean that a unique consistent trajectory could not be obtained.
    Limit violations retain the commanded poses and always produce issues.
    """
    require(type(expected_dof) is int and expected_dof >= 0, "expected_dof must be a nonnegative integer")
    order = _tree(nodes)
    joints = {k: n for k, n in order.items() if "axis" in n}
    commands, count = _drivers(drives, joints)
    issues = []
    system, redundant, conflicts = _relations(relations, joints, issues)
    rank = len(system)
    dof = len(joints) - rank
    free = sorted(joints.keys() - system.keys())
    if dof != expected_dof:
        issues.append(dict(code="DOF_MISMATCH", expected=expected_dof, actual=dof))

    drive_conflict = False
    for key in commands:
        residual = _insert(system, {key: Fraction(1)}, {key: Fraction(1)})
        if residual is not None:
            issues.append(dict(code="OVERDRIVEN", driver=key))
            bad = [i for i in range(count) if _value(residual, commands, i)]
            if bad:
                drive_conflict = True
                issues.append(dict(code="DRIVE_CONFLICT", driver=key, frames=bad))
    remaining = len(joints) - len(system)
    if remaining:
        issues.append(dict(code="UNDERDRIVEN", remaining_dof=remaining,
                           free_joints=sorted(joints.keys() - system.keys())))

    frames = []
    if not (conflicts or drive_conflict or remaining):
        for i in range(count):
            q = {}
            for key, node in joints.items():
                exact = _value(system[key][1], commands, i)
                require(abs(exact) <= 10**7, f"frame {i}, {key}: solved magnitude exceeds 1e7")
                value = float(exact)
                require(value or not exact, f"frame {i}, {key}: solved coordinate underflow")
                q[key] = value
                if "limits" in node:
                    low, high = map(_fraction, node["limits"])
                    if not low <= exact <= high:
                        issues.append(dict(code="LIMIT", joint=key, frame=i, value=value,
                                           limits=node["limits"]))
            frames.append(dict(q=q, poses=_poses(order, q)))

    return dict(root=next(iter(order)), node_order=list(order), joint_order=list(joints),
                joint_units={k: "deg" if "pivot" in n else "mm" for k, n in joints.items()},
                unlimited=[k for k, n in joints.items() if "limits" not in n],
                rank=rank, augmented_rank=rank + int(bool(conflicts)), dof=dof, expected_dof=expected_dof,
                free_joints=free, redundant_relations=redundant, inconsistent_relations=conflicts,
                driven_rank=len(system), remaining_dof=remaining, frames=frames, issues=issues)
