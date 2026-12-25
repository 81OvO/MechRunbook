"""Rigid horizontal inverse dynamics. Positions in mm, inertial calculations in SI."""
from fractions import Fraction
from math import cos, hypot, pi, sin, sqrt

from ..synthesis.path import Stroke, _progress, _rate
from ..verification.inputs import rational


def _dot(a,b):
    return a[0]*b[0]+a[1]*b[1]


def _cross(a,b):
    return a[0]*b[1]-a[1]*b[0]


def _pulse(impact, duration):
    if impact is None:
        return None, {}
    start, width = rational(impact["start_s"]), rational(impact["duration_s"])
    if start+width > duration:
        raise ValueError("impact extends beyond the motion")
    impulse = (1+impact["restitution"])*impact["mass_kg"]*impact["speed_m_s"]
    peak = pi*impulse/(2*float(width))
    direction = [v/hypot(*impact["direction"]) for v in impact["direction"]]
    record = dict(impulse_Ns=impulse, peak_N=peak, peak_s=float(start+width/2),
                  direction=direction, start_s=float(start), end_s=float(start+width))
    return record, dict(start=start, width=width, peak=peak, direction=direction)


def _load(t, pulse):
    if not pulse:
        return [0.,0.]
    phase = (t-pulse["start"])/pulse["width"]
    if not 0 < phase < 1:
        return [0.,0.]
    force = pulse["peak"]*sin(pi*float(phase))
    return [force*v for v in pulse["direction"]]


def _frame(stroke, spec, ratios, j, u, time, impact):
    p,q,elbows,serial,_,_ = stroke.inverse(_progress(u))
    r,l = stroke.r/1000,stroke.l/1000
    v = [z/1000*_rate(u)/stroke.duration for z in (stroke.dx,stroke.dy)]
    a = [z/1000*60*u*(1-u)*(1-2*u)/stroke.duration**2 for z in (stroke.dx,stroke.dy)]
    tip = [spec["tip_kg"]*ai-fi-imp for ai,fi,imp in zip(a,spec["external_N"],impact)]
    demand = tip.copy()
    rods,cranks,elbow_load = [],[],[]
    omega,alpha,rod_rate,rod_alpha = [],[],[],[]
    for angle,c,den in zip(q,elbows,serial):
        e = (cos(angle),sin(angle))
        w = [(x-y)/stroke.l for x,y in zip(p,c)]
        cranks.append(e)
        rods.append(w)
        om = _dot(w,v)/(r*den)
        rel = [v[0]+r*om*e[1],v[1]-r*om*e[0]]
        beta = _cross(w,rel)/l
        acc = (_dot(w,a)+r*om*om*_dot(w,e)+l*beta*beta)/(r*den)
        ae = [r*(-om*om*e[0]-acc*e[1]),r*(-om*om*e[1]+acc*e[0])]
        omega.append(om)
        alpha.append(acc)
        rod_rate.append(beta)
        rod_alpha.append(_cross(w,[a[0]-ae[0],a[1]-ae[1]])/l)
        # Consistent endpoint masses of a uniform rigid rod. This includes
        # both centroid translation and I_G = m*l^2/12 about its center.
        m = spec["rod_kg"]/6
        elbow_load.append([m*(2*x+y) for x,y in zip(ae,a)])
        demand = [d+m*(x+2*y) for d,x,y in zip(demand,ae,a)]

    determinant = _cross(*rods)
    tension = [_cross(demand,rods[1])/determinant, _cross(rods[0],demand)/determinant]
    crank, motor, bound = [],[],[]
    for i,ratio in enumerate(ratios):
        force = [f+tension[i]*w for f,w in zip(elbow_load[i],rods[i])]
        torque = spec["crank_kg"]*r*r*alpha[i]/3+r*_cross(cranks[i],force)
        geared = -torque/(ratio*spec["synthesis"]["gears"]["efficiency"])
        rotor = -spec["rotor_kg_m2"][i]*ratio*alpha[i]
        crank.append(torque)
        motor.append(geared+rotor)
        bound.append(abs(geared)+abs(rotor))
    return dict(t_s=float(time),segment=j,u=u,point_mm=p,elbows_mm=elbows,
                velocity_m_s=v, acceleration_m_s2=a, q_deg=[x*180/pi for x in q],
                omega_rad_s=omega,alpha_rad_s2=alpha,rod_omega_rad_s=rod_rate,rod_alpha_rad_s2=rod_alpha,
                impact_N=impact,probe_N=tip, crank_Nm=crank, motor_Nm=motor,motor_bound_Nm=bound,
                motor_rpm=[-ratio*w*30/pi for ratio,w in zip(ratios,omega)])


