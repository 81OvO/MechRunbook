"""Event-split RK4 in SI units, for a single approach, compression and release."""
from math import pi, sqrt


def properties(req):
    beam = req["beam"]
    length, width, depth = [beam[k+"_mm"]/1000 for k in ("length", "width", "thickness")]
    inertia = width*depth**3/12
    k = 3*beam["E_MPa"]*1e6*inertia/length**3
    return k, 6*length/(width*depth**2)/1e6


def _advance(x, v, dt, acceleration):
    """One smooth-phase step and the integral of v² using the same RK stages."""
    a1 = acceleration(x, v)
    v2 = v+dt*a1/2
    a2 = acceleration(x+dt*v/2, v2)
    v3 = v+dt*a2/2
    a3 = acceleration(x+dt*v2/2, v3)
    v4 = v+dt*a3
    a4 = acceleration(x+dt*v3, v4)
    return (x+dt*(v+2*v2+2*v3+v4)/6, v+dt*(a1+2*a2+2*a3+a4)/6,
            dt*(v*v + 2*v2*v2 + 2*v3*v3 + v4*v4)/6)


def _root(x, v, dt, acceleration, fn):
    """An event function positive on the starting side has crossed zero."""
    lo, hi = 0., dt
    for _ in range(48):
        mid = (lo+hi)/2
        xp, vp, _ = _advance(x, v, mid, acceleration)
        if fn(xp, vp) > 0:
            lo = mid
        else:
            hi = mid
    return hi


def _distance(a, b):
    return abs(a-b)/max(1e-15, abs(a), abs(b))


def integrate(req, h, horizon, *, record=False):
    mass, speed, gap = req["mass_kg"], req["speed_mm_s"]/1000, req["gap_mm"]/1000
    load, viscous, damping = req["drive_N"], req["viscous_Ns_m"], req["damper_Ns_m"]
    slide = req["normal_N"]*req["mu_k"]
    static = req["normal_N"]*req["mu_s"]
    k, stress_per_N = properties(req)
    initial = mass*speed**2/2
    t, x, v = 0., -gap, speed
    phase = "approach" if gap else "compression"
    events = dict(contact_s=None if gap else 0., impact_mm_s=None if gap else speed*1000,
                  peak_compression_s=None, separation_s=None, contact_duration_s=None)
    peaks = dict(compression_mm=0., spring_N=0., reaction_N=0., stress_MPa=0.,
                 acceleration_m_s2=0., rebound_mm_s=None)
    residual_max = dry_loss = viscous_loss = damper_loss = 0.
    history = []
    stride = max(1, int(horizon/h/4000))
    steps = 0

    def observe(time, pos, vel, keep):
        force = k*max(0., pos)
        dash = damping*max(0., vel) if phase == "compression" else 0.
        friction = slide if phase == "rebound" else -slide
        acceleration = (load+friction-viscous*vel-force-dash)/mass
        for name, value in (("compression_mm", max(0., pos)*1000), ("spring_N", force),
                            ("reaction_N", force+dash), ("stress_MPa", force*stress_per_N),
                            ("acceleration_m_s2", abs(acceleration))):
            peaks[name] = max(value, peaks[name])
        if record and keep:
            history.append(dict(t_s=time, phase=phase, x_mm=(pos+gap)*1000, velocity_mm_s=vel*1000,
                                acceleration_m_s2=acceleration, compression_mm=max(0., pos)*1000,
                                dry_friction_N=friction, viscous_N=-viscous*vel, spring_N=force,
                                damper_N=dash, reaction_N=force+dash, stress_MPa=force*stress_per_N))

    def balance():
        kinetic = mass*v*v/2
        elastic = k*max(x, 0.)**2/2
        work = load*(x+gap)
        residual = initial + work - kinetic - elastic - dry_loss - viscous_loss - damper_loss
        return kinetic, elastic, work, residual, abs(residual)/(initial+abs(work))

    observe(t, x, v, True)
    ending = "HORIZON"
    while t < horizon and steps < 250000:
        dt = min(h, horizon-t)
        pressing = phase == "compression"
        leaving = phase == "rebound"
        spring = 0. if phase == "approach" else k
        drag = viscous + (damping if pressing else 0.)
        net = load + (slide if leaving else -slide)

        def acceleration(pos, vel):
            return (net - spring*pos - drag*vel)/mass

        xp, vp, integral = _advance(x, v, dt, acceleration)
        # Truncate at the first turning point before searching for a position
        # crossing. This catches touch-and-return inside one nominal step.
        event = None
        direction = -1 if leaving else 1
        if direction*vp <= 0:
            dt = _root(x, v, dt, acceleration, lambda p, u: direction*u)
            xp, vp, integral = _advance(x, v, dt, acceleration)
            vp = 0.
            event = "turn"
        if not pressing and direction*xp >= 0:
            dt = _root(x, v, dt, acceleration, lambda p, u: -direction*p)
            xp, vp, integral = _advance(x, v, dt, acceleration)
            xp = 0.
            event = "edge"

        # Locate possible internal extrema of reaction and acceleration. These
        # are not necessarily reached at maximum beam deflection.
        if spring:
            for rate in (lambda p,u: spring*u + (damping if pressing else 0.)*acceleration(p,u),
                         lambda p,u: -spring*u - drag*acceleration(p,u)):
                left, right = rate(x, v), rate(xp, vp)
                if left*right < 0:
                    offset = _root(x, v, dt, acceleration, lambda p,u: left*rate(p,u))
                    xm, vm, _ = _advance(x, v, offset, acceleration)
                    observe(t+offset, xm, vm, True)

        dry_loss += slide*abs(xp-x)
        viscous_loss += viscous*integral
        damper_loss += damping*integral if pressing else 0.
        t, x, v = t+dt, xp, vp
        steps += 1
        residual_max = max(residual_max, balance()[-1])
        observe(t, x, v, event or t >= horizon or steps % stride == 0)
        if event == "edge":
            if leaving:
                if v >= 0:
                    ending = "NO_RELEASE"
                    break
                events["separation_s"] = t
                events["contact_duration_s"] = t-events["contact_s"]
                peaks["rebound_mm_s"] = -1000*v
                ending = "SEPARATED"
                break
            if v <= 0:
                ending = "NO_CONTACT"
                break
            phase = "compression"
            events.update(contact_s=t, impact_mm_s=1000*v)
            observe(t, x, v, True)
        elif event == "turn":
            if phase == "approach":
                ending = "NO_CONTACT"
                break
            if leaving:
                ending = "NO_RELEASE"
                break
            events["peak_compression_s"] = t
            if k*x-load <= static:
                ending = "STUCK"
                break
            phase = "rebound"
            observe(t, x, v, True)

    events.update(ending=ending, end_s=t)
    if ending in ("NO_CONTACT", "NO_RELEASE", "STUCK") and v == 0:
        hold = k*max(x, 0.)-load
        events.update(hold_required_N=hold, static_capacity_N=static, can_hold=abs(hold) <= static)
        if record and abs(hold) <= static:
            history.append(dict(history[-1], phase="rest", dry_friction_N=hold, acceleration_m_s2=0.))
    kinetic, elastic, work, residual, relative = balance()
    energy = dict(initial_J=initial, drive_work_J=work, kinetic_J=kinetic, elastic_J=elastic,
                  friction_loss_J=dry_loss, viscous_loss_J=viscous_loss, damper_loss_J=damper_loss,
                  residual_J=residual, relative_residual=relative, max_relative_residual=residual_max)
    if record:
        history.sort(key=lambda item:item["t_s"])
    return dict(steps=steps, step_s=h, peaks=peaks, events=events, energy=energy,
                history=history, history_stride=stride)


