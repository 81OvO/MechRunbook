"""Manufacturing-route screens tied to actual solids. No controller or machine output."""
from collections import Counter
from math import dist, isclose, prod, radians, sqrt, tan

from ..assembly.motion import _oriented
from ..machine.expressions import number
from ..solid.spec import fields, require
from .geometry import (AXES, EPS, add, contact_rank, cross, cylinder, dot, footprint, measure_pair,
                       plane_normal, sweep, trace, vector)


CAPACITY = {"min_wall_mm","max_hole_ratio","min_tolerance_mm","min_ra_um",
            "resolution_mm","min_bend_ratio","min_flange_mm","weld_allowable_MPa"}


def _positive(value, high=1e7):
    require(0<number(value)<=high,"expected positive bounded value")
    return value


def _array(value, lo=0, hi=64):
    require(type(value) is list and lo<=len(value)<=hi,f"expected {lo}..{hi} rows")
    return value


def _unique(value, allowed):
    _array(value)
    require(all(type(k) is str and k in allowed for k in value) and len(set(value))==len(value),
            "unknown or duplicate identifier")
    return value


def _close(x,y):
    return isclose(x,y,rel_tol=1e-10,abs_tol=1e-7)


def _grade(issues):
    if any(row["status"]=="FAIL" for row in issues):
        return "FAIL"
    return "UNVERIFIED" if issues else "PASS"


class Check:
    def __init__(self,profile):
        self.profile=profile
        self.issues=[]

    def add(self,reason,pending=False,**extra):
        self.issues.append(dict(reason=reason,status="UNVERIFIED" if pending else "FAIL",**extra))

    def capacity(self,key,value,low=True):
        expected=self.profile[key]
        if expected is None:
            self.add("missing_"+key,True)
        elif (value<expected if low else value>expected) and not isclose(value,expected,abs_tol=1e-10):
            self.add(key,actual=value,limit=expected)

    def finish(self,result):
        return dict(result,status=_grade(self.issues),issues=self.issues)


def _fixture(scene,rule,choice,check,settings):
    fields(rule,set())
    fields(choice,{"locators"})
    item=scene.ledger["instances"][settings["target"]]
    body=scene.parts[item["part"]]
    rows,contacts,planes=[],[],Counter()
    from ..solid import kernel as k
    m=k.metrics(body)
    length=dist(m["bounds_mm"][:3],m["bounds_mm"][3:])
    for i,locator in enumerate(_array(choice["locators"],6,24)):
        fields(locator,{"face","point_mm"})
        point=vector(locator["point_mm"])
        face=locator["face"]
        normal=plane_normal(body,face,point)
        if normal is None:
            check.add("locator_off_face",locator=i)
            continue
        planes[face]+=1
        contacts.append(scene.position(settings["target"],point))
        arm=[d/length for d in add(point,m["centroid_mm"],-1)]
        rows.append(normal+cross(arm,normal))
    rank=contact_rank(rows)
    if rank<6:
        check.add("unrestrained_fixture",rank=rank)
    if sorted(planes.values())!=[1,2,3] or len({key[0] for key in planes})!=3:
        check.add("expected_321_datum_scheme")
    return dict(rank=rank,datum_contacts=dict(planes),datum_points_mm=contacts,
                clamp_forces_verified=False,friction_verified=False)


def _wall(scene,rule,choice,check,settings):
    fields(rule,{"rays"})
    fields(choice,set())
    target=settings["target"]
    body=scene.parts[scene.ledger["instances"][target]["part"]]
    measured=[]
    for i,ray in enumerate(_array(rule["rays"],1,128)):
        fields(ray,{"point_mm","axis","segments"})
        require(type(ray["segments"]) is int and 1<=ray["segments"]<=256,"expected material interval count")
        result=trace(body,vector(ray["point_mm"]),vector(ray["axis"],unit=True))
        measured.append(result)
        if not result["resolved"] or len(result["intervals_mm"])!=ray["segments"]:
            check.add("unresolved_wall_ray",True,ray=i)
        if result.get("minimum_mm") is not None:
            check.capacity("min_wall_mm",result["minimum_mm"])
    return dict(rays=measured,global_minimum_proven=False)


