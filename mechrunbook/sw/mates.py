"""Compose instance-specific native mates. No session lookup or CAD calls here."""

from copy import deepcopy
from hashlib import sha256
import json
from math import atan2, hypot, isfinite, pi
from pathlib import Path
import re

from .. import __version__
from ..artifacts import _read, decode
from . import radial_cam
from .files import MAX_BYTES, _stream, copy_set
from .geometry import plate
from .validation import fields, identifier, local, new_output, number, require


COMMANDS = {
    "mate-list": "sw mate-list REQUEST : inspect requested instances and mate pairs",
    "mate-add": "sw mate-add REQUEST (--instance NEW [--part PART] | --mate STEP) [--out NEW_DIR] : append to a copy",
    "mate-resolve": "sw mate-resolve REQUEST --catalog FILE [--mate STEP] : match exactly one face or edge per reference",
    "mate-prepare": "sw mate-prepare REQUEST --out NEW_DIR : stage a discover or assemble job",
}
LENGTH = 1e-5
DIRECTION = 1e-6
LIMIT = 100000
JOB_LIMIT = 1 << 20
PART_LIMIT = 192
MATE_LIMIT = 512
KINDS = {
    "coincident": ("alignment",),
    "parallel": ("alignment",),
    "concentric": ("alignment",),
    "concentric_locked": ("alignment",),
    "distance": ("alignment", "distance_mm", "flip"),
    "limit_distance": ("alignment", "distance_mm", "flip", "min_mm", "max_mm"),
    "gear": ("numerator", "denominator", "reverse"),
    "worm_gear": ("numerator", "denominator", "reverse"),
    "rack_pinion": ("pitch_diameter_mm", "reverse"),
    "cam_follower": (),
}
TRANSMISSIONS = ("gear","worm_gear","rack_pinion","cam_follower")
CONCENTRIC = ("concentric","concentric_locked")


def _result(op, status, **details):
    details.setdefault("native_direction_verified", False)
    return dict(schema=1, version=__version__, tool="sw "+op, operation=op, status=status,
                native_status="NOT_RUN", mode="offline", cad_verified=False,
                client_drag_verified=False, engineering_release=False, **details)


def _digest(value):
    require(type(value) is str and re.fullmatch("[a-f0-9]{64}", value),
            "expected lowercase SHA-256")


def _positive(obj, field, high=LIMIT):
    require(number(obj[field], field, 0, high) > 0, field+" must be positive")


def _vector(x, size=3, bound=LIMIT):
    require(type(x) is list and len(x) == size, f"expected vector of {size} numbers")
    for value in x:
        number(value, "coordinate", -bound, bound)


def _dot(a, b):
    return sum(x*y for x,y in zip(a,b))


def _cross(a, b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]


def _delta(a, b):
    return [x-y for x,y in zip(a,b)]


def _pose(item):
    _vector(item["origin_mm"])
    r = item["rotation"]
    _vector(r, 9, 1)
    a, b, c = r[:3], r[3:6], r[6:]
    require(all(abs(hypot(*x)-1) <= 1e-8 for x in (a,b,c)) and
            abs(_dot(a,b)) <= 1e-8 and hypot(*_delta(_cross(a,b),c)) <= 1e-8, "expected right-handed rigid transform")


def _local_ref(ref, instances, *, catalog=False):
    require(type(ref) is dict and ref.get("surface") in ("plane","cylinder","line","cam_path"),
            "expected plane, cylinder, cam path or straight edge reference")
    keys = ["instance","point_mm","direction","surface"]
    if catalog:
        keys.extend(("key","file"))
    if ref["surface"] == "line":
        keys.append("length_mm")
    elif catalog or (ref["surface"]!="cam_path" and "area_mm2" in ref):
        keys.append("area_mm2")
    if ref["surface"] == "cylinder":
        keys.append("radius_mm")
    fields(ref, *keys)
    ident = identifier(ref["instance"])
    require(ident in instances, "unknown instance "+ident)
    if catalog:
        require(ref["file"] == instances[ident]["file"], "catalog part mismatch on "+ident)
        require(type(ref["key"]) is str and ref["key"].strip(), "empty face key")
    if "area_mm2" in ref:
        _positive(ref, "area_mm2", 1e12)
    if "radius_mm" in ref:
        _positive(ref, "radius_mm")
    if "length_mm" in ref:
        _positive(ref, "length_mm")
    _vector(ref["point_mm"])
    _vector(ref["direction"], 3, 1)
    require(abs(hypot(*ref["direction"])-1) <= 1e-8, "unit reference direction required")


