"""Analytic reference for a pin-supported lever with two physical end stops."""
from math import atan2, cos, degrees, hypot, pi, radians, sin, sqrt
import re

from ..api import digest
from ..sweep import count, fields, require, scalar

FRAME, OLD, LEVER, TOP = "Anchor.SLDPRT", "LeverA.SLDPRT", "LeverB.SLDPRT", "Pivot.SLDASM"
INPUT = "rotary.json"
LINKS = {"MR_AxisPin":1,"MR_AxialSeat":0,"MR_Travel":5}
ROLES = {FRAME:"fixed_support", OLD:"prior_lever", LEVER:"replacement_lever"}


def span(design, q):
    """Independent law of cosines for an anchor and a rotating corner."""
    w, r = design["width_mm"], design["radius_mm"]
    y = .55*r + w
    a, b = hypot(w,y), hypot(r+w/2,w/2)
    alpha = atan2(y,-w)-atan2(w/2,r+w/2)-radians(q)
    return sqrt((a-b)**2+2*a*b*(1-cos(alpha)))


def pose(design, q, fixed=False):
    c,s = cos(radians(q)),sin(radians(q))
    return [c,s,0,-s,c,0,0,0,1,0,0,0 if fixed else design["width_mm"]*.00025,1,0,0,0]


def end_gap(design, q, sign):
    """Signed gap between a measured lever pose and one specified circular lug."""
    r,w,beta = design["radius_mm"],design["width_mm"],design["half_angle_deg"]
    a = radians(sign*beta-q)
    x = .55*r*cos(a)-sign*.6*w*sin(a)
    y = .55*r*sin(a)+sign*.6*w*cos(a)
    return hypot(max(0,-w/2-x,x-r-w/2), max(0,abs(y)-w/2))-.1*w


def plan(design):
    fields(design,"schema revision radius_mm width_mm thickness_mm half_angle_deg saved_deg "
           "initial_bore_mm replacement_bore_mm")
    count(design["schema"],1,1)
    require(type(design["revision"]) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}",design["revision"]),
            "invalid rotary revision")
    r,w,t,beta,q,d0,d1 = [scalar(design[k]) for k in ("radius_mm","width_mm","thickness_mm",
                          "half_angle_deg","saved_deg","initial_bore_mm","replacement_bore_mm")]
    require(16 <= w <= 80 and 4*w <= r <= 8*w and 3 <= t <= .6*w and min(d0,d1) >= 2 and
            max(d0,d1) <= .6*w and 15 <= beta <= 55 and 3 <= abs(q) <= beta-5,
            "rotary design outside the supported range")
    h,b,pin,stop = .25*w,.55*r+w,.18*w,.1*w
    posts=[]
    for sign in (-1,1):
        a = radians(sign*beta)
        posts.append([.55*r*cos(a)-sign*.6*w*sin(a),.55*r*sin(a)+sign*.6*w*cos(a),stop])
    # For angular offset u from the nearer stop, the transverse projection
    # s*sin(u)+d*cos(u) is concave over 0..2*beta and minimal at an endpoint.
    far = .55*r*sin(radians(2*beta))+.6*w*cos(radians(2*beta))
    phase = degrees(atan2(b,-w)-atan2(w/2,r+w/2))
    require(far>.6*w and beta<phase<180-beta and
            all(abs(end_gap(design,sign*beta,sign))<1e-7 for sign in (-1,1)),
            "invalid contact or nonmonotonic distance branch")
    bodies = {FRAME:dict(volume_mm3=(w+b)*2*b*h+pi*(pin*pin+2*stop*stop)*(t+2),
                        spans_mm=[w+b,2*b,h+t+2],cylinders_mm=[[0,0,pin],*posts],
                        features=["MR_Foot","MR_Pivot","MR_EndStops"])}
    for key,diameter in ((OLD,d0),(LEVER,d1)):
        bodies[key] = dict(volume_mm3=((r+w)*w-pi*((pin+.1)**2+(diameter/2)**2))*t,
                           spans_mm=[r+w,w,t],cylinders_mm=[[0,0,pin+.1],[r,0,diameter/2]],
                           features=["MR_Plate","MR_Bores"])
    return dict(schema=1, status="PREPARED", mode="plan", revision=design["revision"],
                design_sha256=digest(design),units=["mm","deg"], world_frame="support_base",
                limits_deg=[-beta,beta],saved_deg=q,span_mm=[span(design,beta),span(design,-beta)],
                saved_span_mm=span(design,q),anchor_mm=[-w,b,h],corner_mm=[r+w/2,w/2,0],
                lever_x_mm=[-w/2,r+w/2],bodies=bodies,output=[FRAME,LEVER,TOP],
                changed_geometry=d0!=d1,invalidated_mates=sorted(LINKS),stop_gap_at_save_mm=[
                    end_gap(design,q,sign) for sign in (-1,1)],
                manual_drag_verified=False,program_viewport_status="NOT_RUN",
                other_machine_verified=False,native_status="NOT_RUN",
                safety_release=False, engineering_release=False)

