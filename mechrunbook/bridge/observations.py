"""Cross-check local observations against the nominal design.

No process control, authority to run, host verdict or proof of provenance.
"""
from collections import Counter
from math import isclose
from pathlib import Path, PureWindowsPath

from .. import artifacts
from ..agent.cli import _digest, _regular
from ..solid.spec import require
from .design import design, validate, annulus


def near(x, target, tol=.0001):
    return type(x) in (int,float) and isclose(x,target,abs_tol=tol,rel_tol=0)


def vector(values, expected, tol=.0001):
    return type(values) is list and len(values)==len(expected) and all(
        near(x,y,tol) for x,y in zip(values,expected))


def position(pose, xyz):
    return (type(pose) is list and len(pose)==16 and vector(pose[:9],[1,0,0,0,1,0,0,0,1],1e-6)
            and vector(pose[9:12],[x/1000 for x in xyz],1e-7) and near(pose[12],1,1e-7))


def drag(data, home, travel):
    sign = data["sign"]
    rows = data["samples"]
    if (type(sign) is not int or sign not in (-1,1) or data["source"]!="drag_api" or
            data["begun"] is not True or data["ended"] is not True or
            [x["step"] for x in rows]!=["initial"]+15*["held"]+["released","rebuilt"]):
        return False
    low = home-travel
    start, end = (home,low) if sign<0 else (low,home)
    for i,row in enumerate(rows):
        target = start+sign*travel*min(i,12)/12
        if i in (13,14,15):
            command = end+sign*(.2,1,3)[i-13]
            if not near(row["command_mm"],command):
                return False
        if 1<=i<12 and row["reply"] is not True:
            return False
        if 1<=i<=12 and not near(row["command_mm"],target):
            return False
        if not (position(row["pose"],[0,0,target]) and position(row["ground"],[0,0,0])
                and row["ram_fixed"] is False and row["bed_fixed"] is True
                and near(row["gap_mm"], target-low) and near(row["upper_gap_mm"],home-target)):
            return False
    return True


def plate_link(row, p, t):
    eq = row["equations"]
    return (near(row["depth_mm"],t) and "MR_Plate" in row["dimension"] and
            {x["name"] for x in row["features"]}=={"MR_Plate","MR_Bore"} and
            len(eq)==2 and eq[0]["global"] is True and eq[1]["global"] is False and
            "MR_Plate" in eq[1]["expression"] and
            all("MR_Gauge" in x["expression"] and near(x["value"],t) for x in eq) and
            vector(row["spans_mm"],[p["length"],p["width"],t]) and
            vector(row["centroid_mm"],[0,0,t/2]))


