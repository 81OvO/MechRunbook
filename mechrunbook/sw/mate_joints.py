"""Pair search and signed motion checks. Purely offline. No process or CAD entry point."""

from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
from itertools import combinations, product
import json
from math import hypot
from pathlib import Path
from tempfile import TemporaryDirectory

from ..artifacts import _read, decode
from .mate_edit import mate_edit, mate_patch
from .files import MAX_BYTES, _stream, read_set
from .mate_compose import _filter, _groups, _job_id, mate_catalog
from .mate_diagnose import _Frame, _constraints, _intent, _target_rates, _violates, mate_diagnose
from .mate_evidence import _states, _mates
from .mates import (CONCENTRIC, DIRECTION, JOB_LIMIT, KINDS, LENGTH, MATE_LIMIT, _cross, _delta,
                    _dot, _encode, _initial, _local_ref, _mate, _matches, _read_local, _result,
                    _source, _validate, _vector, _world, mate_prepare, mate_resolve)
from .native import _expect, _inventory
from .validation import fields, identifier, local, new_output, number, require


COMMANDS = {
    "mate-scan": "sw mate-scan DISCOVER [--catalog FILE] [--between A B] : inspect occurrence geometry and candidate pairs",
    "mate-build": "sw mate-build DISCOVER --rules FILE --intent FILE --out NEW_DIR [--catalog FILE] : stage a joint plan",
    "mate-repair": "sw mate-repair ASSEMBLY --rules FILE --intent FILE --out NEW_DIR [--catalog FILE] [--model DIR --names FILE] : repair a draft or stage an edit copy",
    "mate-from-receipt": "sw mate-from-receipt JOB --results LAB_RESULTS --out NEW_DIR : bind a saved catalog to exact archived part digests",
}
MAX_COMPARISONS = 500000
MAX_RESULTS = 4096


def _status(operation, status, **data):
    return _result("mate-"+operation,status,cad_started=False,full_travel_verified=False,
                   provenance_verified=False,references_verified=False,**data)