def _other_end(edge):
    return [p+edge["length_mm"]*n for p,n in zip(edge["point_mm"],edge["direction"])]


def _matches(ref, face):
    # Cylinder axes are unoriented. Plane normals are the outward part normals.
    if ref["surface"] != face["surface"] or ref["instance"] != face["instance"]:
        return False
    if "area_mm2" in ref and "area_mm2" in face:
        if abs(ref["area_mm2"]-face["area_mm2"]) > max(LENGTH, ref["area_mm2"]*1e-7):
            return False
    a, b = ref["direction"], face["direction"]
    p = _delta(ref["point_mm"], face["point_mm"])
    if ref["surface"] == "line":
        if abs(ref["length_mm"]-face["length_mm"]) > LENGTH or hypot(*_cross(a,b)) > DIRECTION:
            return False
        # Direction in the recipe defines the nominal positive stroke. The same
        # physical edge may be enumerated with its vertices in the opposite order.
        q, r = _other_end(ref), _other_end(face)
        return ((hypot(*p)<=LENGTH and hypot(*_delta(q,r))<=LENGTH) or
                (hypot(*_delta(ref["point_mm"],r))<=LENGTH and hypot(*_delta(q,face["point_mm"]))<=LENGTH))
    if ref["surface"] == "cam_path":
        return hypot(*p)<=LENGTH and hypot(*_delta(a,b))<=DIRECTION
    if ref["surface"] == "plane":
        return _dot(a,b) > 0 and hypot(*_cross(a,b)) <= DIRECTION and abs(_dot(p,a)) <= LENGTH
    return (abs(ref["radius_mm"]-face["radius_mm"]) <= LENGTH and
            hypot(*_cross(a,b)) <= DIRECTION and hypot(*_cross(p,a)) <= LENGTH)


def _plate_faces(name, shape):
    # Analytic precheck only. The host must still resolve the physical faces.
    w, h, t = (shape[k+"_mm"] for k in ("width","height","thickness"))
    disk=shape.get("profile")=="disk"
    radial=shape.get("profile")=="radial_cam"
    area=pi*(w/2)**2 if disk else w*h
    if radial:
        area,perimeter = radial_cam.dimensions(shape)
        yield dict(instance=name,surface="cam_path",direction=[0,0,1],
                   point_mm=[w/2,w/2,0],area_mm2=perimeter*t)
    if disk:
        yield dict(instance=name,surface="cylinder",direction=[0,0,1],radius_mm=w/2,
                   point_mm=[w/2,w/2,0],area_mm2=pi*w*t)
    for hole in shape["holes"]:
        r = hole["diameter_mm"]/2
        area -= pi*r*r
        yield dict(instance=name, surface="cylinder", direction=[0,0,1], radius_mm=r,
                   point_mm=[hole["x_mm"],hole["y_mm"],0], area_mm2=2*pi*r*t)
    for i, length, size in ((0,w,h*t),(1,h,w*t),(2,t,area)):
        if (disk or radial) and i!=2:
            continue
        for sign in (-1,1):
            point, normal = [0,0,0], [0,0,0]
            point[i], normal[i] = length if sign > 0 else 0, sign
            yield dict(instance=name, surface="plane", direction=normal, point_mm=point, area_mm2=size)


def _plate_edges(name, shape):
    """Twelve finite box edges. Disk seams and circular hole rims are not straight stock edges."""
    if shape.get("profile") in ("disk","radial_cam"):
        return
    dims = [shape[k+"_mm"] for k in ("width","height","thickness")]
    for i, length in enumerate(dims):
        j,k = (i+1)%3, (i+2)%3
        for u in (0,dims[j]):
            for v in (0,dims[k]):
                p,n = [0,0,0],[0,0,0]
                p[j],p[k],n[i] = u,v,1
                yield dict(instance=name, surface="line", point_mm=p, direction=n, length_mm=length)


