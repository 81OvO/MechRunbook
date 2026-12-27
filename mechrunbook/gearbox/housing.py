"""Split case machining and accessible bearing stacks. The split plane is Y=0."""
from math import sqrt

from .train import add, ring

Z, Y = (0,0,1), (0,1,0)


def box(x, y, z, a, b, c):
    return dict(op="box", origin=[x,y,z], size=[a,b,c])


def cyl(x, y, z, diameter, height, axis=Z):
    return dict(op="cylinder", origin=[x,y,z], axis=list(axis), radius=diameter/2, height=height)


def stock(*blanks):
    return dict(kind="machined", blanks=list(blanks), cuts=[])


def bolt(plan, name, origin, angle, d, length, across, head, kind="bolt"):
    add(plan, name, kind, origin, dict(kind="bolt", diameter_mm=d, length_mm=length,
        across_flats_mm=across, head_height_mm=head), angle)


def end_stack(plan, body, i, side):
    dims = plan["dimensions"]
    x = plan["axis_x_mm"][i]
    d = dims["journal_mm"][i]
    bearing = d+24
    tag = str(i)+side
    rear = side == "R"
    sign = 1 if rear else -1
    angle = 0 if rear else 180
    wall = dims["depth_mm"] if rear else 0
    shim = dims["float_shim_mm"] if rear else dims["locating_shim_mm"]
    cap_z = wall+sign*shim
    radius = dims["cap_radius_mm"][i]
    open_end = tag in ("0L","2R")
    thickness = 15 if open_end else 12
    # 14 mm bearing seat with a 3 mm radial housing shoulder beyond it.
    body["cuts"] += [cyl(x,0,wall-14 if rear else -1,bearing,15),
                     cyl(x,0,wall-21 if rear else -1,bearing-6,22)]
    # A removable, slotted shaft nut holds the inner ring to the spacer.
    nut = stock(cyl(0,0,0,d+6,5.5))
    nut["cuts"] = [cyl(0,0,-1,d-2,8)]
    for u in (-d/2-4, d/2+1):
        nut["cuts"] += [box(u,-1.5,-1,3,3,8), box(-1.5,u,-1,3,3,8)]
    add(plan, "retainer_"+tag, "shaft_nut", [x,0,wall], nut, angle)
    # A drilled shim sits under the flange. The 0.30 mm spigot touches only
    # the bearing outer race on the locating side. Extra shim sets float.
    flange = stock(cyl(0,0,0,2*radius,thickness), cyl(0,0,-.3,bearing-.6,.3))
    flange["cuts"].append(cyl(0,0,-1,bearing-6,9))
    pack = stock(cyl(0,0,0,2*radius,shim))
    pack["cuts"].append(cyl(0,0,-1,bearing+1,shim+2))
    if open_end:
        flange["cuts"].append(cyl(0,0,7,d+12,9))
        ring(plan, "seal_"+tag, "seal", x, cap_z+8*sign, d-4, d+12, 7, "seal", angle)
    offset = (bearing/2 + 9) / sqrt(2)
    bolt_xy = []
    for j,(u,v) in enumerate(((-1,-1),(-1,1),(1,1),(1,-1))):
        dx, y = offset*u, offset*v
        bolt_xy.append([x+dx,y])
        flange["cuts"].append(cyl(dx,y*sign,-1,6.6,thickness+2))
        pack["cuts"].append(cyl(dx,y*sign,-1,6.6,shim+2))
        body["cuts"].append(cyl(x+dx,y,wall-14 if rear else -1,6,15))
        bolt(plan, f"cap_screw_{tag}_{j+1}", [x+dx,y,cap_z+sign*thickness],
             180-angle, 6, thickness+shim+12, 10, 4)
    add(plan, "cap_"+tag, "cover", [x,0,cap_z], flange, angle)
    add(plan, "shim_"+tag, "shim", [x,0,wall], pack, angle)
    plan["covers"].append(dict(id="cap_"+tag, axis=i, side=side, through=open_end,
        origin_mm=[x,0,cap_z], direction=[0,0,sign], outer_mm=2*radius,
        thickness_mm=thickness, shim_mm=shim, spigot_mm=.3, bolt_xy_mm=bolt_xy,
        bolt_hole_mm=6.6, pilot_diameter_mm=bearing-.6, recess_mm=bearing-6,
        seal_pocket_mm=d+12 if open_end else None))


def mounting(plan, body, x0, x1, height, depth):
    holes = plan["mounting_holes"]
    if plan["mount"] == "foot":
        for start,x in ((x0-58,x0-44),(x1,x1+44)):
            body["blanks"].append(box(start,-height,0,58,12,depth))
            for z in (17, depth-17):
                body["cuts"].append(cyl(x,-height-1,z,14,14,Y))
                holes.append(dict(origin_mm=[x,-height,z], axis=list(Y), diameter_mm=14,
                                  depth_mm=12, type="through_clearance"))
    else:
        x = plan["axis_x_mm"][2]
        r = plan["dimensions"]["cap_radius_mm"][2]
        body["blanks"].append(cyl(x,0,depth,2*(r+37),30))
        body["cuts"].append(cyl(x,0,depth,2*(r+9),31))
        for u in (-1,1):
            for v in (-1,1):
                a = (r+23)/sqrt(2)
                point = [x+u*a, v*a, depth+30]
                body["cuts"].append(cyl(*point[:2], depth+10,12,21))
                holes.append(dict(origin_mm=point, axis=[0,0,-1], diameter_mm=12,
                                  depth_mm=20, type="blind_thread_envelope"))
        if r + 37 + plan["dimensions"]["cap_radius_mm"][1] + 3 > plan["centres_mm"][1]:
            plan["issues"].append("MOUNT_CLEARANCE")


