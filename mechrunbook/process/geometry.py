"""Offline B-rep measurements in part coordinates and the zero-pose model datum."""
from math import dist, fsum, hypot, isfinite

from .. import machine, solid
from ..assembly.motion import _add as add, _cross as cross, _oriented
from ..machine.expressions import number
from ..solid.spec import require


EPS = 1e-7
AXES = "XYZ"


def dot(a,b):
    return fsum(x*y for x,y in zip(a,b))


def vector(values, *, unit=False):
    require(type(values) is list and len(values)==3 and all(abs(number(x))<=1e7 for x in values),
            "expected three finite coordinates")
    if unit:
        require(abs(hypot(*values)-1)<=1e-9,"expected unit direction")
    return values


def translate(body,delta):
    from ..assembly.collision import place
    return place(body,[delta,[[1,0,0],[0,1,0],[0,0,1]]])


def cylinder(point,axis,diameter,length):
    from ..solid import kernel as k
    require(min(length,diameter)>10*EPS,"tool geometry below kernel scale")
    return k.BRepPrimAPI_MakeCylinder(k.gp_Ax2(k.gp_Pnt(*point),k.gp_Dir(*axis)),diameter/2,length).Shape()


def measure_pair(a,b):
    """Moving and fixed solids. Recheck overlaps and tangency independently of AABBs."""
    from ..assembly.collision import _overlap
    from ..solid import kernel as k
    probe = k.BRepExtrema_DistShapeShape(a,b)
    require(probe.IsDone(),"solid distance failed")
    gap = probe.Value()
    require(isfinite(gap) and gap >= 0,"invalid distance")
    volume = _overlap(a,b) if gap <= EPS else 0.
    return dict(distance_mm=gap,overlap_mm3=volume)


def trace(body, point, axis):
    """Resolve all material intervals of the specified line through a solid."""
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.gp import gp_Lin, gp_Pnt, gp_Dir
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON
    from ..solid import kernel as k
    bounds=k.bounds(body)
    length=max(dist(point,bounds[:3]),dist(point,bounds[3:]))*2+1
    probe=IntCurvesFace_ShapeIntersector()
    probe.Load(body,EPS)
    probe.Perform(gp_Lin(gp_Pnt(*point),gp_Dir(*axis)),-length,length)
    require(probe.IsDone(),"line-solid intersection failed")
    values=[]
    for value in sorted(probe.WParameter(i+1) for i in range(probe.NbPnt())):
        if not values or value-values[-1]>EPS:
            values.append(value)
    sections=[]
    previous=False
    for a,b in zip(values,values[1:]):
        middle=add(point,axis,(a+b)/2)
        state=BRepClass3d_SolidClassifier(body,gp_Pnt(*middle),EPS).State()
        if state==TopAbs_ON or previous==(state==TopAbs_IN):
            return dict(resolved=False,reason="grazing_ray",intervals_mm=[])
        previous=state==TopAbs_IN
        if state==TopAbs_IN:
            sections.append([a,b])
    return dict(resolved=bool(sections) and previous,intervals_mm=sections,
                minimum_mm=min((b-a for a,b in sections),default=None))


def footprint(body,start,end,offset):
    """Common area of an outer-plane rectangular weld toe against real supporting material."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from ..solid import kernel as k
    polygon=BRepBuilderAPI_MakePolygon()
    for point in (start,end,add(end,offset),add(start,offset)):
        polygon.Add(k.gp_Pnt(*point))
    polygon.Close()
    require(polygon.IsDone(),"cannot form weld footprint")
    face=k.BRepBuilderAPI_MakeFace(polygon.Wire())
    require(face.IsDone(),"cannot form weld face")
    cut=k.BRepAlgoAPI_Common(face.Face(),body)
    require(cut.IsDone() and not cut.Shape().IsNull(),"cannot intersect weld face")
    props=k.GProp_GProps()
    k.BRepGProp.SurfaceProperties_s(cut.Shape(),props)
    require(isfinite(props.Mass()) and props.Mass()>=0,"invalid contact area")
    return props.Mass()


def plane_normal(body,key,point, *, boundary=False):
    """Locate a support on the specified actual exterior plane, excluding voids."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON
    from OCP.TopoDS import TopoDS
    from ..solid import kernel as k
    require(type(key) is str and len(key)==2 and key[0] in AXES and key[1] in "+-","expected signed datum axis")
    axis=AXES.index(key[0])
    bounds=k.bounds(body)
    if abs(point[axis]-bounds[axis+(3 if key[1]=="+" else 0)])>EPS:
        return None
    p=k.gp_Pnt(*point)
    for element in k.subshapes(body,k.TopAbs_FACE):
        face=TopoDS.Face(element)
        surface=BRepAdaptor_Surface(face)
        if surface.GetType()!=GeomAbs_Plane:
            continue
        plane=surface.Plane()
        if plane.Distance(p)>EPS or abs(abs(plane.Axis().Direction().Coord()[axis])-1)>1e-10:
            continue
        state=BRepClass_FaceClassifier(face,p,EPS).State()
        if state==TopAbs_IN or boundary and state==TopAbs_ON:
            return [(1 if key[1]=="+" else -1) if j==axis else 0 for j in range(3)]
    return None