def assembly(row, parts, p):
    folder = PureWindowsPath(row["path"]).parent
    pending = [(k+".SLDPRT",pos) for k,part in parts.items() for pos in part["origins_mm"]]
    pending.append(("Bed.SLDASM",[0,0,0]))
    for comp in row["components"]:
        matches = [(f,xyz) for f,xyz in pending if comp["file"]==f and position(comp["pose"],xyz)]
        if (len(matches)!=1 or PureWindowsPath(comp["path"])!=folder/comp["file"] or
                comp["suppressed"] is not False or comp["virtual_part"] is not False or
                comp["hidden"] is not False):
            return False
        pending.remove(matches[0])
        fixed = comp["file"] not in ("Ram.SLDPRT","Ring.SLDPRT")
        if (comp["grounded"] is not fixed or comp["status"] not in (2,3) or
                PureWindowsPath(comp["model"])!=folder/comp["file"]):
            return False
    # The subassembly is rigid in Press. That view cannot tell us how
    # occurrences were constrained when the bed was authored.
    local = row.get("local_components",[])
    direct = {x["id"].split("/")[-1]:x for x in row["components"] if x["parent"] is not None}
    if (len(direct)!=4 or len(local)!=4 or row.get("read_only") is not True or
            row.get("pending")!=0 or PureWindowsPath(row["local_path"])!=folder/"Bed.SLDASM"):
        return False
    for member in local:
        ref = direct.pop(member["id"],None)
        if ref is None or member["file"]!=ref["file"] or not vector(member["pose"],ref["pose"],1e-7):
            return False
        fixed = member["file"]=="Foot.SLDPRT" and member["pose"][9]<0
        if (member["grounded"] is not fixed or member["status"]!=3 or
                PureWindowsPath(member["path"])!=folder/member["file"] or member["parent"] is not None):
            return False
    expected = {"MR_RingAxis":(1,"Bridge","Ring"),"MR_RingSeat":(0,"Bridge","Ring"),
                "MR_Slide":(1,"Guide","Ram"),"MR_Travel":(5,"Bridge","Ram")}
    for prefix in ("Left","Right","Guide"):
        for suffix in ("End","Seat","Edge"):
            expected["MR_"+prefix+suffix]=(0,"Bridge","Guide" if prefix=="Guide" else "Foot")
    for link in row["links"]:
        if link["name"] not in expected:
            return False
        kind,a,b=expected.pop(link["name"])
        if (link["type"]!=kind or link["locked"] is not (kind==1) or
                set(link["files"])!={a+".SLDPRT",b+".SLDPRT"} or
                link["assembly"]!=("Press.SLDASM" if "Ring" in (a,b) or "Ram" in (a,b) else "Bed.SLDASM")):
            return False
    bound = row["bound"]
    return (not pending and not expected and bound["advanced"] is True and
            near(bound["distance_mm"],p["ring_height"]+p["stroke"]) and
            near(bound["min_mm"],p["ring_height"]) and
            near(bound["max_mm"],p["ring_height"]+p["stroke"]))


def drawing(row, p, thickness, tol):
    """Reject stale views, dangling values and an unedited thickness dimension."""
    model = "Bridge.SLDPRT" if row["file"]=="Bridge.SLDDRW" else "Press.SLDASM"
    root = PureWindowsPath(row["path"]).parent
    views = row["views"]
    if len(views)<2 or not all(PureWindowsPath(v["model"])==root/model and
                               v["stale"] is False and v["scale"]>0 for v in views):
        return False
    if model=="Bridge.SLDPRT":
        dims = row["dimensions"]
        if any(x["dangling"] is not False or x["overridden"] is not False for x in dims):
            return False
        thick = [x for x in dims if near(x["mm"],thickness) and near(x["lower_mm"],-tol)
                 and near(x["upper_mm"],tol)]
        if len(thick)!=1:
            return False
        rest = list(dims)
        rest.remove(thick[0])
        for value in (p["length"],p["width"],p["hole"]):
            item = next((x for x in rest if near(x["mm"],value)), None)
            if item is None:
                return False
            rest.remove(item)
        return not rest
    items = row["rows"]
    if len(items)!=5 or {PureWindowsPath(x["part"]).stem:x["count"] for x in items}!=dict(
            Ram=1,Guide=1,Foot=2,Bridge=1,Ring=1):
        return False
    numbers = {str(x["number"]) for x in items}
    targets={str(x["number"]):root/(x["part"]+".SLDPRT") for x in items}
    return (len(numbers)==len(row["balloons"])==5 and {str(x["number"]) for x in row["balloons"]}==numbers and
            all(x["linked"] is True and x["dangling"] is False and
                PureWindowsPath(x["target"])==targets[str(x["number"])] for x in row["balloons"]) and
            vector(sorted(x["mm"] for x in row["dimensions"]),sorted([p["length"],thickness])))


def callouts(row, checks):
    if len(row["gtols"])!=1 or len(row["finishes"])!=1:
        return False
    g=row["gtols"][0]
    finish=row["finishes"][0]
    # The issue uses a fixed note and a native frame. Do not infer another value
    # from its presence. Other frame encodings require separate review.
    return (checks["flatness_mm"]==.03 and checks["parallelism_mm"]==.04 and
            checks["roughness_um"]==1.6 and
            any("平面度 0.03 mm" in n for n in row["notes"]) and
            g["format"]==1 and g["symbols"][0]=="<IGTOL-PARA>" and
            g["values"]==["0.04","","A","",""] and
            (finish["maximum"] or finish["value"])=="Ra 1.6")


