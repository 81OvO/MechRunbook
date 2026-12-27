"""Independent B-rep, exchanged geometry, actual hole axes and placement checks."""
from itertools import combinations
from math import isclose, dist
import re

from ..agent.cli import _json
from ..solid.bundle import _kernel, shape
from ..solid.spec import require
from .model import features


def _export(k, body, name):
    # Reproducible STEP export epoch and product serial; no geometry renumbering.
    data = k.step_bytes(body)
    data,n = re.subn(rb"(?<=FILE_NAME\('Open CASCADE Shape Model',')"
                     rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?=')", b"2000-01-01T00:00:00", data)
    require(n == 1, "unexpected STEP file header")
    counter = iter(range(1,100))
    data = re.sub(rb"('Open CASCADE STEP translator [0-9.]+ )\d+(\.\d+)?'",
                  lambda m:m[1]+name.encode()+(m[2] or b"")+b"'", data)
    return re.sub(rb"(?<=NEXT_ASSEMBLY_USAGE_OCCURRENCE\(')\d+(?=')",
                  lambda m:str(next(counter)).encode(), data)


def _bores(k,body):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    rows = []
    for f in k.subshapes(body, k.TopAbs_FACE):
        f = k.TopoDS.Face(f)
        surface = BRepAdaptor_Surface(f)
        if surface.GetType() == GeomAbs_Cylinder:
            cyl = surface.Cylinder()
            axis = cyl.Axis()
            require(abs(axis.Direction().Z()) >= 1-1e-10, "hole axis")
            bounds = k.bounds(f)
            rows.append([round(v,7) for v in [axis.Location().X(),axis.Location().Y(),
                                               2*cyl.Radius(),bounds[2],bounds[5]]])
    return sorted(rows)


def exchange(model, result, files):
    k = _kernel()
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    group = TopoDS_Compound()
    builder.MakeCompound(group)
    bodies,checked = {},{}
    for part,spec in features(model).items():
        files[part+"-features.json"] = _json(spec)
        solid = shape(spec)
        step = files[part+".step"] = _export(k,solid,part)
        info = k.round_trip(solid,step)
        line = result["parts"][part]
        require(isclose(info["volume_mm3"],line["volume_mm3"],rel_tol=1e-8),part+" stock discrepancy")
        if part in ("Bridge","Foot"):
            rd = k.STEPControl_Reader()
            require(rd.ReadStream("part.step", k.BytesIO(step)) == k.IFSelect_RetDone and rd.TransferRoots()==1,
                    "cannot recover drilled axes")
            info["bores_mm"] = _bores(k,k.one_solid(rd.OneShape()))
        checked[part] = info
        for i,shift in enumerate(line["origins_mm"]):
            if any(shift):
                placed = k.make(dict(op="transform",base="local",shift=shift),dict(local=solid))
            else:
                placed = solid
            builder.Add(group,placed)
            bodies[part+str(i)] = placed
    h,t,b = model["foot_height_mm"],model["gauge_mm"],model["bolt_y_mm"]
    wanted = [[0,0,model["hole_mm"],0,t]]
    for x,y in result["bolt_xy_mm"]:
        wanted += [[x,y,6.6,0,t-6.5],[x,y,11,t-6.5,t]]
    pilots = [[0,y,diameter,z0,z1] for y in (-b,b) for diameter,z0,z1 in [(5,h-20,h-16),(6,h-16,h)]]
    for name,expected in [("Bridge",wanted),("Foot",pilots)]:
        rows = checked[name]["bores_mm"]
        require(len(rows)==len(expected) and all(dist(a,b)<1e-5 for a,b in zip(rows,sorted(expected))),
                name+" exchanged hole pattern")
    clashes = {}
    for (a,s),(b,u) in combinations(bodies.items(),2):
        common = k.BRepAlgoAPI_Common(s,u)
        require(common.IsDone(), "static overlap operation failed")
        solids = list(k.subshapes(common.Shape(),k.TopAbs_SOLID))
        if solids:
            volume = sum(k.metrics(obj)["volume_mm3"] for obj in solids)
            if volume>1e-6:
                clashes[a+"/"+b] = volume
    data = files["assembly.step"] = _export(k,group,"assembly")
    reader = k.STEPControl_Reader()
    require(reader.ReadStream("assembly.step",k.BytesIO(data))==k.IFSelect_RetDone and
            reader.TransferRoots()==1, "assembly import")
    solids = list(k.subshapes(reader.OneShape(),k.TopAbs_SOLID))
    require(len(solids)==len(bodies),"wrong assembly count")
    # Compare the full multiset of positions and stock, independent of import order.
    rows = [k.metrics(obj) for obj in solids]
    for obj in bodies.values():
        p = k.metrics(obj)
        best = min(rows,key=lambda r:dist(p["bounds_mm"],r["bounds_mm"]))
        require(dist(best["bounds_mm"],p["bounds_mm"])<1e-5 and
                dist(best["centroid_mm"],p["centroid_mm"])<1e-5 and
                isclose(best["volume_mm3"],p["volume_mm3"],rel_tol=1e-7),"wrong STEP placement")
        rows.remove(best)
    return dict(parts=checked, instances=len(bodies), home_pairs=len(bodies)*(len(bodies)-1)//2,
                interference_mm3=clashes)