def contact_rank(rows):
    """Rank of frictionless normal constraints with scaled moment arms."""
    values=[list(row) for row in rows]
    r=0
    for col in range(6):
        if r==len(values):
            break
        k=max(range(r,len(values)),key=lambda i:abs(values[i][col]))
        if abs(values[k][col])<1e-9:
            continue
        values[r],values[k]=values[k],values[r]
        scale=values[r][col]
        values[r]=[v/scale for v in values[r]]
        for i in range(r+1,len(values)):
            values[i]=[a-values[i][col]*b for a,b in zip(values[i],values[r])]
        r+=1
    return r


def _depart(a,b,direction):
    from ..solid import kernel as k
    u,v=k.bounds(a),k.bounds(b)
    return any(all(abs(direction[j])<=EPS for j in range(3) if j!=i) and
               ((u[i]>=v[i+3]-EPS and direction[i]>EPS) or
                (v[i]>=u[i+3]-EPS and direction[i]<-EPS)) for i in range(3))


def sweep(body,path,obstacles,clearance,budget,seats=()):
    """Adaptive continuous translation test using a one-Lipschitz distance bound."""
    checked, witnesses, pending, departed=0,[],[],[]
    for name,fixed in sorted(obstacles.items()):
        for j,(a,b) in enumerate(zip(path,path[1:])):
            if checked+2>budget:
                pending.append(dict(obstacle=name,segment=j,reason="budget"))
                return dict(checks=checked,collisions=witnesses,pending=pending,departed=departed)
            first=measure_pair(translate(body,a),fixed)
            last=measure_pair(translate(body,b),fixed)
            checked+=2
            if (j==0 and name in seats and _depart(translate(body,a),fixed,add(b,a,-1))
                    and not first["overlap_mm3"] and first["distance_mm"]<=EPS
                    and not last["overlap_mm3"] and last["distance_mm"]>=clearance+EPS):
                departed.append(name)
                continue
            blocked=[dict(obstacle=name,segment=j,offset_mm=p,**sample)
                     for p,sample in ((a,first),(b,last))
                     if sample["overlap_mm3"] or sample["distance_mm"]<clearance-EPS]
            if blocked:
                witnesses.extend(blocked)
                continue
            stack=[(a,b,0)]
            while stack:
                if checked>=budget:
                    pending.append(dict(obstacle=name,segment=j,reason="budget"))
                    return dict(checks=checked,collisions=witnesses,pending=pending,departed=departed)
                p,q,depth=stack.pop()
                middle=[(x+y)/2 for x,y in zip(p,q)]
                sample=measure_pair(translate(body,middle),fixed)
                checked+=1
                half=dist(p,q)/2
                if sample["distance_mm"]>half+clearance+EPS and not sample["overlap_mm3"]:
                    continue
                if sample["overlap_mm3"] or sample["distance_mm"]<clearance-EPS:
                    witnesses.append(dict(obstacle=name,segment=j,offset_mm=middle,**sample))
                    break
                if depth>=22 or half<=EPS:
                    pending.append(dict(obstacle=name,segment=j,reason="contact_or_precision",offset_mm=middle))
                    break
                stack.extend([(middle,q,depth+1),(p,middle,depth+1)])
    return dict(checks=checked,collisions=witnesses,pending=pending,departed=departed)


class Scene:
    def __init__(self,raw):
        self.ledger=machine.model(raw)
        from ..assembly.collision import place
        from ..drawing.projection import _cylinders
        from ..solid import kernel as k
        self.shapes={}
        self.parts={}
        self.features={}
        for key,part in sorted(raw["parts"].items()):
            body=self.parts[key]=solid.shape(part["solid"])
            values={}
            bounds=k.bounds(body)
            for i,axis in enumerate(AXES):
                values[axis]=dict(kind="extent",mm=bounds[i+3]-bounds[i])
            for i,row in enumerate(_cylinders(body),1):
                if row["axis"] is None or abs(row["angle_span_deg"]-360)>1e-6:
                    continue
                direction=AXES.index(row["axis"])
                ends=sorted(row["axis_endpoints_mm"],key=lambda p:p[direction])
                values[f"C{i}.D"]=dict(kind=row["side"],mm=row["diameter_mm"],ends_mm=ends,
                                         depth_mm=dist(*ends),axis=row["axis"])
            self.features[key]=values
        for instance,row in self.ledger["instances"].items():
            self.shapes[instance]=place(self.parts[row["part"]],[row["xyz_mm"],row["basis"]])

    def feature(self,name,ref):
        part=self.ledger["instances"][name]["part"]
        require(ref in self.features[part],"unresolved geometry reference "+str(ref))
        return self.features[part][ref]

    def position(self,name,point):
        row=self.ledger["instances"][name]
        return add(row["xyz_mm"],_oriented(row["basis"],point))

