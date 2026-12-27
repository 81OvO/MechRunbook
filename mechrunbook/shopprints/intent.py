"""Schema validation and independent B-rep-to-intent checks in drawing coordinates."""
from math import dist, fsum
import re
from unicodedata import east_asian_width

from ..solid.spec import fields, require, scalar

AXES = "XYZ"
CONTROLS = {"flatness", "cylindricity", "parallelism", "perpendicularity", "position", "runout"}


def width(s):
    return sum(2 if east_asian_width(c) in "WF" else 1 for c in s)


def number(x):
    s = f"{x:.6f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def label(s, limit=24):
    require(type(s) is str and s.strip()==s and 0 < width(s) <= limit
            and s.isprintable() and all(ord(c)<65536 for c in s) and s[0] not in "=+@-", "invalid or overlong drawing label")
    return s


def axis(s):
    require(type(s) is str and s in ("X","Y","Z"), "expected X, Y or Z")
    return AXES.index(s)


def point(p):
    require(type(p) is list and len(p)==3, "expected three coordinates")
    return [scalar(v) for v in p]


def bounded(rows, n):
    require(type(rows) is list and len(rows)<=n, f"expected list of at most {n} entries")
    return rows


def _file(part):
    path=part["step"]
    require(type(path) is str and path.lower().endswith((".step",".stp"))
            and "\\" not in path and ":" not in path and len(path)<=240
            and all(s.strip(" .")==s and s and s.isprintable() for s in path.split("/")),
            "STEP must be a relative local file name or subpath")
    require(type(part["sha256"]) is str and re.fullmatch("[a-f0-9]{64}",part["sha256"]), "STEP digest")