def _world(ref, item):
    # Rows are the three local basis vectors expressed in assembly space.
    rows = item["rotation"]

    def rotate(x):
        return [_dot(x, rows[j::3]) for j in range(3)]

    p = [x+y for x,y in zip(rotate(ref["point_mm"]), item["origin_mm"])]
    normal = rotate(ref["direction"])
    length = hypot(*normal)
    return p, [x/length for x in normal]


def _cam_geometry(step, instances, parts):
    """Use finite generated solids. Axis points need not lie on an end face."""
    path = step["a"]["surface"]=="cam_path"
    disks = []
    for side in ("a","b"):
        ref = step[side]
        name = ref["instance"]
        body = instances[name]
        shape = parts[body["file"]].get("plate")
        if path and side=="a":
            require(shape is not None and shape.get("profile")=="radial_cam",
                    "cam_path requires a generated radial cam")
            profile = shape
            half = shape["width_mm"]/2
            outer = dict(instance=name,surface="cam_path",direction=[0,0,1],point_mm=[half,half,0])
            require(_matches(ref,outer), "expected the generated radial cam path")
            center,axis = _world(outer,body)
            disks.append((center,axis,None,shape["thickness_mm"]))
            continue
        require(shape is not None and shape.get("profile")=="disk",
                f"{step['id']}.{side} requires a generated disk")
        radius = shape["width_mm"]/2
        outer = dict(surface="cylinder",instance=name,radius_mm=radius,
                     point_mm=[radius,radius,0],direction=[0,0,1])
        require(_matches(ref,outer), f"{step['id']}.{side} must reference the outer cylinder")
        center, axis = _world(outer,body)
        disks.append((center,axis,radius,shape["thickness_mm"]))
    (p,n,ra,ta),(q,m,rb,tb) = disks
    require(hypot(*_cross(n,m))<=DIRECTION, "cam and follower axes must be parallel")
    delta = _delta(q,p)
    offset = _dot(delta,n)
    span = sorted((offset,offset+tb*_dot(n,m)))
    require(min(ta,span[1])-max(0,span[0])>LENGTH, "cam and follower need axial overlap")
    radial = _delta(delta,[offset*x for x in n])
    distance = hypot(*radial)
    if path:
        rotation = instances[step["a"]["instance"]]["rotation"]
        x,y = rotation[:3],rotation[3:6]
        angle = atan2(_dot(delta,x),_dot(delta,y))
        pitch,slope = radial_cam.pitch_at(profile["pitch_mm"],angle)
        require(abs(rb-profile["roller_radius_mm"])<=LENGTH and
                abs(step["b"]["radius_mm"]-profile["roller_radius_mm"])<=LENGTH,
                "radial cam needs the design roller radius")
        require(abs(distance-pitch)<=LENGTH, "roller center must lie on the radial cam pitch curve")
        nx,ny = radial_cam.normal(angle,pitch,slope)
        return p,n,q,m,[nx*u+ny*v for u,v in zip(x,y)]
    require(abs(distance-ra-rb)<=LENGTH, "cam and follower require external tangency")
    return p,n,q,m,[x/distance for x in radial]


def _initial(step, instances):
    kind, a, b = step["kind"], step["a"], step["b"]
    pa, na = _world(a, instances[a["instance"]])
    pb, nb = _world(b, instances[b["instance"]])
    v = _delta(pa,pb)
    msg = "initial geometry does not satisfy "+step["id"]
    if kind == "worm_gear":
        require(abs(_dot(na,nb))<=DIRECTION, msg+" (worm axes must be perpendicular)")
        normal = _cross(na,nb)
        require(abs(_dot(normal,v))>LENGTH*hypot(*normal), msg+" (worm axes must not intersect)")
        return
    if kind == "rack_pinion":
        require(abs(_dot(na,nb)) <= DIRECTION, msg+" (rack edge must be perpendicular to pinion axis)")
        return
    require(hypot(*_cross(na,nb)) <= DIRECTION, msg+" (directions)")
    if kind=="cam_follower":
        if a["surface"]=="cam_path":
            return  # Pitch and stock are checked in _cam_geometry.
        # The pair of selected cylinders and the actual disk solids must
        # independently satisfy tangency, including after catalog resolution.
        require(abs(hypot(*_cross(v,na))-a["radius_mm"]-b["radius_mm"])<=LENGTH,
                msg+" (external tangency)")
    elif kind=="gear" or kind in CONCENTRIC:
        gap = hypot(*_cross(v,na))
        require(gap <= LENGTH if kind in CONCENTRIC else gap > LENGTH, msg+" (axes)")
    else:
        require((_dot(na,nb) > 0) == (step["alignment"] == "aligned"), msg+" (alignment)")
        if kind != "parallel":
            require(abs(abs(_dot(na,v))-step.get("distance_mm",0)) <= LENGTH, msg+" (distance)")


