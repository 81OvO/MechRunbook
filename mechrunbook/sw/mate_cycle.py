"""Ideal cycles of eccentric circular and radial cams with translating followers."""

import csv
from hashlib import sha256
from math import asin, atan2, cos, degrees, hypot, isclose, pi, sin, sqrt

from . import radial_cam
from .mate_diagnose import mate_diagnose
from .mates import (DIRECTION, LENGTH, _cross, _delta, _dot, _encode, _read_local,
                    _result, _source, _validate, _world)
from .validation import identifier, local, new_output, require

COMMANDS = {
    "mate-cam-cycle": "sw mate-cam-cycle REQUEST --mate ID --intent FILE [--samples N] [--out NEW_DIR] : ideal circular or radial cam travel by cam angle"
}


def _unit(v):
    size = hypot(*v)
    return [value/size for value in v]


def _orbit(u, v, a, b, radius, count):
    """Cam center (u,v) and roller center (a,b) in guide coordinates at zero."""
    e = hypot(u,v)
    require(e > LENGTH, "cam must have nonzero eccentricity")
    require(abs(a-u) > LENGTH, "indeterminate contact branch")
    margin = radius - (abs(b)+e)
    require(margin > LENGTH, "guide loses contact or reaches a singularity during the turn")
    side = 1 if a>u else -1
    # At either extreme, cam center, roller center and spindle are collinear.
    ends = sorted(side*sqrt(d*d-b*b)-a for d in (radius-e,radius+e))
    rows = []
    for i in range(count+1):
        angle = 2*pi*i/count
        x = u*cos(angle)-v*sin(angle)
        y = u*sin(angle)+v*cos(angle)
        gap = b-y
        along = side*sqrt(radius*radius-gap*gap)
        rows.append(dict(cam_deg=360*i/count, travel_mm=x+along-a,
                         slope_mm_per_rad=-y+gap*x/along,
                         pressure_deg=degrees(asin(abs(gap)/radius))))
    return dict(eccentricity_mm=e, guide_offset_mm=b, branch=side,
                min_travel_mm=ends[0], max_travel_mm=ends[1], stroke_mm=ends[1]-ends[0],
                max_pressure_deg=degrees(asin((abs(b)+e)/radius)),
                transverse_margin_mm=margin, curve=rows)


def _radial_orbit(shape, body, delta, guide, sign, count):
    """The initial radial contact chooses the guide branch and pitch phase."""
    x,y = body["rotation"][:3],body["rotation"][3:6]
    u,v = _dot(delta,x),_dot(delta,y)
    phase = atan2(u,v)
    outward = _unit([u*i+v*j for i,j in zip(x,y)])
    require(hypot(*_cross(outward,guide))<=DIRECTION, "expected a centered radial guide")
    side = 1 if _dot(guide,outward)>0 else -1
    pitch = shape["pitch_mm"]
    start = radial_cam.pitch_at(pitch,phase)[0]
    require(abs(start-hypot(u,v))<=LENGTH, "declared roller center differs from the pitch radius")
    low,high,pressure = radial_cam.extrema(pitch)
    ends = sorted((side*(low-start),side*(high-start)))
    rows = []
    for i in range(count+1):
        angle = phase+sign*2*pi*(i % count)/count
        radius,slope = radial_cam.pitch_at(pitch,angle)
        rows.append(dict(cam_deg=360*i/count,travel_mm=side*(radius-start),
                         slope_mm_per_rad=side*sign*slope,
                         pressure_deg=degrees(atan2(abs(slope),radius)),pitch_radius_mm=radius))
    return dict(scope="one ideal radial contact pair, periodic Catmull-Rom pitch, positive cam angle from assembly pose",
                branch=side,initial_phase_deg=degrees(phase)%360,phase_direction=sign,
                roller_radius_mm=shape["roller_radius_mm"],pitch_samples=len(pitch),
                min_travel_mm=ends[0],max_travel_mm=ends[1],stroke_mm=high-low,
                max_pressure_deg=pressure,curve=rows,actual_profile_verified=False)