def _axial(scene,rule,choice,check,settings):
    operation=settings["kind"]
    target=settings["target"]
    is_service=operation=="service"
    fields(rule,{"ports","approach_mm"} if is_service else {"dimension","approach_mm","breakout_mm"})
    common={"diameter_mm","reach_mm","holder_diameter_mm","holder_length_mm"}
    extra={"port"} if is_service else {"side","method","flute_mm"} if operation=="bore" else {"side","resolution_mm"}
    fields(choice,common|extra)
    for name in common:
        _positive(choice[name])
    d,reach=choice["diameter_mm"],choice["reach_mm"]
    approach=_positive(rule["approach_mm"])
    result={}
    if is_service:
        ports=_array(rule["ports"],1,20)
        for row in ports:
            fields(row,{"point_mm","face"})
            vector(row["point_mm"])
        index=choice["port"]
        require(type(index) is int and 0<=index<len(ports),"invalid service port")
        port=ports[index]
        item=scene.ledger["instances"][target]
        local=plane_normal(scene.parts[item["part"]],port["face"],port["point_mm"])
        if local is None:
            check.add("port_not_on_stock_face")
            return result
        direction=_oriented(item["basis"],local)
        tip=scene.position(target,port["point_mm"])
        depth=0.
    else:
        ref=settings["dimensions"].get(rule["dimension"])
        require(ref is not None and ref["target"]==target,"incorrect dimension target")
        feature=scene.feature(target,ref["feature"])
        require(feature["kind"]=="internal","expected a full axial bore")
        require(choice["side"] in ("+","-"),"choose + or - entry")
        require(0<=number(rule["breakout_mm"])<=1e5,"invalid breakout")
        bottom,entry=[scene.position(target,p) for p in feature["ends_mm"]]
        if choice["side"]=="-":
            bottom,entry=entry,bottom
        depth=feature["depth_mm"]
        direction=[x/depth for x in add(entry,bottom,-1)]
        tip=add(bottom,direction,-rule["breakout_mm"])
        depth+=rule["breakout_mm"]
        diameter=feature["mm"]
        result.update(bore_mm=diameter,depth_ratio=feature["depth_mm"]/diameter,side=choice["side"])
        if operation=="bore":
            require(choice["method"] in ("drill","ream"),"only coaxial drilling and reaming supported")
            if not _close(d,diameter):
                check.add("cut_diameter_mismatch",nominal_mm=diameter)
            if _positive(choice["flute_mm"])+EPS<depth or choice["flute_mm"]>reach+EPS:
                check.add("flute_depth")
            check.capacity("max_hole_ratio",feature["depth_mm"]/diameter,low=False)
        else:
            resolution=_positive(choice["resolution_mm"])
            check.capacity("resolution_mm",resolution)
            if resolution>ref["width_mm"]*settings["fraction"]+1e-12:
                check.add("gauge_resolution")
            if d>=ref["low_mm"]-EPS:
                check.add("probe_does_not_fit_lower_limit")
            elif (ref["low_mm"]-d)/2+1e-10<settings["clearance"]:
                check.add("probe_clearance_at_lower_limit",radial_mm=(ref["low_mm"]-d)/2)
        if reach+EPS<depth:
            check.add("short_reach",required_mm=depth)
    # A coaxial translation sweeps exactly the extended cylinder for each tool stage.
    travel=depth+approach
    tool=cylinder(tip,direction,d,reach+travel)
    holder=cylinder(add(tip,direction,reach),direction,choice["holder_diameter_mm"],choice["holder_length_mm"]+travel)
    rows=[]
    for name in [target,*settings["obstacles"]]:
        for label,shape in (("tool",tool),("holder",holder)):
            measured=measure_pair(shape,scene.shapes[name])
            intentional=name==target and label=="tool" and operation in ("bore","service")
            gap=measured["distance_mm"]
            if measured["overlap_mm3"]>0:
                check.add("tool_interference",member=label,obstacle=name,volume_mm3=measured["overlap_mm3"])
            elif not intentional and gap+1e-10<settings["clearance"]:
                check.add("tool_clearance",member=label,obstacle=name,distance_mm=gap)
            elif intentional and gap>EPS:
                check.add("no_target_contact",member=label)
            rows.append(dict(member=label,obstacle=name,permitted_contact=intentional,**measured))
    return dict(result,tip_mm=tip,outward_axis=direction,travel_mm=travel,measurements=rows,
                cutting_forces_verified=False)


def _translation(scene,rule,choice,check,settings):
    fields(rule,{"seats","direction","minimum_travel_mm"})
    fields(choice,{"offsets_mm"})
    target=settings["target"]
    seats=_unique(rule["seats"],settings["obstacles"])
    axis=vector(rule["direction"],unit=True)
    offsets=[vector(v) for v in _array(choice["offsets_mm"],2,64)]
    require(offsets[0]==[0,0,0] and all(dist(a,b)>EPS for a,b in zip(offsets,offsets[1:])),"invalid removal path")
    travel=dot(axis,offsets[-1])
    if travel+EPS<_positive(rule["minimum_travel_mm"]):
        check.add("insufficient_removal")
    obstacles={name:scene.shapes[name] for name in settings["obstacles"]}
    evidence=sweep(scene.shapes[target],offsets,obstacles,settings["clearance"],settings["budget"],seats)
    if evidence["collisions"]:
        check.add("blocked_removal")
    if evidence["pending"]:
        check.add("unproven_removal",True)
    if sorted(evidence["departed"])!=sorted(seats):
        check.add("unverified_departure",True)
    return dict(evidence,travel_mm=travel,orientation="fixed")