def split_bolts(plan, body, x0, x1, depth):
    sites = []
    for start,x in ((x0-26,x0-13),(x1,x1+13)):
        body["blanks"].append(box(start,-10,0,26,20,depth))
        sites.extend([[x,z] for z in (14,depth/2,depth-14)])
    # Fit additional front/back clamps in the spaces between covers.
    axes = plan["axis_x_mm"]
    caps = plan["dimensions"]["cap_radius_mm"]
    for i in (0,1):
        for rear in (False,True):
            left, right = axes[i]+caps[i], axes[i+1]-caps[i+1]
            if rear and i == 1 and plan["mount"] == "flange":
                right -= 37
            if right-left >= 26:
                x, z = (left+right)/2, depth+13 if rear else -13
                body["blanks"].append(box(x-11,-10,z-13,22,20,26))
                sites.append([x,z])
    for j,(x,z) in enumerate(sites, 1):
        body["cuts"].append(cyl(x,-11,z,8.6,22,Y))
        bolt(plan, f"split_bolt_{j}", [x,10,z], 90, 8, 28, 13, 5.5)
        add(plan, f"split_nut_{j}", "nut", [x,-10,z],
            dict(kind="nut", bore_mm=8, width_mm=6, across_flats_mm=13), 90)
    plan["split_bolts_xz_mm"] = sites
    # Two removable dowels reference the halves for line boring. A nominal
    # model cannot determine pin fits or the actual repeatability of the joint.
    pins = [[x0-13,depth/4],[x1+13,3*depth/4]]
    for j,(x,z) in enumerate(pins,1):
        body["cuts"].append(cyl(x,-11,z,6,22,Y))
        add(plan, f"dowel_{j}", "dowel", [x,-10,z], stock(cyl(0,0,0,6,20)), -90)
    plan["dowels_xz_mm"] = pins


def housing(plan):
    dims = plan["dimensions"]
    depth = dims["depth_mm"]
    axes, caps = plan["axis_x_mm"], dims["cap_radius_mm"]
    rims = [(axes[i+j],d/2) for i,s in enumerate(plan["stages"])
            for j,d in enumerate(s["tip_diameter_mm"])]
    mount = caps[2]+37 if plan["mount"] == "flange" else 0
    h = max(max(r for _,r in rims)+16, max(caps)+8, mount+3)
    lo = min(-caps[0]-8, min(x-r for x,r in rims)-12)
    hi = max(axes[2]+max(caps[2]+18, mount+3), max(x+r for x,r in rims)+12)
    x0,x1,height = lo-12,hi+12,h+12
    dims.update(cavity_bounds_mm=[lo,-h,20,hi,h,depth-20],
                case_bounds_excluding_lugs_mm=[x0,-height,0,x1,height,depth], split_y_mm=0)
    body = stock(box(x0,-height,0,x1-x0,2*height,depth))
    body["cuts"].append(box(lo,-h,20,hi-lo,2*h,depth-40))
    for i in range(3):
        for side in "LR":
            end_stack(plan, body, i, side)
    mounting(plan, body, x0,x1,height,depth)
    split_bolts(plan, body, x0,x1,depth)
    # Fill from above. The drain is tangent to the floor level at its low point.
    # A cylindrical sight insert is level with the intended static oil line.
    oil = -min(rims[1][1],rims[3][1])+6
    drain = [axes[1],-h+6,0]
    fill = [axes[1],height,depth/2]
    sight = [hi-8,oil,0]
    body["cuts"] += [cyl(fill[0],h-1,fill[2],14,14,Y),
                     cyl(drain[0],drain[1],-1,12,22), cyl(sight[0],oil,-1,10,22)]
    bolt(plan, "plug_fill", fill, 90, 14, 12, 22, 7, "fill_plug")
    plan["parts"]["plug_fill"]["drill"] = [
        cyl(0,0,-4,4,17), cyl(-14,0,-3.5,2.2,28,[1,0,0])]
    bolt(plan, "plug_drain", drain, 0, 12, 20, 19, 7, "drain_plug")
    add(plan, "sight", "sight_glass", sight, stock(cyl(0,0,0,10,20)))
    plan["lubrication"] = dict(fill_mm=fill, drain_mm=drain, sight_mm=sight, oil_level_y_mm=oil,
        fill_breather_mm=dict(stem_bore=4, transverse_vent=2.2),
        immersion_mm=[rims[i][1]+oil for i in (1,3)], scheme="nominal horizontal splash sump")
    if -oil < max(dims["journal_mm"])/2+6:
        plan["issues"].append("OIL_LEVEL")
    for upper in (False,True):
        split = box(x0-61,0 if upper else -height-1,-30,x1-x0+122,height+1,depth+66)
        add(plan, "case_upper" if upper else "case_lower", "housing", [0,0,0],
            dict(body, split=split))
