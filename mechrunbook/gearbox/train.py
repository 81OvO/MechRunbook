"""Stepped rotors, keys, bearing stacks and mesh clocking."""
from math import ceil, cos, hypot, pi, radians

from ..solid.spec import require


def skeleton(req, plan):
    # Even synthetic stock sizes, with capacity checked separately after sizing.
    journals = [min(48, max(18, 2*ceil(1+(16*abs(t)*1000/(pi*35))**(1/3)/2)))
                for t in plan["shaft_torque_nm"]]
    stages = []
    z = 27.
    for i,(pair,a,beta) in enumerate(zip(req["teeth"],req["centres_mm"],req["helix_deg"])):
        mn = 2*a*cos(radians(beta))/sum(pair)
        d = [2*a*t/sum(pair) for t in pair]
        width = (req["face_width_mm"][i] if "face_width_mm" in req else
                 min(60, max(20, ceil(9*mn+req["power_kw"]**(1/3)))))
        hands = ["right","left"] if i == 0 else ["left","right"]
        # At the width midplane a pinion tooth faces the other wheel's gap.
        stages.append(dict(teeth=list(pair), centre_mm=a, normal_module_mm=mn,
                           pitch_diameter_mm=d, tip_diameter_mm=[x+2*mn for x in d],
                           root_diameter_mm=[x-2.5*mn for x in d], pressure_deg=20,
                           helix_deg=beta, hands=hands, phase_deg=[0.,180-180/pair[1]],
                           backlash_mm=min(.12, .04*mn), width_mm=width,
                           start_z_mm=z, mid_z_mm=z+width/2))
        z += width+8
    depth = z+19
    bearing = [d + 24 for d in journals]
    cap = [x/2+17 for x in bearing]
    plan["stages"] = stages
    plan["dimensions"] = dict(depth_mm=depth, journal_mm=journals, gear_seat_mm=[d+2 for d in journals],
                              bearing_od_mm=bearing, bearing_width_mm=14, cap_radius_mm=cap,
                              gear_clamp_relief_mm=.5, bearing_clamp_relief_mm=.35,
                              float_shim_mm=req.get("float_shim_mm", .6), locating_shim_mm=.3,
                              float_gap_mm=round(req.get("float_shim_mm", .6)-.3, 10))
    for i,a in enumerate(plan["centres_mm"]):
        require(a > (bearing[i]+bearing[i+1])/2+2, "bearing seats merge")
        clearance = a-cap[i]-cap[i+1]
        if clearance < 3:
            plan["issues"].append(f"CAP_SPACING_{i+1}")
    if not .4 <= plan["dimensions"]["float_shim_mm"] <= .9:
        plan["issues"].append("FLOAT_TRAVEL")
    # Do not hide cross-stage contact behind the pitch cylinders of compact mode.
    margins = [
        plan["centres_mm"][1]-stages[0]["tip_diameter_mm"][1]/2-journals[2]/2-4,
        plan["centres_mm"][0]-stages[1]["tip_diameter_mm"][0]/2-journals[0]/2-4,
    ]
    plan["dimensions"]["cross_stage_tip_margin_mm"] = margins
    if min(margins) < 2:
        plan["issues"].append("CROSS_STAGE_CLEARANCE")


def add(plan, name, kind, origin, spec, angle=0, **attributes):
    require(name not in plan["parts"], "duplicate instance")
    plan["parts"][name] = dict(kind=kind, origin_mm=origin, rotation_x_deg=angle,
                               spec=spec, **attributes)


def ring(plan, name, kind, x, z, inner, outer, width, shape="washer", angle=0):
    spec = dict(kind=shape, bore_mm=inner, outer_mm=outer, width_mm=width)
    add(plan, name, kind, [x,0,z], spec, angle)


