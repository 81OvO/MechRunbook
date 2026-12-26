"""Measure a finished model, evaluate fixed requirements and compare explicit process choices."""
from decimal import Decimal

from .. import __version__
from ..machine.expressions import number
from ..machine.graph import digest
from ..solid.spec import fields, identifier, require
from .engine import CAPACITY, METHODS, Check, _array, _close, _grade, _positive, _unique
from .geometry import Scene


def _size_map(data, lo=0):
    require(type(data) is dict and lo<=len(data)<=128 and
            len({identifier(k).lower() for k in data})==len(data),"invalid or ambiguous ID map")
    return data


def _target(value,scene):
    require(type(value) is str and value in scene.shapes,"unknown model instance")
    return value


def _decimal(value):
    require(abs(number(value))<=1e7,"invalid dimension")
    return Decimal(str(value))


def _dimensions(data,scene,profile,fraction):
    values,intervals,seen={},{},set()
    for name,row in sorted(_size_map(data).items()):
        fields(row,{"target","feature","nominal_mm","deviations_mm","ra_um"})
        target=_target(row["target"],scene)
        key=row["feature"]
        require(type(key) is str and (target,key) not in seen,"duplicate or invalid dimension")
        seen.add((target,key))
        measured=scene.feature(target,key)
        nominal=_decimal(_positive(row["nominal_mm"]))
        lo,hi=[_decimal(x) for x in _array(row["deviations_mm"],2,2)]
        require(hi>lo and nominal+lo>0,"invalid size limits")
        width=float(hi-lo)
        lower,upper=intervals[name]=(nominal+lo,nominal+hi)
        check=Check(profile)
        if not _close(measured["mm"],float(nominal)):
            check.add("nominal_mismatch",measured_mm=measured["mm"])
        check.capacity("min_tolerance_mm",width)
        if row["ra_um"] is None:
            check.add("finish_unspecified",True)
        else:
            check.capacity("min_ra_um",_positive(row["ra_um"]))
        if profile["resolution_mm"] is None:
            check.add("missing_resolution_mm",True)
        elif profile["resolution_mm"]>fraction*width+1e-12:
            check.add("factory_resolution",maximum_mm=fraction*width)
        values[name]=check.finish(dict(row,measured=measured,width_mm=width,low_mm=float(lower),
                                       high_mm=float(upper),max_resolution_mm=fraction*width))
    return values,intervals


def _chains(data,dims,intervals):
    values={}
    for name,row in sorted(_size_map(data).items()):
        fields(row,{"terms","min_mm","max_mm"})
        lower,upper=_decimal(row["min_mm"]),_decimal(row["max_mm"])
        require(lower<=upper,"reversed limits")
        check=Check({})
        low,high=Decimal(0),Decimal(0)
        terms=[]
        for term in _array(row["terms"],2,64):
            key,sign=_array(term,2,2)
            require(type(key) is str and key in dims and key not in terms and
                    type(sign) is int and sign in (-1,1),"expected distinct dimension IDs with signs +1 or -1")
            terms.append(key)
            a,b=intervals[key]
            low+=a if sign==1 else -b
            high+=b if sign==1 else -a
        if low<lower or high>upper:
            check.add("stack_outside_limits")
        if any(dims[term]["status"]!="PASS" for term in terms):
            check.add("dimensions_pending",True)
        values[name]=check.finish(dict(row,worst_min_mm=float(low),worst_max_mm=float(high),
                                       lower_margin_mm=float(low-lower),upper_margin_mm=float(upper-high)))
    return values


def _operation(scene,row,choice,check,settings):
    target=_target(row["target"],scene)
    kind=row["kind"]
    require(type(kind) is str and kind in METHODS,"unknown operation")
    require(type(choice) is dict,"expected process choice")
    scope=row["setup"]
    require(scope in ("bench","assembly","select"),"unknown setup")
    if scope=="select":
        require(kind in ("gauge","bore"),"select supported on bore and gauge only")
        choice=dict(choice)
        scope=choice.pop("setup",None)
        require(scope in ("bench","assembly"),"choose bore or gauge setup")
    # A mounted part never accepts a filtered list of neighbours.
    peers=set(scene.shapes)-{target}
    obstacles=_unique(row["obstacles"],peers)
    if scope=="assembly":
        require(not obstacles,"assembly always includes every other instance")
        obstacles=sorted(peers)
    if kind in ("removal","service"):
        require(scope=="assembly" and obstacles,"assembly context required")
    if kind in ("wall","bend","fixture"):
        require(scope=="bench" and not obstacles,"only local part checks apply")
    settings=dict(settings,kind=kind,target=target,obstacles=obstacles)
    values=METHODS[kind](scene,row["rule"],choice,check,settings)
    item=scene.ledger["instances"][target]
    return dict(values,kind=kind,target=target,setup=scope,obstacles=obstacles,after=row["after"],
                geometry_sha256=item["geometry_sha256"],choice=choice)