def _probe_bound(spec, a, b):
    # Breaks include both acceleration extrema and all pulse extrema. Each
    # interval is a box in two scalar multipliers along fixed directions.
    return max(hypot(*(spec["tip_kg"]*x-y-z for x,y,z in
                       zip(acc["acceleration_m_s2"],spec["external_N"],event["impact_N"])))
               for acc in (a,b) for event in (a,b))


def _drive_bound(stroke, spec, ratios, margin, force):
    # On a chord, |dq/dt| and |d(rod angle)/dt| follow from the two
    # projections of the endpoint velocity. Apply the triangle inequality
    # to accelerations and then to the virtual-work equations in _frame.
    r,l = stroke.r/1000,stroke.l/1000
    v = stroke.length/1000*1.875/stroke.duration
    a = stroke.length/1000*(10/sqrt(3))/stroke.duration**2
    alpha,elbow = [],[]
    for minimum in stroke.serial:
        om,beta = v/(r*minimum),v/(l*minimum)
        acc = (a+r*om**2+l*beta**2)/(r*minimum)
        alpha.append(acc)
        elbow.append(r*hypot(acc,om**2))
    m = spec["rod_kg"]/6
    axial = (force+m*(sum(elbow)+4*a))/margin
    upper = []
    for i,ratio in enumerate(ratios):
        torque = spec["crank_kg"]*r*r*alpha[i]/3+r*(axial+m*(2*elbow[i]+a))
        upper.append(torque/(ratio*spec["synthesis"]["gears"]["efficiency"])
                     +spec["rotor_kg_m2"][i]*ratio*alpha[i])
    return upper


def evaluate(spec, row):
    task = spec["synthesis"]
    durations = list(map(rational,task["durations_s"]))
    event,pulse = _pulse(spec["impact"],sum(durations))
    events = [pulse["start"]+pulse["width"]*k/32 for k in range(33)] if pulse else []
    ratios = [d["ratio"] for d in row["drives"]]
    frames, strokes, phi = [], [], None
    t0, envelope, upper = 0, 0., [0.,0.]
    for j,duration in enumerate(durations):
        stroke = Stroke(row["geometry"], *task["points_mm"][j:j+2], float(duration),
                        task["min_sine"],phi,row["assembly"])
        strokes.append(stroke)
        phi = list(stroke.bearings(stroke.b))
        fractions = {Fraction(i,task["steps"]) for i in range(task["steps"]+1)}
        fractions.update([rational((3-sqrt(3))/6),rational((3+sqrt(3))/6),Fraction(1,2)])
        fractions.update((t-t0)/duration for t in events if t0 <= t <= t0+duration)
        part = []
        for u in sorted(fractions):
            t = t0+duration*u
            part.append(_frame(stroke,spec,ratios,j,float(u),t,_load(t,pulse)))
        frames.extend(part[1:] if j else part)
        force = max(_probe_bound(spec,a,b) for a,b in zip(part,part[1:]))
        envelope = max(envelope,force)
        limits = _drive_bound(stroke,spec,ratios,row["bounds"]["min_sines"][2],force)
        upper = list(map(max,upper,limits))
        t0 += duration
    worst = max(frames,key=lambda f:hypot(*f["probe_N"]))
    drives = []
    for i,axis in enumerate(task["axes"]):
        peak = max(frames,key=lambda f:f["motor_bound_Nm"][i])
        signed = max(frames,key=lambda f:abs(f["motor_Nm"][i]))
        value = peak["motor_bound_Nm"][i]
        actual = abs(signed["motor_Nm"][i])
        limit = axis["motor_Nm"]
        # A high sum of magnitudes alone is not an overload witness when
        # transmitted and rotor torques have opposite signs.
        bound = max(upper[i],value)
        status = "FAIL" if actual > limit else ("PASS" if bound <= limit else "UNVERIFIED")
        drives.append(dict(status=status,peak_Nm=value,peak_s=peak["t_s"],
                           signed_peak_abs_Nm=actual,signed_peak_s=signed["t_s"],
                           upper_Nm=bound,limit_Nm=limit))
    return strokes, envelope, dict(frames=frames,impact=event,drives=drives,
                                   probe_sample_N=hypot(*worst["probe_N"]),probe_sample_s=worst["t_s"])