def rotor(plan, index, x):
    dims = plan["dimensions"]
    name = ("in","mid","out")[index]
    d, length = dims["journal_mm"][index], dims["depth_mm"]
    first, second = plan["stages"]
    stop = first["start_z_mm"]+first["width_mm"]
    restart = second["start_z_mm"]
    left = first["start_z_mm"] if index != 2 else stop
    right = restart+second["width_mm"] if index != 0 else restart
    extension = d-4
    key_length = max(26, ceil(1.5*extension))
    lead = 38 if index == 2 and plan["mount"] == "flange" else 24
    projection = lead+5+key_length
    z0 = -projection if index == 0 else -6
    z1 = length+(projection if index == 2 else 6)
    segments = []
    grooves = []

    def segment(diameter, width):
        segments.append(dict(diameter_mm=diameter, length_mm=width))

    def key(tag, seat, z, span, torque):
        width = max(4, 2*round(seat/8))
        depth = .55*width
        grooves.append(dict(z_mm=z-z0, width_mm=width, depth_mm=depth, length_mm=span))
        spec = dict(kind="key", width_mm=width, height_mm=width, length_mm=span)
        chord = ((seat/2)**2-(width/2)**2)**.5
        add(plan, "key_"+tag, "key", [x, seat/2-depth, z], spec,
            seat_diameter_mm=seat, torque_nm=torque,
            engagement_mm=min(chord-seat/2+depth, width-depth))
        return dict(width_mm=width, depth_mm=width-depth+.2)

    if index == 0:
        segment(extension, projection-6)
        key("in", extension, -24-key_length, key_length, plan["shaft_torque_nm"][0])
    # End the seat slightly inboard of the hub or inner race. The axial clamp
    # then loads the component, without first bottoming on the shaft step.
    b = dims["bearing_clamp_relief_mm"]
    l = dims["gear_clamp_relief_mm"] if index != 2 else 0
    r = dims["gear_clamp_relief_mm"] if index != 0 else 0
    segment(d-2, 6+b)
    segment(d, left+l-b)
    if index != 2:
        segment(d+2, first["width_mm"]-l)
    segment(d+6, restart-stop)
    if index != 0:
        segment(d+2, second["width_mm"]-r)
    segment(d, length-right+r-b)
    segment(d-2, 6+b)
    if index == 2:
        segment(extension, projection-6)
    for i,s in enumerate(plan["stages"]):
        j = index-i
        if j not in (0,1):
            continue
        tag = str(i+1)+("p","w")[j]
        torque = plan["shaft_torque_nm"][i]
        if j:
            torque *= -s["teeth"][1]/s["teeth"][0]
        z, width = s["start_z_mm"], s["width_mm"]
        slot = key(tag, d+2, z+1, width-2, torque)
        radius = hypot(slot["width_mm"]/2,(d+2)/2+slot["depth_mm"])
        web = s["root_diameter_mm"][j]/2-radius
        require(web > .05, f"gear {tag} keyway reaches tooth roots")
        if web < s["normal_module_mm"]:
            plan["issues"].append("THIN_RIM_"+tag)
        gear = dict(kind="gear", teeth=s["teeth"][j], phase_deg=s["phase_deg"][j],
                    hand=s["hands"][j], bore_mm=d+2, keyway=slot,
                    **{k:s[k] for k in ("normal_module_mm","pressure_deg","helix_deg",
                                         "backlash_mm","width_mm")})
        add(plan, "gear_"+tag, "gear", [x,0,z], gear, root_web_mm=web)
    if index == 2:
        key("out", extension, length+lead, key_length, plan["shaft_torque_nm"][2])
    add(plan, "shaft_"+name, "shaft", [x,0,z0],
        dict(kind="shaft", segments=segments, keyways=grooves), end_z_mm=z1)
    ring(plan, "spacer_"+name+"L", "spacer", x, 14, d, d+8, left-14)
    ring(plan, "spacer_"+name+"R", "spacer", x, right, d, d+8, length-right-14)
    for side, z in (("L",0),("R",length-14)):
        tag = str(index)+side
        ring(plan, "bearing_"+tag, "bearing", x, z, d, d+24, 14, "bearing")
        seat = dict(axis=index, x_mm=x, y_mm=0, z_mm=[z,z+14], diameter_mm=d+24,
                    id="bearing_"+tag, shoulder_diameter_mm=d+18)
        plan["bearing_seats"].append(seat)
