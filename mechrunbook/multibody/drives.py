"""Bidirectional, constant-efficiency drive screening at sampled operating points."""
from decimal import Context, Decimal, localcontext
from math import pi


def _values(obj):
    return {k: Decimal(str(v)) for k, v in obj.items() if type(v) in (int, float)}


def _input(torque, speed, acceleration, eta):
    flow = speed if speed else acceleration
    return torque*eta if torque*flow < 0 else torque/eta


def _sample(t, axis, candidate):
    ratio = candidate["ratio"]
    p = candidate["lead_m_per_rev"]/Decimal(str(2*pi)) if "lead_m_per_rev" in candidate else 1
    screw_eta = candidate.get("screw_efficiency", 1)
    screw_j = candidate.get("screw_inertia_kg_m2", 0)
    rotor = candidate["motor_inertia_kg_m2"]
    gear_j = candidate["gear_input_inertia_kg_m2"]
    eta = candidate["efficiency"]
    u, a = axis["speed"]/p, axis["acceleration"]/p
    ideal = axis["effort"]*p
    screw = _input(ideal, u, a, screw_eta)
    output = screw + screw_j*a
    geared = _input(output, u, a, eta)
    motor = geared/ratio + (rotor + gear_j)*a*ratio
    # A separate zero-speed case at the same pose. No self-locking credit.
    hold = axis["hold"]*p/screw_eta
    reflected = (axis["apparent_inertia"]*p*p + screw_j)/ratio**2 + gear_j
    loss = ((screw-ideal) + (geared-output))*u
    rate = (screw_j+(rotor + gear_j)*ratio**2)*a*u
    return dict(time_s=t, reducer_Nm=output, reducer_hold_Nm=hold, reducer_rad_s=u,
                motor_Nm=motor, motor_hold_Nm=hold/(eta*ratio), motor_rad_s=u*ratio,
                reflected_inertia_kg_m2=reflected, inertia_ratio=reflected/rotor,
                transmission_loss_W=loss, shaft_kinetic_rate_W=rate,
                motor_power_W=motor*u*ratio, joint_power_W=ideal*u)


def _rms(history, key):
    integral = sum((b["time_s"]-a["time_s"])*(a[key]**2+b[key]**2)/2
                   for a, b in zip(history, history[1:]))
    return (integral/(history[-1]["time_s"]-history[0]["time_s"])).sqrt()


def _evaluate(frames, joint, candidate):
    # Keep the scalar transmission and RMS arithmetic in decimal until the
    # reported value is rounded once. Ratings are then compared without slack.
    parameters = _values(candidate)
    rows = [_sample(Decimal(str(frame["time_s"])), _values(frame["axes"][joint]), parameters)
            for frame in frames]
    checks = {}
    for part in ("motor", "reducer"):
        for metric, limit in sorted(candidate[part].items()):
            if metric == "continuous_Nm":
                demand = float(_rms(rows, part+"_Nm"))
                time = None
            else:
                quantity = {"hold_Nm": part+"_hold_Nm", "peak_Nm": part+"_Nm",
                            "max_rad_s": part+"_rad_s", "max_inertia_ratio": "inertia_ratio"}
                key = quantity[metric]
                worst = max(rows, key=lambda row: abs(row[key]))
                demand, time = float(abs(worst[key])), float(worst["time_s"])
            checks[part+"."+metric] = dict(actual=demand, limit=limit, time_s=time,
                                             passed=demand <= limit, deficit=max(0., demand-limit))
    failed = [key for key, check in checks.items() if not check["passed"]]
    utilization = max((c["actual"]/c["limit"] for c in checks.values() if c["limit"]), default=0.)
    if any(c["actual"] and not c["limit"] for c in checks.values()):
        utilization = None
    history = [{k: float(v) for k, v in row.items()} for row in rows]
    return dict(id=candidate["id"], ratio=candidate["ratio"], history=history, checks=checks,
                failed=failed, passed=not failed, max_utilization=utilization)


def select(axes, frames):
    """Preserve every rejected alternative and the rating shortfalls for redesign."""
    result = {}
    for name, axis in sorted(axes.items()):
        if not axis["candidates"]:
            continue
        with localcontext(Context(prec=50)):
            candidates = [_evaluate(frames, name, c)
                          for c in sorted(axis["candidates"], key=lambda item: item["id"])]
        viable = [c for c in candidates if c["passed"]]
        chosen = min(viable, key=lambda c: (c["max_utilization"], c["id"])) if viable else None
        result[name] = dict(selected=chosen["id"] if chosen else None, candidates=candidates)
    return result
