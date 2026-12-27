"""STEP assembly with stable product names and measurements from re-imported components."""
from math import dist, isclose
import re

from ..agent.cli import _digest
from ..api import digest
from ..solid.bundle import _kernel
from ..solid.spec import require
from .geometry import bodies, static
from .sections import clamps


def _named_step(k, assembly, labels):
    # The OCCT translator numbers products and occurrences across exports in
    # the same process. Normalize these records only. Preserve all geometry.
    data, count = re.subn(rb"(?<=FILE_NAME\('Open CASCADE Shape Model',')"
                          rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?=')",
                          b"2000-01-01T00:00:00", k.step_bytes(assembly))
    require(count == 1, "unrecognized STEP header")
    names = [b"reducer"]+[name.encode("ascii") for name in labels]

    def product(match):
        index = int(match[1] or 0)
        require(index < len(names), "unexpected product index")
        name = names[index]
        return b"PRODUCT('"+name+b"',\n  '"+name+b"','',("+match[2]+b"))"

    data, count = re.subn(rb"PRODUCT\('Open CASCADE STEP translator [0-9.]+ \d+(?:\.(\d+))?',\s*"
                          rb"'Open CASCADE STEP translator [0-9.]+ [0-9.]+',\s*'',\s*\((#\d+)\)\)",
                          product,data)
    require(count == len(names), "unexpected STEP product graph")
    numbers = iter(range(1,len(names)))
    data,count = re.subn(rb"(?<=NEXT_ASSEMBLY_USAGE_OCCURRENCE\(')\d+(?=')",
                         lambda m:str(next(numbers,0)).encode(),data)
    require(count == len(labels), "incomplete occurrence graph")
    return data


def _cylinders(k, body):
    """Return cylinder axis, transverse centre, diameter, and axial extents."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    rows = []
    for face in k.subshapes(body,k.TopAbs_FACE):
        surface = BRepAdaptor_Surface(k.TopoDS.Face(face))
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surface.Cylinder()
        axis = cyl.Axis()
        direction = axis.Direction().Coord()
        origin = axis.Location().Coord()
        i = max(range(3),key=lambda n:abs(direction[n]))
        require(abs(direction[i]) > 1-1e-10, "unexpected cylinder axis")
        bounds = k.bounds(face)
        row = [v for j,v in enumerate(origin) if j != i]+[2*cyl.Radius(),bounds[i],bounds[i+3]]
        rows.append((i, [round(v,8) for v in row]))
    return rows


def _holes(k, plan, measured):
    def find(rows, axis, expected):
        hits = [row for i,row in rows if i == axis and dist(row,expected) < 1e-5]
        require(len(hits) == 1, f"exchanged bore missing or ambiguous {expected}")
        return hits[0]

    case = {name:_cylinders(k,measured[name]) for name in ("case_lower","case_upper")}
    seats = []
    for seat in plan["bearing_seats"]:
        x, z, d = seat["x_mm"], seat["z_mm"], seat["diameter_mm"]
        lip = [14,20] if z[0] == 0 else [z[0]-6,z[0]]
        for name,rows in case.items():
            seats.append(dict(case=name, id=seat["id"],
                seat_mm=find(rows,2,[x,0,d,*z]),
                shoulder_mm=find(rows,2,[x,0,seat["shoulder_diameter_mm"],*lip])))
    mounting = []
    for hole in plan["mounting_holes"]:
        x,y,z = hole["origin_mm"]
        d,t = hole["diameter_mm"],hole["depth_mm"]
        if plan["mount"] == "foot":
            mounting.append(find(case["case_lower"],1,[x,z,d,y,y+t]))
        else:
            mounting.append(find(case["case_lower" if y < 0 else "case_upper"],2,[x,y,d,z-t,z]))
    covers = {}
    for cover in plan["covers"]:
        rows = _cylinders(k,measured[cover["id"]])
        z = cover["origin_mm"][2]
        span = sorted([z,z+cover["direction"][2]*cover["thickness_mm"]])
        covers[cover["id"]] = [find(rows,2,[x,y,cover["bolt_hole_mm"],*span])
                                for x,y in cover["bolt_xy_mm"]]
    return dict(split_seats=seats, mounting_holes_mm=mounting, cover_holes_mm=covers,
                order="transverse coordinates, diameter, min and max along bore axis")


def _readback(k, plan, data, originals):
    reader = k.STEPControl_Reader()
    require(reader.ReadStream("assembly.step",k.BytesIO(data)) == k.IFSelect_RetDone and
            reader.NbRootsForTransfer() == 1 and reader.TransferRoots() == 1, "STEP assembly transfer")
    transfer = reader.WS().TransferReader()
    imported, by_instance = {}, {name:[] for name in plan["parts"]}
    for body in k.subshapes(reader.OneShape(), k.TopAbs_SOLID):
        # Resolve the product through the actual occurrence, never by iteration index.
        link = transfer.EntityFromShapeResult(body,1)
        require(link is not None and hasattr(link,"RelatedProductDefinition"), "missing STEP occurrence")
        label = link.RelatedProductDefinition().Formation().OfProduct().Name().ToCString()
        require(label in originals and label not in imported, "unknown or duplicate STEP part "+label)
        require(k.BRepCheck_Analyzer(body).IsValid(), "invalid STEP topology "+label)
        before, after = k.metrics(originals[label]), k.metrics(body)
        require(dist(before["bounds_mm"],after["bounds_mm"]) < 2e-5 and
                dist(before["centroid_mm"],after["centroid_mm"]) < 2e-5 and
                isclose(before["volume_mm3"],after["volume_mm3"],rel_tol=1e-7), "STEP placement "+label)
        imported[label] = body
        by_instance[label.split("__")[0]].append((label,after))
    require(imported.keys() == originals.keys(), "STEP solid inventory")
    instances = []
    for name,components in by_instance.items():
        boxes = [p["bounds_mm"] for _,p in components]
        bounds = [(min if i<3 else max)(b[i] for b in boxes) for i in range(6)]
        volume = sum(p["volume_mm3"] for _,p in components)
        center = [sum(p["centroid_mm"][i]*p["volume_mm3"] for _,p in components)/volume for i in range(3)]
        part = plan["parts"][name]
        instances.append(dict(id=name, kind=part["kind"], solids=len(components),
            products=sorted(label for label,_ in components),
            spec_sha256=digest(dict(detail=plan["detail"], spec=part["spec"], drill=part.get("drill",[]))),
            origin_mm=part["origin_mm"], rotation_x_deg=part["rotation_x_deg"],
            bounds_mm=[round(v,7) for v in bounds], centroid_mm=[round(v,7) for v in center],
            volume_mm3=round(volume,7)))
    checks = _holes(k,plan,imported)
    checks["axial_section_samples"] = clamps(k,plan,imported)
    return instances, checks


def exchange(plan):
    k = _kernel()
    assembly, grouped, originals = bodies(k,plan)
    bounds = {name:k.bounds(obj) for name,obj in grouped.items()}
    geometry = static(k, grouped, bounds)
    data = _named_step(k, assembly, originals)
    instances, holes = _readback(k, plan, data, originals)
    geometry.update(ocp=k.OCP.__version__, readback="MATCH", measured=holes, step_sha256=_digest(data),
                    instances=len(instances), solids=len(originals))
    return data, instances, geometry