def _sha(record):
    return sha256(json.dumps(record,sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()


def _save(path, record):
    with path.open("xb") as f:
        f.write(json.dumps(record,allow_nan=False,ensure_ascii=True,indent=2).encode()+b"\n")


@contextmanager
def _publish(dest):
    """Never expose a partially prepared job at the requested destination."""
    first = dest
    while not first.parent.exists():
        first = first.parent
    with TemporaryDirectory(prefix=".mate-",dir=first.parent) as staging:
        tree = Path(staging)/"output"
        target = tree/dest.relative_to(first)
        target.mkdir(parents=True)
        yield target
        tree.rename(new_output(first))


def _discovery(request):
    require(type(request) is dict and request.get("operation") in ("discover","assemble"),
            "expected an ordinary discover or assemble request")
    return dict(request,operation="discover",mates=[])


def _instance(query,bodies):
    if type(query) is str:
        require(query in bodies,"unknown instance "+query)
        return query
    require(type(query) is dict and "file" in query and query.keys()<={"file","origin_mm","rotation"},
            "choose a unique instance ID or a file with optional origin_mm and rotation")
    for field,n in (("origin_mm",3),("rotation",9)):
        if field in query:
            _vector(query[field],n)
    hits = [key for key,b in bodies.items() if b["file"]==query["file"] and
            all(k not in query or hypot(*_delta(b[k],query[k]))<=tol
                for k,tol in (("origin_mm",LENGTH),("rotation",DIRECTION)))]
    require(len(hits)==1, f"expected one occurrence of {query['file']}, found {len(hits)} {hits}")
    return hits[0]


def _hint(value):
    require(type(value) is dict and value.keys()<={"key","direction","through_mm","area_mm2","radius_mm","length_mm"},
            "unknown entity filter")
    if "key" in value:
        require(type(value["key"]) is str and value["key"].strip(),"nonempty key required")
    if "direction" in value:
        _vector(value["direction"],3,1)
        require(abs(hypot(*value["direction"])-1)<1e-8,"expected a unit direction")
    if "through_mm" in value:
        _vector(value["through_mm"],3,1e6)
    for field in ("area_mm2","radius_mm","length_mm"):
        if field in value:
            require(number(value[field],field,0,1e12)>0,"positive dimension required")
    return value


def _axis(a,b):
    return hypot(*_cross(a,b))<=DIRECTION


def _plane_offset(row,bodies,*,automatic=False):
    """Project the intended B plane onto the outward world normal of A."""
    (pa,na),(pb,nb) = [_world(row[k],bodies[row[k]["instance"]]) for k in ("a","b")]
    signed = _dot(_delta(pb,pa),na)
    suggested = int(signed<0) if abs(signed)>LENGTH else None
    if automatic:
        require(suggested is not None,row["id"]+": plane separation too small to infer flip")
    # This is a nominal branch selection only. The solver still has to
    # preserve the requested pose and report the intended dimension.
    actual = suggested if automatic else row["flip"]
    return dict(id=row["id"],kind=row["kind"],alignment=row["alignment"],
                normal_a=na,normal_b=nb,signed_offset_mm=signed,flip=actual,
                source="pose" if automatic else "explicit",suggested_flip=suggested,
                convention="signed_projection",
                agrees_with_projection=actual==suggested if suggested is not None else None,
                job_direction_verified=False)


def _ref(face,radial):
    ref = {k:v for k,v in face.items() if k not in ("file","key")}
    if face["surface"]=="cam_path" or (radial and face["surface"]=="plane"):
        ref.pop("area_mm2",None)
    return ref


def _oriented(ref,body,desired):
    direction = ref["direction"]
    if desired is not None:
        flip = _dot(_world(ref,body)[1],desired)<0
    else:
        flip = max(direction,key=abs)<0
    if not flip:
        return ref
    ref = dict(ref,direction=[-v for v in direction])
    if ref["surface"]=="line":
        ref["point_mm"]=[v+d*ref["length_mm"] for v,d in zip(ref["point_mm"],direction)]
    return ref


class Catalog:
    """Discovery digest binds the initial pose, occurrences and part definitions."""

    def __init__(self,discovery,external=None):
        self.bodies,_ = _validate(discovery)
        require(discovery["operation"]=="discover","expected discovery input")
        self.discovery = discovery
        self.definitions = {part["file"]:part for part in discovery["parts"]}
        self.source = "stock" if external is None else "supplied"
        self.catalog = mate_catalog(discovery) if external is None else external
        self.groups = _groups(discovery,self.bodies,self.catalog)
        self.radial = set()
        for name,group in self.groups.items():
            require(group, "no catalog entities for "+name)
            part = self.definitions[self.bodies[name]["file"]]
            path = part.get("plate",{}).get("profile")=="radial_cam"
            count = sum(f["surface"]=="cam_path" for f in group.values())
            require(count==int(path),"missing, split or unexpected profile on "+name)
            if path:
                self.radial.add(name)
        self.comparisons = 0

    def info(self):
        return dict(catalog_source=self.source,catalog_sha256=_sha(self.catalog),
                    discovery_sha256=self.catalog["job_sha256"])

    def inventory(self):
        result = []
        for key,body in self.bodies.items():
            faces = []
            for f in self.groups[key].values():
                p,n = _world(f,body)
                faces.append(dict(f,world_point_mm=p,world_direction=n))
            result.append(dict(body,grounded=key==self.discovery["base"],
                               counts=dict(Counter(f["surface"] for f in faces)),entities=faces))
        return result

    def pool(self,name,surface,hint):
        q = _hint(hint)
        required = q.keys() & {"area_mm2","radius_mm","length_mm"}
        if name in self.radial and surface in ("plane","cam_path"):
            require("area_mm2" not in q,"use position or direction for a radial cam end plane")
        for f in self.groups[name].values():
            if f["surface"]!=surface or ("key" in q and q["key"]!=f["key"]) or not required<=f.keys():
                continue
            if not _filter(dict(q,surface=surface),f,self.bodies[name]):
                continue
            ref = _ref(f,name in self.radial)
            if surface in ("cylinder","line"):
                ref = _oriented(ref,self.bodies[name],q.get("direction"))
            yield ref,f["key"]

    def pair(self,a,b,kind,options,hints):
        if kind in CONCENTRIC or kind in ("gear","worm_gear","rack_pinion","cam_follower"):
            first = "line" if kind=="rack_pinion" else "cylinder"
            if kind=="cam_follower" and a in self.radial:
                first = "cam_path"
            second = "cylinder"
        else:
            first=second="plane"
        left = list(self.pool(a,first,hints.get("a",{})))
        right = list(self.pool(b,second,hints.get("b",{})))
        self.comparisons += len(left)*len(right)
        require(self.comparisons<=MAX_COMPARISONS,"too many entity pairs, refine the hints or use --between")
        for (x,kx),(y,ky) in product(left,right):
            row = dict(id="Candidate",kind=kind,a=x,b=y,**options)
            if "alignment" in KINDS[kind]:
                n = _world(x,self.bodies[a])[1]
                m = _world(y,self.bodies[b])[1]
                row["alignment"] = "aligned" if _dot(n,m)>0 else "opposed"
            try:
                _initial(row,self.bodies)
                if kind=="cam_follower":
                    _mate(row,self.bodies,{},self.definitions)
            except ValueError:
                continue
            yield row, [kx,ky]

    def scan(self,between=None):
        pairs = []
        if between is None:
            requested = combinations(self.bodies,2)
        else:
            require(isinstance(between,(tuple,list)) and len(between)==2 and between[0]!=between[1]
                    and all(type(x) is str and x in self.bodies for x in between),
                    "choose two different instance IDs")
            requested = [between]
        for a,b in requested:
            entries = []
            for kind in ("concentric","coincident","gear","worm_gear"):
                if kind in ("gear","worm_gear") and self.discovery["base"] in (a,b):
                    continue
                for row,keys in self.pair(a,b,kind,{},{}):
                    entries.append(dict(relation=kind,key_a=keys[0],key_b=keys[1]))
                    require(len(entries)<=MAX_RESULTS,"too many candidates for one pair, refine input")
            if entries:
                pairs.append(dict(a=a,b=b,candidates=entries))
                require(len(pairs)<=MAX_RESULTS,"too many instance pairs, use --between")
        return _status("scan","OK",instances=self.inventory(),pairs=pairs,**self.info(),
                       scope="world-space geometry only, no fit, collision or transmission inference")


def _bindings(index,rows):
    result = {}
    for row in rows:
        selected = {}
        for side in ("a","b"):
            ref = row[side]
            _local_ref(ref,index.bodies)
            hits = [f for f in index.groups[ref["instance"]].values() if _matches(ref,f)]
            require(len(hits)==1,f"{row['id']}.{side} has {len(hits)} native references")
            selected[side] = hits[0]["key"]
        result[row["id"]] = selected
    return result


def _compatible(row,frame,bodies,targets):
    # Projected angular speeds alone cannot distinguish a shaft from
    # a parallel off-axis hole on the same occurrence.
    if row["kind"] in ("gear","worm_gear","rack_pinion"):
        for side in ("a","b"):
            ref = row[side]
            motion = frame.motions.get(ref["instance"])
            if ref["surface"]!="cylinder" or not motion or motion["kind"]!="rotation":
                continue
            if "gains" in motion and not any(motion["gains"]):
                continue
            p,n = _world(ref,bodies[ref["instance"]])
            if not _axis(n,motion["axis"]) or hypot(*_cross(_delta(p,motion["point_mm"]),n))>LENGTH:
                return False
    rows,_ = _constraints(row,bodies,frame)
    return all(not _violates(eq,x) for eq in rows for x in targets)


def _unique(mid,choices):
    selected = []
    for item in choices:
        selected.append(item)
        if len(selected)==2:
            break
    require(selected,mid+": no compatible geometry or signed motion, review pose, hints and intent")
    require(len(selected)==1,mid+": ambiguous geometry or motion, refine hints. Alternatives "+
            str([v[1] for v in selected]))
    return selected[0][0]


def _joint(index,joint,frame,targets):
    require(type(joint) is dict,"expected a joint object")
    kind = joint.get("kind")
    mid = identifier(joint.get("id"))
    compound = kind in ("revolute","shaft_hub","prismatic")
    require(type(kind) is str and (compound or kind in KINDS),"unknown joint "+mid)
    options = () if compound else tuple(k for k in KINDS[kind] if k!="alignment")
    fields({"hints":{},**joint},"id","kind","a","b","hints",*options)
    hints = joint.get("hints",{})
    permitted = {"a","b","seat_a","seat_b"} if compound else {"a","b"}
    require(type(hints) is dict and hints.keys()<=permitted,"invalid hint roles at "+mid)
    for q in hints.values():
        _hint(q)
    a,b = (_instance(joint[side],index.bodies) for side in ("a","b"))
    require(a!=b,mid+" needs two different occurrences")
    seat_hints = {key:hints.get("seat_"+key,{}) for key in ("a","b")}
    base_hints = {key:hints.get(key,{}) for key in ("a","b")}
    params = {k:joint[k] for k in options}
    if kind=="rack_pinion":
        require(all("direction" in q for q in base_hints.values()),"provide both directed rack and pinion hints")
    auto = params.get("reverse")=="auto"

    def pairs(label,mode,filters,settings):
        for step,keys in index.pair(a,b,mode,settings,filters):
            step["id"] = identifier(label)
            if mode in ("distance","limit_distance") and step["flip"]=="auto":
                step["flip"] = _plane_offset(step,index.bodies,automatic=True)["flip"]
            _mate(step,index.bodies,{},index.definitions)
            if mode=="cam_follower" or _compatible(step,frame,index.bodies,targets):
                yield step,keys

    def choices():
        if not compound:
            for rev in ((0,1) if auto else (None,)):
                branch = params if rev is None else dict(params,reverse=rev)
                for row,keys in pairs(mid,kind,base_hints,branch):
                    yield [row],dict(keys=keys,reverse=row.get("reverse"))
            return
        slide = kind=="prismatic"
        axis_kind = "coincident" if slide else ("concentric_locked" if kind=="shaft_hub" else "concentric")
        first = list(pairs(mid+("_guide" if slide else "_axis"),axis_kind,base_hints,{}))
        seats = list(pairs(mid+"_seat","coincident",seat_hints,{}))
        require(len(first)*len(seats)<=MAX_COMPARISONS,"too many joint combinations, refine hints")
        for (axis,k1),(seat,k2) in product(first,seats):
            n = _world(axis["a"],index.bodies[a])[1]
            m = _world(seat["a"],index.bodies[a])[1]
            if slide:
                if abs(_dot(n,m))>DIRECTION:
                    continue
                # The two plane pairs may be interchanged in an unlabelled slide.
                # Canonicalize by geometry, never by catalog order or by face key.
                if not hints and tuple(n)>tuple(m):
                    continue
            elif not _axis(n,m):
                continue
            yield [axis,seat],dict(first=k1,seat=k2)

    rows = _unique(mid,choices())
    _bindings(index,rows)
    return rows


def _equivalent(old,new,index):
    """Avoid rewriting a valid mate merely to add a catalog area constraint."""
    if {k:v for k,v in old.items() if k not in ("a","b")}!={k:v for k,v in new.items() if k not in ("a","b")}:
        return False
    try:
        if any(old[k][field]!=new[k][field] for k in ("a","b") for field in ("instance","surface")):
            return False
        if _bindings(index,[old])!=_bindings(index,[new]):
            return False
        return all(_dot(old[k]["direction"],new[k]["direction"])>0 for k in ("a","b"))
    except (ValueError,KeyError,TypeError):
        return False


def _diagnose(request,intent):
    try:
        return mate_diagnose(request,intent)
    except (ValueError,KeyError,TypeError) as exc:
        return dict(status="INVALID",issues=[dict(code="invalid_baseline",message=str(exc))])


def plan_jobs(request,rules,intent,*,catalog=None,repair=False,managed=False):
    """Constrain the search with full independent motion vectors before exporting any result."""
    require(type(request) is dict and request.get("operation")==("assemble" if repair else "discover"),
            "use build with discovery, repair with assembly")
    require(type(request.get("mates")) is list and len(request["mates"])<=MATE_LIMIT, "invalid baseline mates")
    if not repair:
        require(not request["mates"],"discovery cannot contain mates")
    index = Catalog(_discovery(request),catalog)
    _intent(intent,index.bodies)
    require(intent["base"]==request["base"],"motion intent has a different base")
    frame = _Frame(index.bodies,index.discovery)
    frame.motions = {m["instance"]:m for m in intent["inputs"]+intent["followers"]}
    targets = _target_rates(intent,frame)
    require(type(rules) is dict,"expected joint rules")
    fields({"remove":[],"auto_flip":[],**rules},"schema","joints","remove","auto_flip")
    require(type(rules["schema"]) is int and rules["schema"]==1,"expected rule schema 1")
    joints,remove,flips = rules["joints"],rules.get("remove",[]),rules.get("auto_flip",[])
    require(type(joints) is list and type(remove) is list and len(joints)<=MATE_LIMIT and
            type(flips) is list and len(flips)<=MATE_LIMIT and len(remove)<=MATE_LIMIT and
            (joints or remove or flips),"expected joint or repair rules")
    require(repair or not (remove or flips),"remove and auto_flip only apply to repair")
    prior = {identifier(s["id"]):s for s in request["mates"]}
    require(len({k.casefold() for k in prior})==len(request["mates"]),"duplicate baseline mate IDs")
    require(all(identifier(k) in prior for k in remove) and len(set(remove))==len(remove),
            "remove only unique existing IDs")
    require(all(identifier(k) in prior for k in flips) and len(set(flips))==len(flips),
            "auto_flip needs unique existing mate IDs")
    before = _diagnose(request,intent) if repair else None
    if managed:
        require(repair,"managed copies require repair")
        mate_resolve(request,index.catalog)
    patch = dict(schema=1,remove=remove,replace=[],add=[])
    selected,unchanged = [],[]
    ids = {k.casefold() for k in remove}
    labels = set()
    automatic = set(flips)
    for key in flips:
        row = prior[key]
        require(key.casefold() not in ids,"conflicting operations on "+key)
        ids.add(key.casefold())
        require(row["kind"] in ("distance","limit_distance"),"expected plane distance mate "+key)
        _mate(row,index.bodies,{},index.definitions)
        binding = _bindings(index,[row])[key]
        desired = _plane_offset(row,index.bodies,automatic=True)["flip"]
        if desired==row["flip"]:
            unchanged.append(key)
            continue
        patch["replace"].append(dict(row,flip=desired))
        selected.append(dict(id=key,kind=row["kind"],a=row["a"]["instance"],b=row["b"]["instance"],
                             keys=binding,flip=desired))
    for joint in joints:
        rows = _joint(index,joint,frame,targets)
        if joint.get("flip")=="auto":
            automatic.add(joint["id"])
        label = joint["id"].casefold()
        require(label not in labels,"duplicate joint ID "+joint["id"])
        labels.add(label)
        for row in rows:
            key = row["id"]
            require(key.casefold() not in ids,"conflicting operations on "+key)
            require(key in prior or key.casefold() not in {p.casefold() for p in prior},
                    "case-only mate alias "+key)
            ids.add(key.casefold())
            if key in prior and _equivalent(prior[key],row,index):
                unchanged.append(key)
                continue
            patch["replace" if key in prior else "add"].append(row)
            selected.append(dict(id=key,kind=row["kind"],a=row["a"]["instance"],b=row["b"]["instance"],
                                 keys=_bindings(index,[row])[key],reverse=row.get("reverse")))
    changed = bool(remove or patch["replace"] or patch["add"])
    require(changed,"no requested change, baseline already uses the selected references")
    valid_baseline = True
    if repair:
        try:
            _validate(request)
        except (ValueError,TypeError,KeyError):
            valid_baseline = False
    if repair and valid_baseline:
        result = mate_patch(request,patch)["request"]
    else:
        # Invalid offline drafts may be salvaged by an explicit replacement
        # or removal. Never stage such a baseline for a native in-place edit.
        dropped = set(remove) | {s["id"] for s in patch["replace"]}
        keep = [s for s in request["mates"] if s["id"] not in dropped]
        result = dict(request,operation="assemble",mates=keep+patch["replace"]+patch["add"])
    diagnosis = mate_diagnose(result,intent)
    offsets = [_plane_offset(step,index.bodies,automatic=step["id"] in automatic)
               for step in result["mates"] if step["kind"] in ("distance","limit_distance")]
    for step in result["mates"]:
        if step["kind"] in ("gear","worm_gear","rack_pinion") and diagnosis["status"]=="OK":
            require(_compatible(step,frame,index.bodies,targets),
                    step["id"]+": retained transmission does not follow the intended axis")
    report = _status("repair" if repair else "build","OK" if diagnosis["status"]=="OK" else "FAIL",
                     before=before,diagnosis=diagnosis,rules_sha256=_sha(rules),intent_sha256=_sha(intent),
                     input_sha256=_sha(request),selected=selected,unchanged=unchanged,
                     plane_offsets=offsets,
                     patch_replayable=repair and valid_baseline,**index.info())
    if diagnosis["status"]!="OK":
        return report,None,None
    _encode(result)
    report["bindings"] = mate_resolve(result,index.catalog)["bindings"]
    return report,result,patch if repair else None


def mate_from_receipt(job,results,out):
    """Rebind the historical entities to the explicit digests of the matching saved parts."""
    job = local(job)
    dest = new_output(out)
    require(job.is_file() and job.name.lower()=="job.json","expected staged job.json")
    raw = _read(job,JOB_LIMIT)
    spec = decode(raw)
    _validate(spec)
    require(spec["operation"]=="assemble" and "source_dir" not in spec,"use the staged, assembled job.json")
    digest = sha256(raw).hexdigest()
    folder = local(results)
    require(not any(local(path).exists() for path in (folder/"failure.json",folder.parent/"worker-error.json",
                                                     folder.parent/"lab-error.json")),"failed session receipt")
    require(folder.is_dir() and not dest.is_relative_to(folder),"use a fresh directory outside the archive")

    def read(name):
        data = _read_local(folder/(name+".json"),32<<20)
        require(type(data) is dict and type(data.get("schema")) is int and data["schema"]==1 and
                data["job_sha256"]==digest,"receipt not bound to job.json: "+name)
        return data

    result,catalog = read("result"),read("catalog")
    require(result["assembly"]==spec["name"]+".SLDASM" and result["relocated_reopen"] is True and
            result["operation"]=="assemble" and result["status"]=="COMPONENT_FINISHED",
            "expected a completed native assembly record with relocated reopening")
    expected = ["inserted","catalog","assembled","saved","reopened","rebuilt","interference"]
    _expect(result,records=[s+".json" for s in expected],documents_remaining=0,initial_interferences=0,
            client_drag_verified=False,engineering_release=False,exit="UNVERIFIED")
    bindings = {row["id"]:row for row in mate_resolve(spec,catalog)["bindings"]}
    inserted = read("inserted")
    _expect(inserted,mates=[])
    initial = _states(inserted,spec)
    for phase in ("assembled","saved","reopened","rebuilt"):
        data = read(phase)
        state = _states(data,spec)
        _mates(data,spec,bindings)
        require(initial==state,"occurrence names or configurations changed")
    interference = read("interference")
    _expect(interference,initial=0,relocated=0,full_travel_checked=False)
    sources = [p["file"] for p in spec["parts"]]
    for stage in ("package","relocated"):
        package = local(folder/stage)
        _inventory(package,[result["assembly"],*sources])
        inventory,_ = read_set(package,result["assembly"],sources)
        hashes = {f["name"]:f["sha256"] for f in inventory["files"]}
        require(hashes==result["files"],"archived model set does not match receipt: "+stage)
    warnings = result["open_warnings"]
    require(type(warnings) is dict and warnings.keys()==hashes.keys() and
            all(type(v) is int and v in (0,2,32,34) for v in warnings.values()),"missing or unexpected open warning")
    for part in spec["parts"]:
        require(part.get("sha256",hashes[part["file"]])==hashes[part["file"]],"original import changed")
        require(part.get("plate",{}).get("profile")!="radial_cam",
                "radial cam paths require the original generated stocks")
    imported = dict(_discovery(spec),source_dir=str(package),
                    parts=[dict(file=f,sha256=hashes[f]) for f in sources])
    rebound = dict(catalog,job_sha256=_job_id(imported))
    index = Catalog(imported,rebound)
    names = {k:v[0] for k,v in initial.items()}
    report = _status("from-receipt","BOUND",original_job_sha256=digest,
                     original_catalog_sha256=_sha(catalog),source_model_sha256=hashes,**index.info(),
                     archived_initial_interferences=interference["initial"],
                     archived_open_warnings=result.get("open_warnings"),archived_exit=result.get("exit"),
                     scope="catalog rebound offline to archived part digests; no new CAD discovery")
    with _publish(dest) as staged:
        for name,value in (("discover",imported),("catalog",rebound),("names",names),("binding",report)):
            _save(staged/(name+".json"),value)
    return report


def register(sub):
    for command,help_text in COMMANDS.items():
        op = command.removeprefix("mate-")
        p = sub.add_parser(command,allow_abbrev=False,help=help_text,description=help_text)
        p.add_argument("source",help="discover, baseline assembly, or archived job.json")
        if op!="scan":
            p.add_argument("--out",required=True,help="new output directory")
        if op=="from-receipt":
            p.add_argument("--results",required=True,help="archived lab/results folder")
            continue
        p.add_argument("--catalog",help="matching discovery catalog, required for imports")
        if op=="scan":
            p.add_argument("--between",nargs=2,metavar=("A","B"))
            continue
        p.add_argument("--rules",required=True,help="schema 1 joint rules")
        p.add_argument("--intent",required=True,help="complete independent motion intent")
        if op=="repair":
            p.add_argument("--model",help="unchanged managed assembly folder")
            p.add_argument("--names",help="baseline occurrence names, required with --model")


def _verify_sources(spec,base):
    imported = [p for p in spec["parts"] if "sha256" in p]
    if not imported:
        return None
    directory = _source(spec,base)
    remaining = MAX_BYTES
    for p in imported:
        source = local(directory/p["file"])
        require(source.parent==directory and source.is_file(),"missing local part "+p["file"])
        digest,size = _stream(source,remaining)
        require(digest==p["sha256"],"digest mismatch for "+p["file"])
        remaining -= size
    return directory


def mate_scan(discovery,*,catalog=None,between=None,base="."):
    """Check declared imports and inspect candidates without writing an assembly."""
    index = Catalog(discovery,catalog)
    _verify_sources(discovery,base)
    return index.scan(between)


def mate_build(discovery,rules,intent,*,catalog=None,out=None,base="."):
    """Return an in-memory draft, or publish a complete new job if out is specified."""
    return _stage(discovery,rules,intent,catalog,out,base,repair=False)


def mate_repair(request,rules,intent,*,catalog=None,out=None,base=".",model=None,names=None):
    """Prepare an explicit patch. Managed edits require a fresh output directory."""
    return _stage(request,rules,intent,catalog,out,base,repair=True,model=model,names=names)


def _stage(source,rules,intent,catalog,out,base,*,repair,model=None,names=None):
    managed = model is not None
    require(managed==(names is not None),"use --model and --names together")
    require(not managed or out is not None,"managed copies require a new output directory")
    dest = new_output(out) if out is not None else None
    report,result,patch = plan_jobs(source,rules,intent,catalog=catalog,repair=repair,managed=managed)
    if result is None:
        return report
    if managed:
        model = local(model)
        require(not dest.is_relative_to(model),"output must be outside the managed source model")
    if "source_dir" in result:
        directory = _verify_sources(result,base)
        require(dest is None or not dest.is_relative_to(directory),"output must be outside the source model")
        result = dict(result,source_dir=str(directory))
    require(managed or "source_dir" in result or all("plate" in p for p in result["parts"]),
            "imported parts require source_dir")
    _encode(result)
    if dest is None:
        return dict(report,status="DRAFT",request=deepcopy(result),patch=deepcopy(patch))
    with _publish(dest) as staged:
        if managed:
            prepared = mate_edit(source,model,names,patch,staged/"job")
        else:
            prepared = mate_prepare(result,staged/"job",base=base)
        prepared["artifact"] = str(dest/"job"/"job.json")
        report.update(status="PREPARED",prepared=prepared,request_sha256=_sha(result))
        for name,value in (("request",result),("patch",patch),("report",report)):
            if value is not None:
                with (staged/(name+".json")).open("xb") as f:
                    f.write(_encode(value) if name!="report" else json.dumps(value,allow_nan=False,indent=2).encode())
    return report

def dispatch(args):
    if args.operation=="mate-from-receipt":
        return mate_from_receipt(args.source,args.results,args.out)
    stdin = args.source=="-"
    base = Path.cwd() if stdin else local(args.source).parent
    source = decode(_read("-",JOB_LIMIT)) if stdin else _read_local(args.source)
    catalog = _read_local(args.catalog,32<<20) if args.catalog is not None else None
    require(args.catalog is None or type(catalog) is dict,"expected a supplied catalog")
    if args.operation=="mate-scan":
        return mate_scan(source,catalog=catalog,between=args.between,base=base)
    rules,intent = _read_local(args.rules),_read_local(args.intent)
    if args.operation=="mate-build":
        return mate_build(source,rules,intent,catalog=catalog,out=args.out,base=base)
    require((args.names is None)==(args.model is None),"use --model and --names together")
    names = None if args.names is None else _read_local(args.names)
    return mate_repair(source,rules,intent,catalog=catalog,out=args.out,base=base,model=args.model,names=names)
