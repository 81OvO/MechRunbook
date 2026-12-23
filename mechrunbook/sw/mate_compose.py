"""Compile geometry choices in assembly coordinates into ordinary native mate requests."""

from copy import deepcopy
from hashlib import sha256
from itertools import chain
from math import hypot, isclose
from pathlib import Path

from . import mates
from .mates import (DIRECTION, LENGTH, KINDS, MATE_LIMIT, _cross, _delta, _dot, _encode,
                    _local_ref, _matches, _positive, _read_local, _result, _source,
                    _validate, _vector, _world, mate_resolve)
from .validation import fields, identifier, local, new_output, require


COMMANDS = {
    "mate-catalog": "sw mate-catalog DISCOVER [--out DIR] : derive local faces and straight edges from known profiles",
    "mate-compose": "sw mate-compose DISCOVER --plan PLAN [--catalog FILE] [--intent FILE] [--out DIR] : select geometry by instance and assemble a request",
}


def _job_id(request):
    return sha256(_encode({k:v for k,v in request.items() if k != "source_dir"})).hexdigest()


def _discover(request):
    bodies, _ = _validate(request)
    require(request["operation"] == "discover", "use the original discover request without mates")
    return bodies


def mate_catalog(request):
    """Build a synthetic local catalog. Never guesses the geometry of imported parts."""
    bodies = _discover(request)
    require(all("plate" in p for p in request["parts"]), "imported parts need a supplied discovery catalog")
    shapes = {p["file"]:p["plate"] for p in request["parts"]}
    entities = []
    for name, body in bodies.items():
        shape = shapes[body["file"]]
        geometry = chain(mates._plate_faces(name,shape), mates._plate_edges(name,shape))
        for i, ref in enumerate(geometry):
            entities.append(dict(ref, file=body["file"], key=f"stock_{i}"))
    return dict(schema=1, job_sha256=_job_id(request), faces=entities)


def _groups(request, bodies, catalog):
    fields(catalog, "schema", "job_sha256", "faces")
    require(type(catalog["schema"]) is int and catalog["schema"]==1 and type(catalog["faces"]) is list,
            "invalid discovery catalog")
    require(catalog["job_sha256"] == _job_id(request), "catalog belongs to a different discovery job")
    groups = {name:{} for name in bodies}
    for entity in catalog["faces"]:
        _local_ref(entity, bodies, catalog=True)
        group = groups[entity["instance"]]
        require(entity["key"] not in group, "duplicate entity key in one instance")
        group[entity["key"]] = entity
    return groups


def _filter(query, ref, body):
    if ref["surface"] != query["surface"]:
        return False
    for param in ("radius_mm","length_mm","area_mm2"):
        if param in query and not isclose(ref[param],query[param],abs_tol=LENGTH,
                                         rel_tol=1e-7 if param=="area_mm2" else 0):
            return False
    p,n = _world(ref,body)
    if "direction" in query:
        d = query["direction"]
        if hypot(*_cross(d,n)) > DIRECTION or (ref["surface"] in ("plane","cam_path") and _dot(d,n)<0):
            return False
    if "through_mm" in query:
        offset = _delta(query["through_mm"],p)
        if ref["surface"]=="plane":
            return abs(_dot(offset,n))<=LENGTH
        if hypot(*_cross(offset,n))>LENGTH:
            return False
        if ref["surface"]=="line":
            return -LENGTH <= _dot(offset,n) <= ref["length_mm"]+LENGTH
    return True


