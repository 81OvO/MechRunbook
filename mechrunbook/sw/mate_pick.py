"""Test projected material at a proposed pick point, without a CAD connection."""
from math import hypot
from .mates import _pose, _read_local, _result, _validate, _vector
from .validation import require, number

COMMANDS={"mate-pick":"sw mate-pick SPEC --instance ID [--states FILE] [--xy X Y] [--margin MM] : +Z planar visibility check"}


def _world(item,x,y):
    r=item["rotation"]
    a,b,_=item["origin_mm"]
    return [a+r[0]*x+r[3]*y,b+r[1]*x+r[4]*y]


def _distance(item,shape,point):
    """Signed margin within the extruded solid, negative in holes or outside."""
    r=item["rotation"]
    dx,dy=[x-y for x,y in zip(point,item["origin_mm"])]
    x,y=r[0]*dx+r[1]*dy,r[3]*dx+r[4]*dy
    w,h=shape["width_mm"],shape["height_mm"]
    value=w/2-hypot(x-w/2,y-h/2) if shape.get("profile")=="disk" else min(x,y,w-x,h-y)
    if value>=0:
        for hole in shape["holes"]:
            value=min(value,hypot(x-hole["x_mm"],y-hole["y_mm"])-hole["diameter_mm"]/2)
    return value,[x,y]


def mate_pick(spec, instance, *, states=None, xy=None, margin=0.25):
    """Check an assembly XY point looking down -Z. Never sends a click."""
    bodies,_=_validate(spec)
    require(type(instance) is str and instance in bodies and instance!=spec["base"],"choose a moving instance")
    require(all("plate" in part for part in spec["parts"]),"visibility requires known stock profiles")
    stock={part["file"]:part["plate"] for part in spec["parts"]}
    require(all(part.get("profile")!="radial_cam" for part in stock.values()),
            "projected picking does not model radial spline profiles")
    margin=number(margin,"margin",1e-5,1e4)
    if states is not None:
        require(type(states) is list and len(states)==len(bodies),"complete state list required")
        actual={}
        for row in states:
            require(type(row) is dict and type(row.get("Id")) is str,"invalid state")
            ident=row["Id"]
            require(ident in bodies and ident not in actual and row.get("File")==bodies[ident]["file"] and
                    row.get("Fixed") is (ident==spec["base"]),"wrong state identity or fixed flag")
            require("Origin" in row and "Rotation" in row,"missing native pose")
            body=dict(bodies[ident],origin_mm=row["Origin"],rotation=row["Rotation"])
            _pose(body)
            actual[ident]=body
        bodies=actual
    require(all(abs(r["rotation"][k]-v)<1e-8 for r in bodies.values()
                for k,v in ((2,0),(5,0),(6,0),(7,0),(8,1))),"only upright XY profiles are supported")
    z={key:b["origin_mm"][2]+stock[b["file"]]["thickness_mm"] for key,b in bodies.items()}
    target=bodies[instance]
    shape=stock[target["file"]]
    candidates=[key for key in bodies if key!=instance and z[key]>=z[instance]-1e-5]
    def inspect(pt):
        gap,local=_distance(target,shape,pt)
        blockers=[]
        on_material=gap>=margin
        for key in candidates:
            body=bodies[key]
            value,q=_distance(body,stock[body["file"]],pt)
            if value>=-margin:
                blockers.append(dict(instance=key,top_z_mm=z[key],local_xy_mm=q,inside_mm=value))
            gap=min(gap,-value)
        blockers.sort(key=lambda b:-b["top_z_mm"])
        return dict(xy_mm=list(pt),local_xy_mm=local,margin_mm=gap,on_material=on_material,
                    blockers=blockers,clear=on_material and not blockers)
    checked=None
    if xy is not None:
        _vector(xy,2,3e5)
        checked=inspect(xy)
    best=None
    # A conservative interior sample is a suggestion. Failure to find one on
    # this finite grid does not imply that a part is completely concealed.
    for i in range(1,32):
        for j in range(1,32):
            x,y=shape["width_mm"]*i/32,shape["height_mm"]*j/32
            trial=inspect(_world(target,x,y))
            if trial["clear"] and (best is None or trial["margin_mm"]>best["margin_mm"]):
                best=trial
    ok=checked["clear"] if checked is not None else best is not None
    return _result("mate-pick","OK" if ok else "FAIL",instance=instance,scope="orthographic_from_positive_z",
                   pose_source="supplied" if states is not None else "recipe",required_margin_mm=margin,
                   requested=checked,candidate=best,selection_verified=False,cad_started=False)


def register(sub):
    p=sub.add_parser("mate-pick",help=COMMANDS["mate-pick"],allow_abbrev=False)
    p.add_argument("source")
    p.add_argument("--instance",required=True)
    p.add_argument("--states",help="list of native instance states, or object with instances or rebuilt")
    p.add_argument("--xy",type=float,nargs=2)
    p.add_argument("--margin",type=float,default=.25)


def dispatch(args):
    rows=None
    if args.states is not None:
        d=_read_local(args.states,32<<20)
        rows=d if type(d) is list else d.get("rebuilt",d.get("instances")) if type(d) is dict else None
        require(type(rows) is list,"expected a state array")
    return mate_pick(_read_local(args.source),args.instance,states=rows,xy=args.xy,margin=args.margin)