def refinement(coarse, fine):
    diffs = {}
    for group, keys in (("peaks", fine["peaks"]), ("events", ("contact_s", "impact_mm_s",
                          "peak_compression_s", "separation_s", "contact_duration_s", "end_s"))):
        for key in keys:
            a, b = coarse[group][key], fine[group][key]
            if a is not None and b is not None:
                diffs[key] = _distance(a, b)
    return dict(same_event=coarse["events"]["ending"] == fine["events"]["ending"],
                relative_changes=diffs, maximum=max(diffs.values()))


def analytic_test(req, h):
    """Independent closed form for a second, lossless strike on this spring."""
    k, _ = properties(req)
    omega = sqrt(k/req["mass_kg"])
    velocity = req["speed_mm_s"]/1000
    half_period = pi/omega
    lossless = dict(req, drive_N=0., mu_k=0., mu_s=0., viscous_Ns_m=0., damper_Ns_m=0., gap_mm=0.)
    step = max(h, half_period/4096)
    sample = integrate(lossless, step, 1.1*half_period)
    expected = dict(compression_mm=1000*velocity/omega, reaction_N=k*velocity/omega,
                    rebound_mm_s=velocity*1000, contact_duration_s=half_period)
    actual = {k:sample["peaks"].get(k, sample["events"].get(k)) for k in expected}
    errors = {k:_distance(expected[k], v) for k, v in actual.items() if v is not None}
    return dict(step_s=step, expected=expected, simulated=actual, relative_errors=errors,
                complete=sample["events"]["ending"] == "SEPARATED", maximum=max(errors.values()))