def mate_cam_cycle(request, intent, mate, *, samples=360):
    """Evaluate a single pair against its guide, independent of CAD and other travel limits."""
    require(type(samples) is int and 12 <= samples <= 4096, "expected 12..4096 intervals")
    identifier(mate)
    bodies, _ = _validate(request)
    step = next((s for s in request["mates"] if s["id"]==mate),None)
    require(step is not None and step["kind"]=="cam_follower", "select a cam_follower mate")
    report = mate_diagnose(request,intent)
    require(report["status"]=="OK", "diagnose and resolve the initial motion intent first")
    motions = {m["instance"]:m for m in intent["inputs"]+intent["followers"]}
    rates = {r["instance"]:r for r in report["responses"]}
    cam, roller = (step[k]["instance"] for k in ("a","b"))
    drive, follower = motions[cam], motions[roller]
    require(drive["kind"]=="rotation" and follower["kind"]=="translation",
            "cycle needs a fixed cam axis and a translating follower in the intent")
    axis, guide = _unit(drive["axis"]), _unit(follower["axis"])
    c,n = _world(step["a"],bodies[cam])
    q,_ = _world(step["b"],bodies[roller])
    require(hypot(*_cross(n,axis)) <= DIRECTION and abs(_dot(axis,guide)) <= DIRECTION,
            "expected a transverse guide and parallel cam axis")
    normal = _unit(_cross(axis,guide))
    guide = _unit(_cross(normal,axis))

    def components(point):
        offset = _delta(point,drive["point_mm"])
        return _dot(offset,guide), _dot(offset,normal)

    if step["a"]["surface"]=="cam_path":
        # The cylinder selector may use any point on its axis. Use actual
        # stock origins to avoid magnifying orientation tolerances.
        shapes = {part["file"]:part.get("plate") for part in request["parts"]}
        shape = shapes[bodies[cam]["file"]]
        centers = []
        for name in (cam,roller):
            half = shapes[bodies[name]["file"]]["width_mm"]/2
            center,_ = _world(dict(point_mm=[half,half,0], direction=[0,0,1]),bodies[name])
            centers.append(center)
        require(hypot(*_cross(_delta(centers[0],drive["point_mm"]),axis))<=LENGTH,
                "expected a centered cam spindle")
        orbit = _radial_orbit(shape,bodies[cam],_delta(centers[1],centers[0]),
                              guide,1 if _dot(axis,n)>0 else -1,samples)
    else:
        radius = step["a"]["radius_mm"]+step["b"]["radius_mm"]
        orbit = _orbit(*components(c),*components(q),radius,samples)
        orbit.update(radius_sum_mm=radius,
                     scope="one ideal circular contact pair, positive cam angle from assembly pose")
    first = orbit["curve"][0]
    require(abs(first["travel_mm"]) <= LENGTH, "nominal contact differs from the starting pose")
    spin, travel = rates[cam]["gains"], rates[roller]["gains"]
    require(any(abs(r)>1e-10 for r in spin), "no effective cam input")
    require(all(isclose(w*first["slope_mm_per_rad"],s,rel_tol=1e-6,abs_tol=1e-7)
                for w,s in zip(spin,travel)), "cycle slope and instantaneous response disagree")
    return _result("mate-cam-cycle","OK", mate=mate, cam=cam, follower=roller,
                   request_sha256=sha256(_encode(request)).hexdigest(),
                   intent_sha256=sha256(_encode(intent)).hexdigest(),
                   intervals=samples, inputs=report["inputs"], initial_cam_gains=spin,
                   initial_follower_gains=travel, guide_direction=guide, cam_axis=axis,
                   full_assembly_travel_verified=False,
                   interference_verified=False, cad_started=False, **orbit)


def register(sub):
    p = sub.add_parser("mate-cam-cycle",allow_abbrev=False,help=COMMANDS["mate-cam-cycle"])
    p.add_argument("source",help="assembled request")
    p.add_argument("--mate",required=True,help="cam_follower mate ID")
    p.add_argument("--intent",required=True,help="independent initial motion requirements")
    p.add_argument("--samples",type=int,default=360,help="number of intervals per turn")
    p.add_argument("--out",help="new local directory for cycle.csv")


def dispatch(args):
    path = local(args.source)
    spec = _read_local(path)
    result = mate_cam_cycle(spec,_read_local(args.intent),args.mate,samples=args.samples)
    if args.out is not None:
        dest = new_output(args.out)
        if "source_dir" in spec:
            require(not dest.is_relative_to(_source(spec,path.parent)), "write outside the model source directory")
        dest.mkdir(parents=True,exist_ok=False)
        csv_path = dest/"cycle.csv"
        with csv_path.open("x",encoding="utf-8",newline="") as stream:
            writer = csv.DictWriter(stream,fieldnames=list(result["curve"][0]))
            writer.writeheader()
            writer.writerows(result["curve"])
        result["artifact"] = str(csv_path)
    return result
