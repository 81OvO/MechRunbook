"""Newton–Euler inverse dynamics, constrained effort and two-sided interface loads."""
import numpy as np

from .motion import Unresolved


def _shift(wrench, arm):
    """Moment about a new reference, with arm from new to old reference."""
    return np.concatenate((wrench[:3], wrench[3:] + np.cross(arm, wrench[:3])))


def _external(loads, bodies, index, speed):
    applied = {key: np.zeros(6) for key in bodies}
    display = []
    power = 0.
    for load in loads:
        name = load["body"]
        body = bodies[name]
        arm = body.rotation @ load["point_body_m"]
        rotation = body.rotation if load["frame"] == "body" else np.eye(3)
        force, couple = (rotation @ (v[index] if isinstance(v[0], list) else v)
                         for v in (load["force_N"], load["moment_Nm"]))
        applied[name] += _shift(np.concatenate((force, couple)), arm)
        power += force @ (body.jacobian(arm) @ speed) + couple @ body.omega
        display.append(dict(id=load["id"], body=name, frame="world",
                            point_m=(body.origin+arm).tolist(), force_N=force.tolist(),
                            moment_Nm=couple.tolist()))
    return applied, display, float(power)


def _demand(req, bodies, index, speed, accel, mapping):
    external, display, external_power = _external(req["external"], bodies, index, speed)
    gravity = np.asarray(req["gravity_m_s2"], float)
    required = np.zeros((len(speed), 2))  # dynamic and hypothetical static hold
    inertia = np.zeros(mapping.shape[1])
    kinetic_rate = potential_rate = 0.
    wrenches, history = {}, {}
    # A JSON object's field order must not affect accumulated floating point loads.
    for name in sorted(req["bodies"]):
        spec = req["bodies"][name]
        body = bodies[name]
        mass = spec["mass_kg"]
        arm = body.rotation @ spec["com_m"]
        tensor = body.rotation @ spec["inertia_kg_m2"] @ body.rotation.T
        linear = body.jacobian(arm)
        v = linear @ speed
        a = linear @ accel + body.bias(arm)
        omega = body.omega
        alpha = body.angular @ accel + body.alpha
        torque = tensor @ alpha + np.cross(omega, tensor @ omega)
        # Use the COM for dynamics and the body origin for combining interface loads.
        dynamic = _shift(np.concatenate((mass*(a-gravity), torque)), arm) - external[name]
        holding = _shift(np.concatenate((-mass*gravity, np.zeros(3))), arm) - external[name]
        wrenches[name] = dynamic
        pair = np.column_stack((dynamic, holding))
        required += body.linear.T @ pair[:3] + body.angular.T @ pair[3:]
        # Diagonal of the reduced mass matrix. Other independent coordinates are locked.
        lv, av = linear @ mapping, body.angular @ mapping
        inertia += np.sum(mass*lv*lv + av*(tensor @ av), axis=0)
        kinetic_rate += mass*v @ a + omega @ (tensor @ alpha)
        potential_rate -= mass*gravity @ v
        history[name] = dict(com_world_m=(body.origin+arm).tolist(), velocity_m_s=v.tolist(),
                             acceleration_m_s2=a.tolist(), omega_rad_s=omega.tolist(),
                             alpha_rad_s2=alpha.tolist(), inertia_world_kg_m2=tensor.tolist(),
                             inertial_moment_com_Nm=torque.tolist(),
                             kinetic_J=float((mass*v @ v + omega @ (tensor @ omega))/2),
                             potential_J=float(-mass*gravity @ (body.origin+arm)))
    powers = dict(kinetic_rate_W=float(kinetic_rate), potential_rate_W=float(potential_rate),
                  external_W=external_power)
    return wrenches, required, inertia, history, display, powers


def _friction(spec, speed, acceleration):
    # At a stop take the incipient direction; fully stationary joints get no friction credit.
    direction = speed if speed else acceleration
    sign = np.sign(direction)
    return spec["coulomb"]*sign + spec["viscous"]*speed


def _actuation(req, joints, columns, passive, speed, accel, c, required, inertia):
    friction = np.array([_friction(req["axes"][key], speed[i], accel[i])
                         for key, i in columns.items()])
    required[:, 0] += friction
    # The passive generalized balance fixes the Lagrange multipliers.
    multipliers = np.zeros((len(c), 2))
    if passive:
        multipliers = np.linalg.solve(c[:, passive].T, required[passive])
    drive = required - c.T @ multipliers
    drive[passive] = 0.
    reduced = iter(inertia)
    axes = {}
    for j in joints:
        if j["type"] == "fixed":
            continue
        name = j["id"]
        i = columns[name]
        active = i not in passive
        effort, travel, mass = ("N*m", "rad", "kg*m^2") if j["type"] == "R" else ("N", "m", "kg")
        units = dict(effort=effort, hold=effort, friction=effort, speed=travel+"/s",
                     acceleration=travel+"/s^2", apparent_inertia=mass)
        axes[name] = dict(active=active, effort=float(drive[i, 0]), hold=float(drive[i, 1]),
                          friction=float(friction[i]), speed=float(speed[i]),
                          acceleration=float(accel[i]), units=units,
                          apparent_inertia=float(next(reduced)) if active else None)
    return axes, multipliers, float(drive[:, 0] @ speed), float(friction @ speed)


