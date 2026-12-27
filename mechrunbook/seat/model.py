"""Join the guided head, bore pattern and machining stack in a common frame."""
from math import isfinite, pi

from ..api import digest
from ..bridge.design import design, validate
from ..solid.spec import fields, require


def layout(request):
    fields(request, {"model", "checks", "preload_N", "minimum_engagement_mm", "tool_od_mm", "force_N"})
    model = request["model"]
    require(type(model) is dict and type(model.get("schema")) is int and model["schema"] == 2,
            "expected drilled model schema 2")
    base = dict(model, schema=1)
    home, y = base.pop("home_mm"), base.pop("bolt_y_mm")
    for num in (home, y, request["minimum_engagement_mm"], request["preload_N"],
                request["force_N"], request["tool_od_mm"]):
        require(type(num) in (float, int) and 0 < num <= 1e5 and isfinite(num), "positive finite design data")
    c = request["checks"]
    require(type(c) is dict and "proposed_travel_mm" not in c, "travel belongs to assembly")
    p = validate(base)
    for name in ("initial", "gauge"):
        require(12 <= p[name] <= 25, "plate stock outside this family")
    L, W, h, a, t = (p[k] for k in ("length", "width", "foot_height", "foot_width", "gauge"))
    x = (L-a)/2
    reach = home-h-t-p["ring_height"]
    require(15 <= reach <= 40 and h >= 23 and a >= 14 and max(6,p["hole"]/2) < y <= W/2-6 and
            10 <= request["tool_od_mm"] <= 40 and home+p["ram_height"]+p["cap"] <= 196, "unsupported home, foot, pattern or tool")
    # The old bridge schema locates the upper stop by distance to contact.
    # Keep empty-travel and loaded limits separate even when the head falls short.
    d = design(dict(model=dict(base, stroke_mm=reach),
                    checks=dict(c, proposed_travel_mm=max(reach, p["stroke"]))))
    q = d["cases"]["proposed"]
    reasons = [k for k in q["issues"] if k != "TRAVEL"]
    reserve = p["stroke"] - reach - d["stack_mm"]
    engage = 25 - (t - 6.5)
    stack = c["thickness_tol_mm"] + .2 + .1
    tool_gap = y - p["post_depth"]/2 - request["tool_od_mm"]/2
    # Limits used on the sheet: Ø0.15 position on plate and feet;
    # Ø6.6 +0.1/0, screw outside envelope Ø6, head Ø10 +0.1/0.
    margins = {
        "EMPTY_TRAVEL": home - p["stroke"] - h - t - c["thickness_tol_mm"] - c["assembly_tol_mm"],
        "TRAVEL": reserve - c["minimum_reserve_mm"],
        "TOOL": tool_gap - .15,
        "WALL": min(a/2, W/2-y) - 11.1/2 - .075 - 2,
        "THREAD_SHORT": engage - stack - request["minimum_engagement_mm"],
        "THREAD_END": 16 - .3 - engage - stack,
        "HEAD_PROUD": 6.5 - .1 - 6.1,
        "SHANK_CLEARANCE": (6.6-6)/2 - .15,
        "HEAD_CLEARANCE": (11-10.1)/2 - .15,
        "GUIDE_GAP": home + p["ram_height"] - p["sleeve_length"] - h - t - p["ring_height"],
    }
    reasons.extend(k for k,v in margins.items() if v < 0 or (v == 0 and k in {"EMPTY_TRAVEL","GUIDE_GAP","TOOL"}))
    bolts = [[i,j] for i in (-x,x) for j in (-y,y)]
    z = h+t-6.5
    parts = d["parts"]
    parts["Bridge"]["volume_mm3"] -= pi*(6.6**2*(t-6.5) + 11**2*6.5)
    # Nominal thread envelope over 16 mm, then 4 mm remaining pilot depth.
    parts["Foot"]["volume_mm3"] -= 2*pi/4*(6**2*16 + 5**2*4)
    parts["M6"] = dict(qty=4, volume_mm3=pi/4*(6**2*25 + 10**2*6),
                       origins_mm=[[i,j,z] for i,j in bolts])
    for k,part in parts.items():
        part.update(subtotal_kg=part["qty"]*part["volume_mm3"]*c["steel_kg_m3"]*1e-9)
    return dict(revision=model["revision"], input_sha256=digest(request), model_sha256=digest(model),
                parts=parts, total_kg=sum(part["subtotal_kg"] for part in parts.values()),
                bolt_xy_mm=bolts, engagement_mm=[engage-stack,engage+stack], margins_mm=margins,
                reserve_mm=reserve, reach_mm=reach, empty_limit_mm=p["stroke"], issues=reasons,
                status="FAIL" if reasons else "UNVERIFIED", screening_status="FAIL" if reasons else "PASS",
                native_status="NOT_RUN", manufacturing_release=False, engineering_release=False,
                scope="Nominal thread and solid head envelopes. Install before the cap. No thread strength, "
                      "torque, material, fit class, actual assembly or machine qualification.")


def features(m):
    """Unique feature trees in local frames. Assembly instances come from layout()."""
    L,W,t,a,h,b,d = (m[k+"_mm"] for k in ("length","width","gauge","foot_width",
                                            "foot_height","bolt_y","post_depth"))
    x = (L-a)/2
    def box(name,l,w,z,at=0,u=0):
        return dict(op="box",id=name,origin=[u-l/2,-w/2,at],size=[l,w,z])
    def cylinder(name,dia,z,depth,x=0,y=0):
        return dict(op="cylinder",id=name,origin=[x,y,z],radius=dia/2,height=depth)
    def add(seq,tool,op="cut"):
        seq.extend([tool,dict(id=op+"_"+tool["id"],op=op,base=seq[-1]["id"],tool=tool["id"])])
    plate = [box("blank",L,W,t)]
    add(plate,cylinder("centre",m["hole_mm"],-1,t+2))
    foot = [box("support",a,W,h)]
    for i,y in enumerate((-b,b)):
        add(foot,cylinder("pilot"+str(i),5,h-20,21,0,y))
        add(foot,cylinder("thread"+str(i),6,h-16,17,0,y))
        for j,u in enumerate((-x,x)):
            n = str(2*i+j)
            add(plate,cylinder("through"+n,6.6,-1,t+2,u,y))
            add(plate,cylinder("spot"+n,11,t-6.5,7.5,u,y))
    bolt = [cylinder("head",10,0,6)]
    add(bolt,cylinder("shank",6,-25,25),"fuse")
    ring = [cylinder("stock",m["ring_od_mm"],0,m["ring_height_mm"])]
    add(ring,cylinder("inside",m["ring_id_mm"],-1,m["ring_height_mm"]+2))
    ram = [cylinder("ram",m["ram_od_mm"],0,m["ram_height_mm"])]
    rise = m["home_mm"]+m["ram_height_mm"]-h-t
    guide = [box("cap",L,W,m["cap_mm"])]
    for i,u in enumerate((-x,x)):
        add(guide,box("upright"+str(i),a,d,rise,-rise,u),"fuse")
    length = m["sleeve_length_mm"]
    add(guide,cylinder("bush",m["sleeve_od_mm"],-length,length),"fuse")
    add(guide,cylinder("running",m["ram_od_mm"]+m["sleeve_clearance_mm"],-length-1,length+1))
    return {k:dict(schema=1,features=v,result=v[-1]["id"]) for k,v in
            [("Bridge",plate),("Foot",foot),("M6",bolt),("Ring",ring),("Ram",ram),("Guide",guide)]}