def _mate(step, instances, known_faces, definitions):
    require(type(step) is dict and type(step.get("kind")) is str and step["kind"] in KINDS,
            "unsupported mate kind")
    kind = step["kind"]
    fields(step, "id", "kind", "a", "b", *KINDS[kind])
    name = identifier(step["id"])
    for side in ("a","b"):
        ref = step[side]
        _local_ref(ref, instances)
        surface = "cylinder" if kind in CONCENTRIC or kind in TRANSMISSIONS else "plane"
        if kind=="cam_follower" and side=="a" and ref["surface"]=="cam_path":
            surface = "cam_path"
        if kind=="rack_pinion" and side=="a":
            surface = "line"
        require(ref["surface"] == surface, f"{name}.{side} requires {surface}")
        if ref["instance"] in known_faces:
            hits = sum(_matches(ref,f) for f in known_faces[ref["instance"]])
            require(hits == 1, f"{name}.{side} has {hits} matches on generated plate")
    require(step["a"]["instance"] != step["b"]["instance"], name+" needs two different instances")
    if kind in ("gear","worm_gear"):
        if kind=="worm_gear":
            for ref in (step["a"],step["b"]):
                require(max(ref["direction"],key=abs)>0, "use canonical positive local worm axis")
            require(type(step["numerator"]) is int and type(step["denominator"]) is int,
                    "worm starts and wheel teeth must be integer counts")
        for key in ("numerator","denominator"):
            _positive(step,key,1e6)
        ratio = step["numerator"]/step["denominator"]
        require(isfinite(ratio) and ratio > 0, "invalid gear ratio")
    elif kind == "cam_follower":
        _cam_geometry(step,instances,definitions)
    elif kind == "rack_pinion":
        _positive(step,"pitch_diameter_mm",10000)
        require(step["pitch_diameter_mm"]*.001 > 0, "unrepresentable pitch diameter in metres")
    else:
        require(step["alignment"] in ("aligned","opposed"), "unsupported alignment on "+name)
    for flag in ("reverse","flip"):
        if flag in step:
            require(type(step[flag]) is int and step[flag] in (0,1), flag+" must be integer 0 or 1")
    if "distance_mm" in step:
        _positive(step,"distance_mm")
    if kind == "limit_distance":
        low = number(step["min_mm"], "min_mm", 0, LIMIT)
        high = number(step["max_mm"], "max_mm", 0, LIMIT)
        require(low < high and low <= step["distance_mm"] <= high, "invalid distance interval")
    _initial(step,instances)