def validate(request):
    fields(request, {"schema","units","revision","drawing","title","parts","requirements"},
           {"features","controls","instances","section","notes","exchange"})
    require(type(request["schema"]) is int and request["schema"]==1 and request["units"]=="mm",
            "expected schema 1 in mm")
    for tag,n in (("drawing",24),("title",44),("revision",10)):
        label(request[tag],n)
    parts = request["parts"]
    world = "exchange" in request
    require(type(parts) is dict and 1<=len(parts)<=72, "expected 1 to 72 part numbers")
    if world:
        source=request["exchange"]
        fields(source,{"step","sha256","revision"})
        require(source["revision"]==request["revision"] and request.get("instances"), "exchange revision or instances")
        _file(source)
    for name,part in parts.items():
        label(name)
        fields(part, {"revision"} | (set() if world else {"solid"} if "solid" in part else {"step","sha256"}), {"material"})
        require(part["revision"] == request["revision"], "part revision mismatch for "+name)
        if "material" in part:
            label(part["material"],20)
        if "step" in part:
            _file(part)
    rows = bounded(request.get("instances",[]),256)
    require(rows or (len(parts)==1 and "instances" not in request), "expected nonempty instances")
    used, ids = set(), set()
    for r in rows:
        if world:
            fields(r,{"id","part","products"},{"bounds_mm","volume_mm3","centroid_mm"})
        else:
            fields(r,{"id","part","xyz_mm"},{"basis"})
        require(label(r["id"],48) not in ids and r["part"] in parts, "duplicate or unknown instance")
        ids.add(r["id"])
        used.add(r["part"])
        if world:
            require(bounded(r["products"],128),"missing STEP product names")
            for product in r["products"]:
                label(product,96)
            if "bounds_mm" in r:
                require(len(bounded(r["bounds_mm"],6))==6, "expected six coordinates")
                for n in r["bounds_mm"]:
                    scalar(n)
            if "centroid_mm" in r:
                point(r["centroid_mm"])
            if "volume_mm3" in r:
                require(type(r["volume_mm3"]) in (int,float) and 0<r["volume_mm3"]<1e18,"volume")
            continue
        point(r["xyz_mm"])
        if "basis" in r:
            require(len(bounded(r["basis"],3))==3,"basis must contain three columns")
            x,y,z = [point(col) for col in r["basis"]]
            cross = [x[i]*y[j]-x[j]*y[i] for i,j in ((1,2),(2,0),(0,1))]
            require(dist(cross,z)<1e-9 and all(abs(dist(v,[0,0,0])-1)<1e-10 for v in (x,y,z))
                    and abs(fsum(a*b for a,b in zip(x,y)))<1e-10, "expected right-handed orthonormal basis")
    require(not rows or used==parts.keys(), "unplaced BOM entry")
    features = request.get("features",{})
    require(type(features) is dict and len(features)<=32 and not (rows and features),
            "features belong to a single part")
    datums = {}
    for key,f in features.items():
        label(key,14)
        require(type(f) is dict,"expected a feature")
        fields(f,{"kind","axis","point_mm"} | ({"side"} if f.get("kind")=="cylinder" else set()),
               {"datum","ra_um"})
        axis(f["axis"])
        point(f["point_mm"])
        require(f["kind"] in ("plane","slot") or (f["kind"]=="cylinder" and f["side"] in ("external","internal")),
                "expected a plane, through slot or cylinder with side")
        if "datum" in f:
            d = f["datum"]
            require(type(d) is str and re.fullmatch("[A-Z]",d) and d not in datums, "bad or duplicate datum")
            datums[d] = key
        if "ra_um" in f:
            require(1e-5<=scalar(f["ra_um"])<=1000, "roughness outside supported range")
    for c in bounded(request.get("controls",[]),12):
        fields(c,{"kind","mm","feature","datums"})
        kind,target = c["kind"], c["feature"]
        refs = bounded(c["datums"],3)
        require(kind in CONTROLS and 1e-6<=scalar(c["mm"])<=100 and target in features, "invalid control")
        require(len(set(refs))==len(refs) and all(d in datums and datums[d]!=target for d in refs)
                and bool(refs)==(kind not in ("flatness","cylindricity")), "datum reference mismatch")
        face = features[target]["kind"]
        require(face!="slot" and all(features[datums[d]]["kind"]!="slot" for d in refs),
                "select specific slot faces for geometric controls")
        require((kind!="flatness" or face=="plane")
                and (kind not in ("cylindricity","position","runout") or face=="cylinder"),
                "wrong control target")
    for r in bounded(request["requirements"],24):
        kind = r["kind"]
        extra = {"span":{"axis"},"diameter":{"feature"},"length":{"feature"},"distance":{"axis","between"}}
        extra.update({k:{"feature"} for k in ("slot_length","slot_width","slot_radius")})
        require(kind in extra,"unknown dimension")
        required={"id","kind","nominal_mm"}|extra[kind]
        fields(r,required|({"reference"} if kind=="slot_radius" else {"tolerance_mm"}),
               {"repeat"} if kind=="diameter" else set())
        label(r["id"],8)
        if "axis" in r:
            axis(r["axis"])
        if kind=="distance":
            pair = bounded(r["between"],2)
            require(len(pair)==2 and pair[0]!=pair[1] and all(s in features for s in pair), "bad measurement pair")
            for s in pair:
                f = features[s]
                require((f["kind"]=="plane")== (f["axis"]==r["axis"]), "incompatible distance axis")
        if kind.startswith("slot_"):
            require(r["feature"] in features and features[r["feature"]]["kind"]=="slot","expected a slot feature")
        elif "feature" in r:
            keys = [r["feature"]]+bounded(r.get("repeat",[]),31)
            require(len(set(keys))==len(keys) and all(features[k]["kind"]=="cylinder" for k in keys),
                    "expected named cylinders")
            require(len({(features[k]["side"],features[k]["axis"]) for k in keys})==1,
                    "mixed pattern")
        require(1e-5<=scalar(r["nominal_mm"])<=1e7,"invalid nominal")
        if kind=="slot_radius":
            require(r["reference"] is True and abs(float(number(r["nominal_mm"]))-r["nominal_mm"])<1e-10,
                    "slot radius is a reference dimension derived from the width")
            continue
        require(len(bounded(r["tolerance_mm"],2))==2, "invalid dimension")
        lo,hi = map(scalar,r["tolerance_mm"])
        require(lo<hi and r["nominal_mm"]+lo>0, "invalid limit interval")
        for value in (r["nominal_mm"],lo,hi):
            require(abs(float(number(value))-value)<1e-10, "use at most six decimal places")
    for note in bounded(request.get("notes",[]),5):
        label(note,54)
    if "section" in request:
        fields(request["section"],{"axis","at_mm"})
        axis(request["section"]["axis"])
        scalar(request["section"]["at_mm"])