def _route(scene,requirements,profile,dims,choices):
    steps=_array(requirements["operations"],1,128)
    _size_map(choices,1)
    result,dependencies,cutting={},{},{}
    settings=dict(fraction=requirements["resolution_fraction"],clearance=requirements["clearance_mm"],
                  budget=requirements["budget"],dimensions=dims)
    for row in steps:
        fields(row,{"id","kind","target","after","setup","obstacles","rule"})
        key=identifier(row["id"])
        require(key in choices and key not in result,"missing choice or duplicate operation")
        after=_unique(row["after"],result)
        dependencies[key]=set(after).union(*(dependencies[name] for name in after))
        check=Check(profile)
        record=_operation(scene,row,choices[key],check,settings)
        if row["kind"] in ("bore","gauge"):
            ref=row["rule"]["dimension"]
            if dims[ref]["status"]!="PASS":
                check.add("dimension_pending",True,dimension=ref)
            if row["kind"]=="bore":
                cutting.setdefault(ref,set()).add(key)
        record["local_status"]=_grade(check.issues)
        blocked=[name for name in after if result[name]["status"]!="PASS"]
        if blocked:
            check.add("predecessor_pending",True,blocked_by=blocked)
        result[key]=check.finish(record)
    require(result.keys()==choices.keys(),"unused operation choice")
    for row in steps:
        if row["kind"]=="gauge":
            require(cutting.get(row["rule"]["dimension"],set())<=dependencies[row["id"]],
                    "final gauge must explicitly follow every scheduled cut on this bore")
    return result


def review(request):
    """Screen the referenced operations only. Factory qualification always remains separate."""
    fields(request,{"schema","revision","model","model_sha256","profile","requirements","choices"})
    require(type(request["schema"]) is int and request["schema"]==1,"expected integer schema 1")
    require(type(request["revision"]) is str and type(request["model_sha256"]) is str,
            "expected revision and model pin")
    profile=request["profile"]
    fields(profile,CAPACITY|{"basis","source"})
    require(profile["source"] in ("assumed","recorded","unknown") and type(profile["basis"]) is str
            and profile["basis"].strip() and len(profile["basis"])<=1024,"missing shop context")
    for key in sorted(CAPACITY):
        if profile[key] is not None:
            _positive(profile[key])
    req=request["requirements"]
    fields(req,{"clearance_mm","resolution_fraction","budget","dimensions","chains","operations","pending"})
    require(_positive(req["clearance_mm"])>1e-6,"clearance must exceed kernel scale")
    fraction=_positive(req["resolution_fraction"],1)
    require(type(req["budget"]) is int and 1<=req["budget"]<=100000,"invalid per-path check budget")
    global_check=Check(profile)
    if profile["source"]=="unknown":
        global_check.add("shop_profile_pending",True)
    for text in _array(req["pending"]):
        require(type(text) is str and text.strip() and len(text)<=512,"invalid pending condition")
        global_check.add("open_requirement",True,item=text)
    try:
        scene=Scene(request["model"])
    except (ImportError,OSError) as exc:
        raise ValueError("process review requires the OCP solid kernel") from exc
    model=scene.ledger
    if request["model_sha256"]!=model["model_sha256"]:
        global_check.add("model_digest_mismatch")
    if request["revision"]!=model["revision"]:
        global_check.add("revision_mismatch")
    dimensions,intervals=_dimensions(req["dimensions"],scene,profile,fraction)
    chains=_chains(req["chains"],dimensions,intervals)
    operations=_route(scene,req,profile,dimensions,request["choices"])
    issues=[dict(group="case",id="case",**row) for row in global_check.issues]
    for group,items in (("dimension",dimensions),("chain",chains),("operation",operations)):
        issues.extend(dict(group=group,id=name,**row) for name,item in items.items() for row in item["issues"])
    from ..solid import kernel as k
    return dict(schema=1,version=__version__,ocp=k.OCP.__version__,status=_grade(issues),
                revision=model["revision"],model_sha256=model["model_sha256"],profile=profile,
                requirements_sha256=digest({key:request[key] for key in request if key!="choices"}),
                choices_sha256=digest(request["choices"]),units=model["units"],frame=model["frame"],
                world_pose=model["world_pose"],issues=issues,dimensions=dimensions,chains=chains,
                operations=operations,order=list(operations),native_status="NOT_RUN",factory_status="UNVERIFIED",
                engineering_release=False,manufacturing_release=False,safety_release=False,
                scope="Declared checks at zero pose against nominal geometry and the stated capability profile.",
                outstanding=["Confirm stock, tolerances, datums and setup forces.",
                             "Confirm tooling, metrology uncertainty and factory process capability.",
                             "Qualify any joining and forming procedures and validate technician access.",
                             "Review unmodeled interfaces, toleranced motion and machine safety independently."])