def _validate(request, *, draft=False, diagnose=False):
    require(type(request) is dict, "expected request object")
    fields({"source_dir":None, **request}, "schema","operation","name","base","parts",
           "instances","mates","source_dir")
    require(type(request["schema"]) is int and request["schema"] == 1, "expected schema 1")
    require(request["operation"] in ("discover","assemble"), "expected discover or assemble")
    discovering = request["operation"] == "discover"
    name = identifier(request["name"])
    parts, bodies, mates = request["parts"], request["instances"], request["mates"]
    require(type(parts) is list and 1 <= len(parts) <= PART_LIMIT, f"expected 1..{PART_LIMIT} parts")
    require(type(bodies) is list and (1 if discovering else 2) <= len(bodies) <= PART_LIMIT,
            f"expected up to {PART_LIMIT} instances, at least two for assembly")
    require(type(mates) is list and (len(mates) == 0 if discovering else 1 <= len(mates) <= MATE_LIMIT),
            f"discover needs no mates, assemble needs 1..{MATE_LIMIT} mates")
    definitions, files = {}, {name.lower()}
    for part in parts:
        require(type(part) is dict and type(part.get("file")) is str and part["file"].endswith(".SLDPRT"),
                "expected <identifier>.SLDPRT")
        file = part["file"]
        stem = identifier(file[:-7])
        require(stem.lower() not in files, "duplicate part or assembly name "+stem)
        files.add(stem.lower())
        if "sha256" in part:
            fields(part,"file","sha256")
            _digest(part["sha256"])
        else:
            fields(part,"file","plate")
            shape=part["plate"]
            require(type(shape) is dict, "stock object required")
            radial = shape.get("profile")=="radial_cam"
            disk = shape.get("profile")=="disk"
            require("profile" not in shape or disk or radial, "unknown stock profile")
            extra = ("profile","pitch_mm","roller_radius_mm") if radial else ("profile",)
            if radial:
                require(all(k in shape for k in extra), "missing radial cam data")
            dims={k:v for k,v in shape.items() if k not in extra}
            fields(dims,"width_mm","height_mm","thickness_mm","holes")
            plate(dict(dims, name=stem))
            if radial:
                radial_cam.dimensions(shape)
            if disk:
                r=dims["width_mm"]/2
                require(dims["height_mm"]==dims["width_mm"],"disk width and height must equal diameter")
                for h in dims["holes"]:
                    require(hypot(h["x_mm"]-r,h["y_mm"]-r)+h["diameter_mm"]/2 < r-1e-8,
                            "hole intersects disk boundary")
        definitions[file] = part
    if "source_dir" in request:
        require(type(request["source_dir"]) is str and request["source_dir"].strip()
                and any("sha256" in p for p in parts), "source_dir only for imported parts")
    instances, known_faces = {}, {}
    edges = any(isinstance(s,dict) and s.get("kind")=="rack_pinion" for s in mates)
    ids = set()
    for item in bodies:
        fields(item,"id","file","origin_mm","rotation")
        ident = identifier(item["id"])
        require(ident.lower() not in ids, "duplicate instance "+ident)
        ids.add(ident.lower())
        require(type(item["file"]) is str and item["file"] in definitions, "unknown part for "+ident)
        _pose(item)
        instances[ident] = item
        part = definitions[item["file"]]
        if "plate" in part and mates:
            known_faces[ident] = list(_plate_faces(ident,part["plate"]))
            if edges:
                known_faces[ident].extend(_plate_edges(ident,part["plate"]))
    require(set(definitions) == {item["file"] for item in bodies}, "unused part")
    base = identifier(request["base"])
    require(base in instances, "base instance missing")
    names, pairs = set(), {}
    graph = {k:set() for k in instances}
    for step in mates:
        _mate(step, instances, known_faces, definitions)
        name = step["id"].lower()
        require(name not in names, "duplicate mate id "+name)
        names.add(name)
        a,b = step["a"],step["b"]
        x,y = a["instance"],b["instance"]
        if x > y:
            a,b,x,y = b,a,y,x
        family = "concentric" if step["kind"] in CONCENTRIC else step["kind"]
        prior = pairs.setdefault((x,y,family), [])
        if not diagnose:
            require(not any(_matches(a,c) and _matches(b,d) for c,d in prior), "duplicate mate "+name)
        prior.append((a,b))
        if step["kind"] in TRANSMISSIONS:
            require(base not in (x,y), step["kind"]+" requires two moving instances")
        else:
            graph[x].add(y)
            graph[y].add(x)
    visited, todo = {base}, [base]
    while todo:
        for neighbor in graph[todo.pop()] - visited:
            visited.add(neighbor)
            todo.append(neighbor)
    free = sorted(set(instances)-visited)
    require(discovering or draft or not free, "disconnected instances: "+", ".join(free))
    if not draft and any(s["kind"] in ("rack_pinion","concentric_locked","cam_follower","worm_gear") for s in mates):
        from .mate_diagnose import _transmission_check
        problems,_ = _transmission_check(request, instances)
        if problems:
            code,step = problems[0]
            hint = ". Choose a different initial cam phase." if code=="cam_dead_center" else ""
            raise ValueError(code+" at "+step["id"]+hint)
    return instances, free