def reconcile(request, records):
    result = design(request)
    p = validate(request["model"])
    c = request["checks"]
    require(type(records) is list and len(records)<=500,"invalid records")
    findings = []
    observed = Counter()
    roots = {}
    identities = {}
    drags = []
    def check(ok, message):
        if not ok:
            findings.append(message)
    parts = result["parts"]
    for entry in records:
        kind, row = entry["kind"], entry["data"]
        if kind=="annotation_insert":
            observed["initial",kind,""]+=1
            check(all(row[k] is True for k in ("datum","parallel","finish")), "annotation insertion")
            continue
        phase = row["phase"]
        key = (phase,kind,row.get("file",row.get("sign",row.get("stop",""))))
        observed[key] += 1
        label = "/".join(map(str,key))
        t = p["initial"] if phase=="initial" else p["gauge"]
        if kind in ("part","sheet","assembly"):
            path = PureWindowsPath(row["path"])
            check(path.name==row.get("file","Press.SLDASM") and
                  path.parent==roots.setdefault(phase,path.parent), label+" reference")
        if kind=="part":
            name = PureWindowsPath(row["file"]).stem
            expect = parts[name]["volume_mm3"]
            if name=="Bridge":
                expect = (p["length"]*p["width"]-annulus(p["hole"]))*t
                check(plate_link(row,p,t),label+" driven geometry")
                identity = (row["dimension"],sorted((x["name"],x["id"]) for x in row["features"]))
                check(identity==identities.setdefault("plate",identity),label+" changed feature identity")
            check(near(row["volume_mm3"],expect,.02), label+" volume")
            check(row["material"]=="Steel" and near(row["density_kg_m3"],c["steel_kg_m3"],.01)
                  and row["revision"]==result["revision"],label+" stock or revision")
            check(len(row["sketches"])==len(row["features"])>0 and
                  all(x["dangling"]==0 and x["over_defined"]==0 and x["status"] not in (4,5,6)
                      for x in row["sketches"]),label+" sketch")
        elif kind=="sheet":
            check(drawing(row,p,t,c["thickness_tol_mm"]),label+" sheet associations")
            names = sorted(x["name"] for x in row["dimensions"])
            check(len(names)==len(set(names)) and names==identities.setdefault(row["file"],names),
                  label+" changed dimension identity")
            check(sorted(v["orientation"] for v in row["views"])==[-1,1,3,7] and
                  all(v["visible"] is True and v["reference"]==v["model"] for v in row["views"]) and
                  any(v["type"]==2 and v["cut"]["label"]=="B" and v["cut"]["hatches"]>0
                      for v in row["views"]),label+" section or reference")
            check(all(x["attachments"]==1 and x["overridden"] is False and x["dangling"] is False
                      for x in row["dimensions"]), label+" dimension attachment")
            if row["file"]=="Bridge.SLDDRW":
                check(all(len(row[k])==1 and row[k][0]["attached"] is True
                          for k in ("datums","gtols","finishes")) and row["datums"][0]["label"]=="A",
                      label+" datum, tolerance or finish")
                check(callouts(row,c),label+" parallelism, flatness or roughness")
        elif kind=="assembly":
            check(assembly(row,parts,p),label+" components or stops")
        elif kind=="drag":
            drags.append((phase,row["sign"]))
            check(drag(row,result["home_mm"],p["stroke"]),label+" poses")
            check(all(position(x["seat"],parts["Ring"]["origins_mm"][0]) and
                      position(x["cap"],parts["Guide"]["origins_mm"][0])
                      for x in row["samples"]),label+" seat or guide motion")
        elif kind=="interference":
            check(type(row["count"]) is int and row["count"]==0,label+" interference")
        else:
            findings.append(label+" unknown observation")
    required = Counter()
    required["initial","annotation_insert",""] += 1
    for phase in ("initial","edited","saved","relocated"):
        full = phase in ("saved","relocated")
        for k in (list(parts) if full else ["Bridge"]):
            required[phase,"part",k+".SLDPRT"] += 1
        for k in (["Bridge","Press"] if full else ["Bridge"]):
            required[phase,"sheet",k+".SLDDRW"] += 1
        if full:
            required[phase,"assembly",""] += 1
            for sign in (-1,1):
                required[phase,"drag",sign] += 1
            for stop in ("start","lower","upper"):
                required[phase,"interference",stop] += 1
    check(observed==required,"missing, extra or duplicate observations")
    check(drags==[(k,s) for k in ("saved","relocated") for s in (-1,1)],"drag order")
    check(roots.get("saved")!=roots.get("relocated"), "same folder")
    return findings