def _bend(scene,rule,choice,check,settings):
    fields(rule,{"length_axis","thickness_axis","angle_deg","outside_legs_mm","length_tolerance_mm"})
    fields(choice,{"radius_mm","k_factor","die_opening_mm"})
    length_axis,thickness_axis=rule["length_axis"],rule["thickness_axis"]
    require(length_axis in list(AXES) and thickness_axis in list(AXES) and length_axis!=thickness_axis,
            "invalid blank axes")
    target=settings["target"]
    t=scene.feature(target,thickness_axis)["mm"]
    blank=scene.feature(target,length_axis)["mm"]
    legs=[_positive(value) for value in _array(rule["outside_legs_mm"],2,2)]
    angle=radians(_positive(rule["angle_deg"],170))
    radius=_positive(choice["radius_mm"])
    k=_positive(choice["k_factor"],1)
    opening=_positive(choice["die_opening_mm"])
    allowance=angle*(radius+k*t)
    setback=(radius+t)*tan(angle/2)
    developed=sum(legs)-2*setback+allowance
    straight=min(legs)-setback
    check.capacity("min_bend_ratio",radius/t)
    check.capacity("min_flange_mm",straight)
    if straight+EPS<opening/2:
        check.add("short_die_support")
    if abs(developed-blank)>_positive(rule["length_tolerance_mm"])+EPS:
        check.add("flat_pattern_mismatch",required_mm=developed,blank_mm=blank)
    if 2*radius>=opening:
        check.add("die_opening")
    item=scene.ledger["instances"][target]
    box=prod(scene.feature(target,k)["mm"] for k in AXES)
    if not _close(item["volume_mm3"],box):
        check.add("nonrectangular_blank",True)
    return dict(thickness_mm=t,allowance_mm=allowance,setback_mm=setback,developed_mm=developed,
                blank_mm=blank,min_straight_mm=straight,springback_verified=False)


def _weld(scene,rule,choice,check,settings):
    fields(rule,{"mate","start_mm","end_mm","face","mate_face","shear_N"})
    fields(choice,{"leg_mm","torch_diameter_mm","stand_off_mm","torch_length_mm"})
    target,mate=settings["target"],rule["mate"]
    require(mate in settings["obstacles"],"welded mate must be present")
    start,end=vector(rule["start_mm"]),vector(rule["end_mm"])
    length=dist(start,end)
    require(length>EPS,"empty weld seam")
    leg=_positive(choice["leg_mm"])
    load=_positive(rule["shear_N"])
    normals=[]
    for name,key in ((target,rule["face"]),(mate,rule["mate_face"])):
        n=plane_normal(scene.shapes[name],key,start,boundary=True)
        if n is None or plane_normal(scene.shapes[name],key,end,boundary=True)!=n:
            check.add("seam_off_face",member=name)
            return dict(length_mm=length)
        normals.append(n)
    require(abs(dot(*normals))<EPS,"fillet needs two perpendicular faces")
    pair=measure_pair(scene.shapes[target],scene.shapes[mate])
    if pair["overlap_mm3"] or pair["distance_mm"]>EPS:
        check.add("invalid_joint_fit",**pair)
    areas={}
    for name,normal in ((target,normals[1]),(mate,normals[0])):
        area=areas[name]=footprint(scene.shapes[name],start,end,[leg*x for x in normal])
        if not _close(area,length*leg):
            check.add("fillet_toe_support",member=name,actual_mm2=area,required_mm2=length*leg)
    effective=length-2*leg
    throat=leg/sqrt(2)
    stress=None
    if effective<=EPS:
        check.add("no_effective_weld")
    else:
        stress=load/(throat*effective)
        check.capacity("weld_allowable_MPa",stress,False)
    direction=[x/sqrt(2) for x in add(*normals)]
    head=cylinder(add(start,direction,_positive(choice["stand_off_mm"])),direction,
                  _positive(choice["torch_diameter_mm"]),_positive(choice["torch_length_mm"]))
    access=sweep(head,[[0,0,0],add(end,start,-1)],
                 {name:scene.shapes[name] for name in [target,*settings["obstacles"]]},
                 settings["clearance"],settings["budget"])
    if access["collisions"]:
        check.add("torch_blocked")
    if access["pending"]:
        check.add("torch_path_pending",True)
    return dict(length_mm=length,effective_mm=effective,throat_mm=throat,shear_MPa=stress,
                toe_areas_mm2=areas,joint=pair,torch=access,weld_qualification_verified=False)


METHODS=dict(fixture=_fixture,wall=_wall,bore=_axial,gauge=_axial,service=_axial,
             removal=_translation,bend=_bend,weld=_weld)