def _encode(obj):
    data = json.dumps(obj, sort_keys=True, separators=(",",":"), allow_nan=False).encode("utf-8")
    require(len(data) <= JOB_LIMIT, "job exceeds 1 MiB")
    return data


def mate_list(request):
    """Validate and list design intent without reading any named source files."""
    _validate(request)
    return _result("mate-list", "OK", name=request["name"], action=request["operation"],
                   base=request["base"], instances=deepcopy(request["instances"]),
                   mates=deepcopy(request["mates"]), scope="request_only", references_verified=False)


def _compose(request, *, step=None, instance=None, part=None):
    _validate(request, draft=True)
    result = deepcopy(request)
    if instance is not None:
        if part is not None:
            result["parts"].append(deepcopy(part))
        result["instances"].append(deepcopy(instance))
    else:
        result["operation"] = "assemble"
        result["mates"].append(deepcopy(step))
    _, free = _validate(result, draft=True)
    _encode(result)
    return result, free


def mate_insert(request, instance, part=None):
    """Return a new request with one more instance, optionally introducing its part."""
    require(type(instance) is dict, "expected instance")
    return _compose(request, instance=instance, part=part)[0]


def mate_add(request, step):
    """Append one mate by value, allowing disconnected instances while composing."""
    result, free = _compose(request, step=step)
    return _result("mate-add", "DRAFT", request=result, disconnected=free)


def mate_resolve(request, catalog, *, candidate=None):
    """Resolve a catalog by instance, part and local geometry. No native trust implied."""
    if candidate is not None:
        _validate(request, draft=True)
        request = dict(request, operation="assemble", mates=[candidate])
    instances, _ = _validate(request, draft=candidate is not None)
    require(request["operation"] == "assemble", "expected an assemble request or a candidate mate")
    fields(catalog,"schema","job_sha256","faces")
    require(type(catalog["schema"]) is int and catalog["schema"] == 1, "expected catalog schema 1")
    _digest(catalog["job_sha256"])
    require(type(catalog["faces"]) is list, "expected faces array")
    by_instance = {ident:{} for ident in instances}
    for face in catalog["faces"]:
        _local_ref(face, instances, catalog=True)
        group = by_instance[face["instance"]]
        require(face["key"] not in group, "duplicate face key on "+face["instance"])
        group[face["key"]] = face
    bindings, used = [], set()
    definitions = {part["file"]:part for part in request["parts"]}
    for step in request["mates"]:
        row = dict(id=step["id"], kind=step["kind"])
        resolved = dict(step)
        for side in ("a","b"):
            ref = step[side]
            group = by_instance[ref["instance"]]
            hits = [f for f in group.values() if _matches(ref,f)]
            require(len(hits) == 1, f"{step['id']}.{side} has {len(hits)} catalog matches")
            face = resolved[side] = hits[0]
            row[side] = {key:face[key] for key in ("instance","file","key")}
        if step["a"]["surface"]=="cam_path":
            _cam_geometry(resolved,instances,definitions)
            path = resolved["a"]
            stock = definitions[path["file"]]["plate"]
            faces = by_instance[path["instance"]].values()
            require(sum(f["surface"]=="cam_path" for f in faces)==1,
                    "expected a single unsplit radial cam path")
            require(_matches(next(_plate_faces(path["instance"],stock)),path),
                    "radial cam catalog area or axis mismatch")
        _initial(resolved,instances)
        family = "concentric" if row["kind"] in CONCENTRIC else row["kind"]
        pair = family, frozenset((row[k]["instance"],row[k]["key"]) for k in ("a","b"))
        require(pair not in used, "multiple mates of one family resolve to the same reference pair")
        used.add(pair)
        bindings.append(row)
    return _result("mate-resolve", "RESOLVED", scope="supplied_catalog", bindings=bindings,
                   catalog_job_sha256=catalog["job_sha256"], provenance_verified=False)