def _select(label, query, bodies, groups):
    require(type(query) is dict and query.get("surface") in ("plane","cylinder","line","cam_path"),
            "expected plane, cylinder, cam path or line for "+label)
    surface = query["surface"]
    sizes = {"plane":["area_mm2"],"cam_path":[],"cylinder":["area_mm2","radius_mm"],"line":["length_mm"]}[surface]
    required = {"instance","surface"}
    require(required <= set(query) <= required | {"direction","through_mm",*sizes},
            "unsupported or missing selector field for "+label)
    name = identifier(query["instance"])
    require(name in bodies, "unknown instance "+name)
    for k in sizes:
        if k in query:
            _positive(query,k,1e12 if k=="area_mm2" else 1e5)
    if "direction" in query:
        _vector(query["direction"],3,1)
        require(abs(hypot(*query["direction"])-1)<=1e-8, "expected unit direction for "+label)
    if "through_mm" in query:
        _vector(query["through_mm"],3,1e6)
    pool = groups[name].values()
    hits = [f for f in pool if _filter(query,f,bodies[name])]
    require(len(hits)==1, f"{label} on {name} has {len(hits)} matches. Refine the geometry selector.")
    item = hits[0]
    ref = deepcopy({k:v for k,v in item.items() if k not in ("file","key")})
    # A native edge may be returned in either order. Keep the requested positive
    # direction as the convention for the nominal motion model.
    if surface=="cam_path" or (surface=="plane" and any(f["surface"]=="cam_path" for f in pool)):
        # A CAD spline's end area need not equal its chord polygon's area.
        # The two stock end faces are unique by normal and plane alone.
        require("area_mm2" not in query, "select radial cam end planes by direction and location")
        del ref["area_mm2"]
    if surface in ("line","cylinder") and "direction" in query:
        _, axis = _world(ref,bodies[name])
        if _dot(axis,query["direction"])<0:
            if surface=="line":
                ref["point_mm"] = [p+d*ref["length_mm"] for p,d in zip(ref["point_mm"],ref["direction"])]
            ref["direction"] = [-d for d in ref["direction"]]
    require(sum(_matches(ref,f) for f in pool)==1, "ambiguous native reference for "+label)
    return ref, item["key"]


def _expand(step, refs, bodies, used, queries):
    require(type(step) is dict, "expected a mate or joint")
    mid = identifier(step["id"])
    kind = step["kind"]

    def get(label):
        require(type(label) is str and label in refs, "unknown selector in "+mid)
        used.add(label)
        return deepcopy(refs[label])

    def pair(name, op, a, b, **options):
        x,y = get(a),get(b)
        if op=="worm_gear":
            for ref,label in ((x,a),(y,b)):
                # Cylinders are unoriented. Ignore incidental catalog sign,
                # but keep an explicit request for strict convention checks.
                if "direction" not in queries[label] and max(ref["direction"],key=abs)<0:
                    ref["direction"] = [-d for d in ref["direction"]]
        if "alignment" in KINDS[op]:
            axes = [_world(s,bodies[s["instance"]])[1] for s in (x,y)]
            options["alignment"] = "aligned" if _dot(*axes)>0 else "opposed"
        return dict(id=name,kind=op,a=x,b=y,**options)

    if kind in ("revolute","shaft_hub"):
        fields(step,"id","kind","a","b","seat_a","seat_b")
        axis = pair(mid+"_axis","concentric" if kind=="revolute" else "concentric_locked",
                    step["a"],step["b"])
        seat = pair(mid+"_seat","coincident",step["seat_a"],step["seat_b"])
        for side in ("a","b"):
            cyl,plane = axis[side],seat[side]
            require(cyl["instance"]==plane["instance"] and cyl["surface"]=="cylinder" and
                    plane["surface"]=="plane" and hypot(*_cross(cyl["direction"],plane["direction"]))<=DIRECTION,
                    "expected an axial seat on the same instance for "+mid+"."+side)
        return [axis,seat]
    require(type(kind) is str and kind in KINDS, "unsupported joint or mate kind")
    options = [k for k in KINDS[kind] if k!="alignment"]
    fields(step,"id","kind","a","b",*options)
    return [pair(mid,kind,step["a"],step["b"],**{k:step[k] for k in options})]