def _loads(req, joints, bodies, links, wrenches, multipliers, time, digest):
    """Recover joint reactions in a postorder pass, starting with closure forces."""
    pending = {key: value.copy() for key, value in wrenches.items()}
    records, closures = [], {}

    def add(key, name, point, wrench):
        records.append(dict(time_s=time, interface=key, body=name, frame="world",
                            point_m=point.tolist(), force_N=wrench[:3].tolist(),
                            moment_Nm=wrench[3:].tolist(), input_sha256=digest,
                            units=dict(time="s", point="m", force="N", moment="N*m")))

    for c, link in zip(req["motion"].get("constraints", []), links):
        pair = multipliers[link.rows]
        dynamic, hold = (link.directions.T @ pair).T
        item = dict(force_on_a_N=dynamic.tolist(), hold_force_on_a_N=hold.tolist())
        if link.length:
            item.update(tension_N=float(-pair[0, 0]), hold_tension_N=float(-pair[0, 1]))
        closures[link.key] = item
        for end, arm, force in (("a", link.arm_a, dynamic), ("b", link.arm_b, -dynamic)):
            name = c[end]["body"]
            wrench = np.concatenate((force, np.zeros(3)))
            add(link.key, name, bodies[name].origin+arm, wrench)
            if name != "world":
                pending[name] -= _shift(wrench, arm)
    for j in reversed(joints):
        key, child, parent = j["id"], j["child"], j["parent"]
        point = bodies[child].origin
        wrench = pending[child]
        add(key, child, point, wrench)
        add(key, parent, point, -wrench)
        if parent != "world":
            pending[parent] += _shift(wrench, point-bodies[parent].origin)
    return records, closures


def _audit(joints, bodies, axes, wrenches, records, powers):
    """Check exported records against body demands, joint projections and energy rate."""
    totals = {k: np.zeros(6) for k in bodies}
    by_child = {j["child"]: j for j in joints}
    errors = {}
    worst = 0.

    def check(name, actual, target):
        nonlocal worst
        err = float(np.max(np.abs(actual-target)))
        errors[name] = max(errors.get(name, 0.), err)
        scale = max(float(np.max(np.abs(target))), float(np.max(np.abs(actual))))
        worst = max(worst, err/(1e-7 + 1e-8*scale))

    for row in records:
        name = row["body"]
        body = bodies[name]
        wrench = np.asarray(row["force_N"] + row["moment_Nm"])
        totals[name] += _shift(wrench, row["point_m"]-body.origin)
        j = by_child.get(name)
        if j and j["id"] == row["interface"] and j["type"] != "fixed":
            axis = axes[j["id"]]
            force = j["type"] == "P"
            actual = body.axis @ (wrench[:3] if force else wrench[3:])
            check("axis_force_N" if force else "axis_moment_Nm", actual,
                  axis["effort"]-axis["friction"])
    ground = np.zeros(6)
    for name, required in wrenches.items():
        check("body_force_N", totals[name][:3], required[:3])
        check("body_moment_Nm", totals[name][3:], required[3:])
        ground -= _shift(required, bodies[name].origin)
    check("ground_force_N", totals["world"][:3], ground[:3])
    check("ground_moment_Nm", totals["world"][3:], ground[3:])
    check("power_W", powers["drive_W"] + powers["external_W"] - powers["friction_W"],
          powers["kinetic_rate_W"] + powers["potential_rate_W"])
    return dict(passed=worst <= 1., max_tolerance_fraction=worst, errors=errors, powers=powers)


def equilibrium(req, joints, index, columns, passive, state, digest):
    bodies, links, c, mapping, speed, accel, report = state
    time = req["motion"]["frames"][index]["time_s"]
    wrenches, required, inertia, history, display, powers = _demand(
        req, bodies, index, speed, accel, mapping)
    if np.any(inertia <= 0):
        raise Unresolved("invalid_reduced_inertia")
    axes, multipliers, drive, friction = _actuation(
        req, joints, columns, passive, speed, accel, c, required, inertia)
    powers.update(drive_W=drive, friction_W=friction)
    records, closures = _loads(req, joints, bodies, links, wrenches, multipliers, time, digest)
    audit = _audit(joints, bodies, axes, wrenches, records, powers)
    return dict(time_s=time, axes=axes, bodies=history, external=display,
                closure_check=report, closures=closures, balance=audit), records