def _source(request, base):
    raw = request.get("source_dir")
    require(type(raw) is str and raw.strip(), "imported files require source_dir")
    path = local(Path(base)/raw)
    require(path.is_dir(), "missing local part directory")
    return path


def mate_prepare(request, out, *, base="."):
    """Stage native parts by reviewed digest. Leave generated plates as dimensions."""
    _validate(request)
    target = new_output(out)
    job = {k:v for k,v in request.items() if k != "source_dir"}
    data = _encode(job)
    imported = [dict(name=p["file"], sha256=p["sha256"]) for p in job["parts"] if "sha256" in p]
    total = 0
    if imported:
        src = _source(request,base)
        require(not target.is_relative_to(src), "choose a fresh job outside source_dir")
        for item in imported:
            path = local(src/item["name"])
            require(path.parent == src and path.is_file(), "missing local part "+item["name"])
            require(path.stat().st_size <= MAX_BYTES-total, "model set exceeds 1 GiB")
            digest, size = _stream(path,MAX_BYTES-total)
            require(digest == item["sha256"], "digest mismatch for "+item["name"])
            total += size
    target.mkdir(parents=True, exist_ok=False)
    if imported:
        copy_set(src,target/"model",dict(files=imported))
    artifact = target/"job.json"
    with artifact.open("xb") as handle:
        handle.write(data)
    return _result("mate-prepare", "PREPARED", action=job["operation"], artifact=str(artifact),
                   job_sha256=sha256(data).hexdigest(), bytes=total, imported=len(imported),
                   generated=len(job["parts"])-len(imported), instances=len(job["instances"]),
                   mates=len(job["mates"]), references_verified=False)


def register(sub):
    for name, description in COMMANDS.items():
        parser = sub.add_parser(name, allow_abbrev=False, help=description)
        parser.add_argument("source", help="request JSON path or '-'")
        if name == "mate-resolve":
            parser.add_argument("--catalog", required=True, help="local face and edge catalog JSON")
            parser.add_argument("--mate", help="resolve only this candidate against the instance set")
        if name == "mate-add":
            item = parser.add_mutually_exclusive_group(required=True)
            item.add_argument("--mate", help="one mate JSON file")
            item.add_argument("--instance", help="one instance JSON file")
            parser.add_argument("--part", help="new part record for --instance, omit for a repeated part")
        if name in ("mate-add","mate-prepare"):
            parser.add_argument("--out", required=name=="mate-prepare", help="fresh local directory")


def _read_local(name, limit=JOB_LIMIT):
    path = local(name)
    require(path.is_file(), "expected local JSON file")
    return decode(_read(path,limit))


def dispatch(args):
    base = Path.cwd() if args.source == "-" else local(args.source).parent
    request = decode(_read("-",JOB_LIMIT)) if args.source == "-" else _read_local(args.source)
    if args.operation == "mate-prepare":
        return mate_prepare(request,args.out,base=base)
    if args.operation == "mate-list":
        return mate_list(request)
    if args.operation == "mate-resolve":
        candidate = _read_local(args.mate) if args.mate is not None else None
        require(args.mate is None or type(candidate) is dict, "expected one candidate mate")
        return mate_resolve(request,_read_local(args.catalog, 32 << 20), candidate=candidate)
    require(args.operation == "mate-add", "unknown mate command")
    if args.instance is None:
        require(args.part is None, "--part requires --instance")
        response = mate_add(request,_read_local(args.mate))
    else:
        instance = _read_local(args.instance)
        part = _read_local(args.part) if args.part is not None else None
        require(type(instance) is dict and (args.part is None or type(part) is dict),
                "expected one instance and optionally one part")
        draft, free = _compose(request, instance=instance, part=part)
        response = _result("mate-add", "DRAFT", request=draft, disconnected=free)
    if args.out:
        draft, target = response["request"], new_output(args.out)
        if "source_dir" in draft:
            src = _source(draft,base)
            require(not target.is_relative_to(src), "choose a fresh directory outside source_dir")
            draft["source_dir"] = str(src)
        content = _encode(draft)
        target.mkdir(parents=True, exist_ok=False)
        artifact = target/"request.json"
        with artifact.open("xb") as fp:
            fp.write(content)
        response["artifact"] = str(artifact)
    return response
