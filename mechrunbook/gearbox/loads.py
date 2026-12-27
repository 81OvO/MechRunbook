"""Pitch-point forces and static support reactions in world axes, N and mm."""
from math import atan, cos, degrees, hypot, pi, radians, sin, sqrt, tan


def transmission(request):
    """Apply the losses as resisting couples on the driven shafts."""
    power = [request["power_kw"]]
    speed = [request["input_rpm"]]
    for (p, w), eta in zip(request["teeth"], request.get("efficiency", [.97, .97])):
        speed.append(-speed[-1] * p / w)
        power.append(power[-1] * eta)
    torque = [30000 * kw / (pi * rpm) for kw, rpm in zip(power, speed)]
    return dict(ratio=speed[0]/speed[-1], shaft_rpm=speed, shaft_torque_nm=torque,
                shaft_power_kw=power, loss_kw=power[0]-power[2])


def mesh(stage, torque, rpm, eta):
    p, w = stage["teeth"]
    beta = radians(stage["helix_deg"])
    alpha = atan(tan(radians(20)) / cos(beta))
    r, R = (d/2 for d in stage["pitch_diameter_mm"])
    mn, width = stage["normal_module_mm"], stage["width_mm"]
    hand = 1 if stage["hands"][0] == "right" else -1
    ft = 1000 * torque / r
    normal = [-abs(ft)*tan(alpha), -ft, hand*ft*tan(beta)]
    # At +X the pinion tooth trace has tangent [0, hand*tan(beta), 1].
    # The transverse force and thrust must be perpendicular to this tangent.
    path = sum(sqrt((x+mn)**2 - (x*cos(alpha))**2) for x in (r, R)) - (r+R)*sin(alpha)
    eps_t = path / (pi*mn*cos(alpha)/cos(beta))
    eps_b = width*sin(beta)/(pi*mn)
    row = dict(pinion_force_n=normal, wheel_force_n=[-f for f in normal],
               tangential_n=abs(ft), axial_n=abs(normal[2]), radial_n=-normal[0],
               transverse_pressure_deg=degrees(alpha), contact_ratio_transverse=eps_t,
               contact_ratio_overlap=eps_b, contact_ratio_total=eps_t+eps_b,
               pitch_speed_m_s=abs(2*pi*r*rpm)/60000, efficiency=eta,
               wheel_drag_nm=torque*w/p*(1-eta),
               root_proxy_mpa=abs(ft)/(.30*mn*width))
    return row


def _reaction(loads, supports, drive, journal):
    left, right = supports
    # Transfer each axial force from its pitch point to the shaft centreline.
    # The free couple -dx*Fz acts about Y and changes the X reactions.
    bx = -sum((z-left)*fx-x*fz for x,z,(fx,fy,fz) in loads)/(right-left)
    by = -sum((z-left)*fy for x,z,(fx,fy,fz) in loads)/(right-left)
    b = [bx, by, 0.]
    a = [-sum(f[i] for _,_,f in loads)-b[i] for i in range(3)]
    stations = [(0.,left,a), *loads, (0.,right,b)]
    residual = [sum(f[i] for _,_,f in stations) for i in range(3)]
    moments = [-sum((z-left)*fy for x,z,(fx,fy,fz) in stations),
               sum((z-left)*fx-x*fz for x,z,(fx,fy,fz) in stations),
               sum(x*f[1] for x,_,f in stations)+drive*1000]
    # Piecewise-linear moment diagrams. Test both sides of every point couple.
    peaks = []
    for i,(_,z,_) in enumerate(stations):
        for end in (i,i+1):
            mx = -sum((zo-z)*f[1] for _,zo,f in stations[:end])
            my = sum((zo-z)*f[0]-x*f[2] for x,zo,f in stations[:end])
            peaks.append(hypot(mx, my))
    bending = max(peaks)
    torsion = max(abs(x*f[1]) for x,_,f in loads)
    sigma = 32*bending/(pi*journal**3) + 4*sum(abs(f[2]) for _,_,f in loads)/(pi*journal**2)
    tau = 16*torsion/(pi*journal**3)
    return dict(support_z_mm=list(supports), left_n=a, right_n=b,
                left_radial_n=hypot(*a[:2]), right_radial_n=hypot(*b[:2]),
                external_and_drag_nm=drive, residual_n=residual, residual_nmm=moments,
                peak_bending_nmm=bending, peak_torsion_nmm=torsion,
                journal_vm_proxy_mpa=hypot(sigma, sqrt(3)*tau))


def analyse(plan, request):
    torque = plan["shaft_torque_nm"]
    eff = request.get("efficiency", [.97, .97])
    events = [[], [], []]
    moments = [torque[0], 0., -torque[2]]
    issues = []
    rows = []
    for i,s in enumerate(plan["stages"]):
        m = mesh(s, torque[i], plan["shaft_rpm"][i], eff[i])
        rows.append(m)
        moments[i+1] += m["wheel_drag_nm"]
        for j,side in enumerate(("pinion","wheel")):
            offset = (1-2*j)*s["pitch_diameter_mm"][j]/2
            events[i+j].append((offset, s["mid_z_mm"], m[side+"_force_n"]))
        if m["root_proxy_mpa"] > 150:
            issues.append(f"TOOTH_BENDING_{i+1}")
        if m["contact_ratio_total"] < 1.2 or m["contact_ratio_transverse"] < 1:
            issues.append(f"CONTACT_RATIO_{i+1}")
    dims = plan["dimensions"]
    span = [7, dims["depth_mm"]-7]
    shafts = []
    for i,(loads,diameter,drive) in enumerate(zip(events,dims["journal_mm"],moments)):
        r = _reaction(loads, span, drive, diameter)
        shafts.append(r)
        if r["journal_vm_proxy_mpa"] > 120:
            issues.append(f"SHAFT_STRESS_{i}")
        if max(map(abs, r["residual_n"]+r["residual_nmm"])) > 1e-5:
            issues.append(f"BALANCE_{i}")
    keys = {}
    for name,part in plan["parts"].items():
        if part["kind"] != "key":
            continue
        # For a driven wheel use the complete mesh torque before losses.
        spec = part["spec"]
        force = 2000*abs(part["torque_nm"])/part["seat_diameter_mm"]
        shear = force / (spec["width_mm"]*spec["length_mm"])
        pressure = force / (part["engagement_mm"]*spec["length_mm"])
        keys[name] = dict(force_n=force, shear_mpa=shear, bearing_mpa=pressure)
        if shear > 90 or pressure > 200:
            issues.append("KEY_"+name)
    return dict(meshes=rows, reactions=shafts, keys=keys, issues=issues,
                limits=dict(root_proxy_mpa=150, journal_vm_proxy_mpa=120, key_shear_mpa=90,
                            key_bearing_mpa=200, contact_ratio_total=1.2, contact_ratio_transverse=1),
                scope="Steady ideal pitch forces. Driven-shaft loss couples. Left locating bearing. "
                      "Synthetic screening thresholds, no external belt loads, gravity, transients, "
                      "notches, fatigue, bearing life, tooth rating or material qualification.")