def inspect(request, path, *, expect_sha256):
    """Read a pinned results.json and adjacent staged files, without opening any document."""
    path = Path(path)
    lab = path.parent
    _regular(lab, True)
    _regular(path)
    raw = artifacts._read(path,16*1024*1024)
    require(type(expect_sha256) is str and _digest(raw)==expect_sha256.lower(), "wrong results pin")
    data = artifacts.decode(raw)
    record = data["bridge"]
    require(data["operation"]=="bridge-issue" and record["revision"]==request["model"]["revision"],
            "wrong operation or revision")
    model = lab.parent/"reviewed-copy"/"bridge.json"
    _regular(model.parent,True)
    _regular(model)
    source = artifacts._read(model,8192)
    require(record["input"]=={"bridge.json":_digest(source)} and
            artifacts.decode(source)==request["model"], "model digest or parameters disagree")
    events = lab/"events.jsonl"
    _regular(events)
    rows = [artifacts.decode(x) for x in artifacts._read(events,64*1024*1024).splitlines()]
    require([x["details"] for x in rows if x["stage"]=="bridge"]==record["records"],
            "record and event stream disagree")
    require([x["details"] for x in rows if x["stage"]=="bridge_sample"]==
            [s for e in record["records"] if e["kind"]=="drag" for s in e["data"]["samples"]],
            "drag stream mismatch")
    require([x["details"] for x in rows if x["stage"]=="bridge_finding"]==record["issues"],
            "native findings mismatch")
    names = {"Bridge.SLDPRT","Bridge.SLDDRW","Bridge.pdf"}
    all_files = names | {"Foot.SLDPRT","Guide.SLDPRT","Ring.SLDPRT","Ram.SLDPRT",
                         "Bed.SLDASM","Press.SLDASM","Press.SLDDRW","Press.pdf"}
    for folder, files in (("models",data["sha256"]),("relocated",record["relocated"]),
                          ("prior",record["previous"])):
        root = lab/folder
        _regular(root,True)
        require(set(files)=={x.name for x in root.iterdir()}==(names if folder=="prior" else all_files),
                "unexpected bridge inventory")
        for filename, pin in files.items():
            _regular(root/filename)
            require(_digest(artifacts._read(root/filename,64*1024*1024))==pin, "model changed")
    require(record["relocated"]==data["sha256"] and
            all(record["previous"][k]!=data["sha256"][k] for k in names),"wrong copied or previous set")
    findings = reconcile(request,record["records"])
    for entry in record["records"]:
        if entry["kind"]!="assembly":
            continue
        a=entry["data"]
        def observed(stage):
            return [e["details"] for e in rows if e["stage"]==stage and e["details"]["phase"]==a["phase"]]
        scope=observed("bridge_local_scope")
        if not (len(scope)==1 and scope[0]["path"]==a.get("local_path") and
                scope[0]["count"]==4 and scope[0]["read_only"] is True and scope[0]["pending"]==0):
            findings.append(a["phase"]+" local bed scope missing or changed")
        for key,stage in (("local_components","bridge_local_member"),("components","bridge_member")):
            if [x["component"] for x in observed(stage)]!=a.get(key):
                findings.append(a["phase"]+" "+key+" event mismatch")
    require(type(record["issues"]) is list,"expected native findings")
    findings.extend(record["issues"])
    return dict(status="FAIL" if findings else "UNVERIFIED", record_sha256=_digest(raw),
                record_status="FAIL" if findings else "CONSISTENT", observations=len(record["records"]),
                issues=findings, host_status="NOT_ASSESSED", engineering_release=False,
                scope="Pinned files and recorded geometry only. Check process, warnings and drawings separately.")