def mate_compose(request, plan, *, catalog=None, intent=None):
    """Bind every selector uniquely. Optional independent motion intent gates export."""
    bodies = _discover(request)
    fields(plan,"schema","entities","mates")
    require(type(plan["schema"]) is int and plan["schema"]==1, "expected plan schema 1")
    require(type(plan["entities"]) is dict and 1<=len(plan["entities"])<=1536, "expected 1..1536 selectors")
    require(type(plan["mates"]) is list and 1<=len(plan["mates"])<=MATE_LIMIT, f"expected 1..{MATE_LIMIT} joint steps")
    derived = catalog is None
    if derived:
        catalog = mate_catalog(request)
    groups = _groups(request,bodies,catalog)
    refs, keys, used = {}, {}, set()
    require(len({k.casefold() for k in plan["entities"]}) == len(plan["entities"]),
            "duplicate selector ignoring case")
    for label,query in plan["entities"].items():
        identifier(label)
        refs[label],keys[label] = _select(label,query,bodies,groups)
    draft = deepcopy(request)
    draft["operation"] = "assemble"
    for item in plan["mates"]:
        if type(item) is dict and item.get("kind")=="rack_pinion":
            for side in ("a","b"):
                require("direction" in plan["entities"].get(item[side],{}),
                        "supply explicit world directions for both rack and pinion")
        draft["mates"].extend(_expand(item,refs,bodies,used,plan["entities"]))
    require(used==set(refs), "unused geometry selectors: "+", ".join(sorted(set(refs)-used)))
    _encode(draft)
    analysis = None
    if intent is not None:
        from .mate_diagnose import mate_diagnose
        analysis = mate_diagnose(draft,intent)
    ok = analysis is None or analysis["status"]=="OK"
    # A diagnostic failure may describe an intentionally incomplete design.
    # Do not export it or present it as a resolved, executable request.
    mapped = mate_resolve(draft,catalog) if ok else {"bindings":[]}
    return _result("mate-compose","COMPOSED" if ok else "FAIL",request=draft if ok else None,
                   catalog_source="stock" if derived else "supplied",catalog_job_sha256=catalog["job_sha256"],
                   selected_keys=keys,bindings=mapped["bindings"],diagnosis=analysis,
                   references_verified=False,native_direction_verified=False,cad_started=False)


def register(sub):
    for name,help_text in COMMANDS.items():
        p = sub.add_parser(name,allow_abbrev=False,help=help_text)
        p.add_argument("source",help="original discover request JSON")
        if name=="mate-compose":
            p.add_argument("--plan",required=True,help="named world-space selectors and ordered joints")
            p.add_argument("--catalog",help="matching local discovery catalog for imported geometry")
            p.add_argument("--intent",help="require independent motion diagnosis before export")
        p.add_argument("--out",help="fresh local directory")


def dispatch(args):
    path = local(args.source)
    request = _read_local(path)
    if args.operation=="mate-catalog":
        label = "catalog"
        result = _result("mate-catalog","OK",catalog=mate_catalog(request),scope="stock",
                         references_verified=False,cad_started=False)
    else:
        label = "request"
        catalog = _read_local(args.catalog,32<<20) if args.catalog is not None else None
        intent = _read_local(args.intent) if args.intent is not None else None
        if args.catalog is not None:
            require(type(catalog) is dict,"expected catalog object")
        if args.intent is not None:
            require(type(intent) is dict,"expected intent object")
        result = mate_compose(request,_read_local(args.plan),catalog=catalog,intent=intent)
    if args.out is not None and result["status"]!="FAIL":
        dest = new_output(args.out)
        value = result[label]
        if "source_dir" in value:
            source = _source(value,path.parent)
            require(not dest.is_relative_to(source),"write outside the model source directory")
            value["source_dir"] = str(source)
        if label=="catalog":
            import json
            raw = json.dumps(value,separators=(",",":"),allow_nan=False).encode()
            require(len(raw)<=32<<20,"catalog exceeds 32 MiB")
        else:
            raw = _encode(value)
        dest.mkdir(parents=True,exist_ok=False)
        item = dest/(label+".json")
        with item.open("xb") as output:
            output.write(raw)
        result["artifact"] = str(item)
    return result