def measure(request, body, bounds):
    from .brep import surfaces, locate
    from . import slots
    found, issues, pending = {}, [], []
    features = request.get("features",{})
    inventory = [] if request.get("instances") else list(surfaces(body))
    obrounds=slots.recognize(body,inventory,bounds)
    datums = {}
    linked=set()
    for key,f in features.items():
        try:
            row = slots.locate(obrounds,f) if f["kind"]=="slot" else locate(inventory,f)
        except ValueError as exc:
            issues.append(["REFERENCE",key,str(exc)])
            continue
        ref=tuple(row["end_faces"]) if row["kind"]=="slot" else row["face_index"]
        if ref in linked:
            issues.append(["DUPLICATE_FACE",key])
        linked.add(ref)
        if row.get("full") is False:
            pending.append(["TRIMMED_CYLINDER",key])
        if "datum" in f:
            datums[f["datum"]] = key
        found[key] = row
    seen = set()
    for c in request.get("controls",[]):
        tag = (c["kind"],c["feature"],tuple(c["datums"]))
        if tag in seen:
            issues.append(["DUPLICATE_CONTROL",c["feature"]])
        seen.add(tag)
        if c["feature"] not in found or any(d not in datums for d in c["datums"]):
            issues.append(["UNBOUND_CONTROL",c["feature"]])
            continue
        if c["kind"] in ("parallelism","perpendicularity","runout"):
            a,b = found[c["feature"]],found[datums[c["datums"][0]]]
            parallel = (a["axis"]==b["axis"]) == (a["kind"]==b["kind"])
            if parallel != (c["kind"]!="perpendicularity"):
                issues.append(["CONTROL_DIRECTION",c["feature"]])
            if c["kind"]=="runout" and (b["kind"]!="cylinder" or any(
                    abs(x-y)>1e-6 for j,(x,y) in enumerate(zip(a["center_mm"],b["center_mm"]))
                    if j!=axis(a["axis"]))):
                issues.append(["RUNOUT_AXIS",c["feature"]])
    # Independent dimensions by axis. Closing a driving chain or repeating a diameter is redundant.
    parent, diameters, ids, dims = {}, set(), set(), []
    slot_dims={key:set() for key,row in found.items() if row["kind"]=="slot"}
    locations={key:set() for key in slot_dims}
    # Keep position evidence distinct from coincident projected coordinates used
    # for chain diagnostics. A free group of slots has no origin on the stock.
    links={ax:{} for ax in AXES}
    def root(v):
        while v in parent:
            v=parent[v]
        return v
    for r in request["requirements"]:
        name,kind = r["id"],r["kind"]
        if name in ids:
            issues.append(["DUPLICATE_ID",name])
        ids.add(name)
        keys = r["between"] if kind=="distance" else (
            [r["feature"]]+r.get("repeat",[]) if "feature" in r else [])
        if not all(k in found for k in keys):
            issues.append(["UNBOUND_DIMENSION",name])
            continue
        rows = [found[k] for k in keys]
        ax = r["axis"] if "axis" in r else rows[0]["axis"]
        if kind.startswith("slot_"):
            ax=rows[0]["long_axis" if kind=="slot_length" else "width_axis"]
            if kind in slot_dims[keys[0]]:
                issues.append(["OVERDIMENSION",name])
            slot_dims[keys[0]].add(kind)
        if kind=="distance":
            a,b=keys
            links[ax].setdefault(a,set()).add(b)
            links[ax].setdefault(b,set()).add(a)
            for key in keys:
                if key in locations:
                    locations[key].add(ax)
        i = axis(ax)
        ends = []
        if kind=="slot_radius":
            actual=rows[0]["end_radii_mm"]
        elif kind=="diameter":
            actual = [row["diameter_mm"] for row in rows]
            for row in rows:
                j = row["face_index"]
                if j in diameters:
                    issues.append(["OVERDIMENSION",name])
                diameters.add(j)
        else:
            if kind=="span":
                ends = [bounds[i], bounds[i+3]]
            elif kind in ("slot_length","slot_width"):
                ends=rows[0]["length_limits_mm" if kind=="slot_length" else "side_levels_mm"]
            elif kind=="length":
                row = rows[0]
                ends = [row["center_mm"][i]+sign*row["length_mm"]/2 for sign in (-1,1)]
            else:
                ends = [(row["coordinate_mm"] if row["kind"]=="plane" else row["center_mm"][i])
                        for row in rows]
            actual = [abs(ends[1]-ends[0])]
            # Equal projected coordinates do not tie unrelated feature centres.
            nodes=[(ax,round(x,6)) for x in ends]
            if kind=="distance":
                for j,key in enumerate(keys):
                    if key in locations:
                        nodes[j]=(ax,"slot",key)
                    face=rows[j].get("face_index")
                    if any(face in slot["side_faces"] for slot in obrounds):
                        nodes[j]=(ax,"wall",face)
            if kind=="slot_length":
                nodes=[(ax,"end",keys[0],j) for j in (0,1)]
            if kind=="slot_width":
                nodes=[(ax,"wall",j) for j in rows[0]["side_faces"]]
            a,b=map(root,nodes)
            if a==b and ["OVERDIMENSION",name] not in issues:
                issues.append(["OVERDIMENSION",name])
            elif a!=b:
                parent[a]=b
        if any(abs(n-r["nominal_mm"])>1e-6 for n in actual):
            issues.append(["NOMINAL_MISMATCH",name,actual,r["nominal_mm"]])
        limits=[r["nominal_mm"]+d for d in r.get("tolerance_mm",[])]
        dims.append(dict(r,axis=ax,measured_mm=actual,ends_mm=ends,targets=keys,limits_mm=limits))
    for row in dims:
        if row["kind"]=="distance":
            walls={found[k].get("face_index") for k in row["targets"]}
            slot=next((s for s in obrounds if walls==set(s["side_faces"])),None)
            if slot:
                row["slot_profile"]=slot
        elif row["kind"]=="slot_width":
            row["slot_profile"]=found[row["feature"]]
    # A slot, its rails and its end cylinders can translate as a group.
    # A datum label on one of them cannot establish that group's position.
    profile_faces={face for profile in obrounds for face in profile["side_faces"]+profile["end_faces"]}
    def grounded(key,ax):
        seen,queue=set(),[key]
        while queue:
            here=queue.pop()
            if here in seen:
                continue
            seen.add(here)
            ref=found[here]
            if (ref["kind"]!="slot" and ref["face_index"] not in profile_faces
                    and (ref["kind"]=="plane" or "datum" in features[here])):
                return True
            queue.extend(links[ax].get(here,()))
        return False
    for key,kinds in slot_dims.items():
        for kind in sorted({"slot_width","slot_length"}-kinds):
            pending.append(["MISSING_SLOT_SIZE",key,kind])
        for ax in sorted(set(AXES)-{found[key]["axis"]}-locations[key]):
            pending.append(["MISSING_SLOT_POSITION",key,ax])
        for ax in sorted(locations[key]):
            if not grounded(key,ax):
                pending.append(["UNANCHORED_SLOT_POSITION",key,ax])
        for row in dims:
            if row["kind"]=="slot_radius" and row["feature"]==key:
                width_row=next((d for d in dims if d["kind"]=="slot_width" and d["feature"]==key),None)
                if width_row:
                    row["limits_mm"]=[d/2 for d in width_row["limits_mm"]]
                    row["derived_from"]=width_row["id"]
                    if abs(row["nominal_mm"]*2-width_row["nominal_mm"])>1e-6:
                        issues.append(["RADIUS_WIDTH_CONFLICT",key])
    if not request["requirements"]:
        pending.append(["NO_DIMENSION_REQUIREMENTS"])
    if not request.get("instances") and any("material" not in p for p in request["parts"].values()):
        pending.append(["NO_MATERIAL_REQUIREMENT"])
    coverage=dict(scope="Declared dimensions only", completeness="UNVERIFIED",
                  required=[r["id"] for r in request["requirements"]],
                  measured=[r["id"] for r in dims],
                  missing_span_axes=sorted(set(AXES)-{r["axis"] for r in dims if r["kind"]=="span"}))
    if inventory:
        coverage.update(unreferenced_full_cylinders=[
            dict(face_index=i,axis=s["axis"],diameter_mm=s["diameter_mm"],center_mm=s["center_mm"])
            for i,(s,_) in enumerate(inventory) if s.get("full") and i not in diameters],
            partial_or_oblique_faces=[i for i,(s,_) in enumerate(inventory)
                                       if s.get("full") is False or s.get("axis") is None])
    if obrounds:
        coverage["slots"]=obrounds
        coverage["unreferenced_slots"]=[s["center_mm"] for s in obrounds if tuple(s["end_faces"]) not in linked]
        identified={i for s in obrounds for i in s["end_faces"] if tuple(s["end_faces"]) in linked}
        coverage["partial_or_oblique_faces"]=[i for i in coverage["partial_or_oblique_faces"] if i not in identified]
    return found,dims,issues,pending,coverage,inventory

