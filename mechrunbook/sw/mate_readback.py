"""Read-only comparison of staged assembly intent, native receipts and optional poses."""

from math import atan2, hypot, isclose, pi, remainder

from . import radial_cam
from .files import _stream
from .mate_diagnose import mate_diagnose
from .mate_edit import validate_edit
from .mate_evidence import _seated
from .mate_host import _check_mobility, _job, _read_doc, mate_audit
from .mates import (CONCENTRIC, DIRECTION, LENGTH, _cross, _delta, _digest,
                    _dot, _vector, _read_local, _result, _world, mate_resolve)
from .native import _expect, _file, _inventory
from .validation import fields, local, number, require

COMMANDS = {
    "mate-readback": "sw mate-readback JOB --results DIR [--intent FILE] [--motion FILE] [--raw FILE] : compare saved native mate receipts offline"
}

_STAGES = ("assembled", "saved", "reopened", "rebuilt")
_DRIVES = ("gear", "worm_gear", "rack_pinion")
_ERRORS = (ValueError, LookupError, TypeError, OSError, ArithmeticError, AttributeError)
_LINEAR = 1e-3  # mm in external samples
_ANGULAR = 1e-5  # radians


def _roots(results):
    path = local(results)
    require(path.is_dir(), "missing results directory")
    if local(path/"lab").is_dir():
        return path, local(path/"lab"/"results")
    if path.name.casefold()=="lab" and local(path/"results").is_dir():
        return path.parent, local(path/"results")
    if path.name.casefold()=="results" and path.parent.name.casefold()=="lab":
        return path.parent.parent, path
    if (path/"result.json").is_file() or (path/"catalog.json").is_file():
        return None, path
    return path, local(path/"lab"/"results")


def _strict(job, root):
    if root is None:
        return dict(status="UNAVAILABLE", reason="no session directory")
    try:
        return mate_audit(job, root)
    except _ERRORS as exc:
        return dict(status="REJECTED", reason=str(exc))


def _process(root, digest):
    """A partial component result cannot override a failure at process shutdown."""
    if root is None:
        return dict(status="UNKNOWN", receipts={})
    records, errors = {}, []
    for name in ("lab/worker-error", "lab/lab-error", "lab/worker", "lab/lab", "execute"):
        file = local(root/(name+".json"))
        if not file.exists():
            continue
        try:
            row = _read_doc(file)
            _expect(row, job_sha256=digest)
            records[name] = {key:row[key] for key in ("stage","status","sw_exit_code","sw_exit_hex",
                             "worker_exit_code","component","error") if key in row}
            if (name.endswith("-error") or row.get("status")=="ERROR" or
                    type(row.get("sw_exit_code")) is not int or row["sw_exit_code"]!=0 or
                    name in ("lab/lab","execute") and (type(row.get("worker_exit_code")) is not int or
                    (row.get("status"),row["worker_exit_code"]) not in (("UNVERIFIED",3),("INTERFERENCE",1)))):
                errors.append(name)
        except _ERRORS as exc:
            records[name] = dict(error=str(exc))
            errors.append(name)
    after = local(root/"after.json")
    if after.is_file():
        try:
            record = _read_doc(after)
            if type(record.get("host_exit")) is not int or record["host_exit"] not in (1,3):
                errors.append("after")
            records["after"] = dict(host_exit=record.get("host_exit"))
        except _ERRORS as exc:
            records["after"] = dict(error=str(exc))
            errors.append("after")
    status = "ERROR" if errors else ("EXIT_ZERO_RECORDED" if all(
        k in records for k in ("lab/worker","lab/lab","execute")) else "UNKNOWN")
    return dict(status=status, receipts=records, problems=errors)


def _archive(folder, spec, digest, edit):
    result = _read_doc(folder/"result.json")
    entry = spec["name"]+".SLDASM"
    _expect(result, operation="assemble", job_sha256=digest, assembly=entry, relocated_reopen=True,
            documents_remaining=0, client_drag_verified=False, engineering_release=False, exit="UNVERIFIED")
    hits = result["initial_interferences"]
    require(type(hits) is int and hits>=0, "invalid interference count")
    _expect(result, status="INTERFERENCE" if hits else "COMPONENT_FINISHED")
    files = result["files"]
    names = {item["file"] for item in spec["parts"]} | {entry}
    require(type(files) is dict and files.keys()==names, "wrong saved file inventory")
    warnings = result.get("open_warnings")
    warning_keys = names | ({"edit:"+entry} if edit else set())
    require(type(warnings) is dict and warnings.keys()==warning_keys and all(
            type(v) is int and v in (0,2,32,34) for v in warnings.values()), "missing or unexpected open warnings")
    dof = result.get("instantaneous_dof")
    require(type(dof) is int and 0<dof<=6*(len(spec["instances"])-1), "invalid instantaneous mobility")
    _check_mobility(spec,dof)
    for name in names:
        _digest(files[name])
    for part in spec["parts"]:
        name = part["file"]
        if "sha256" in part:
            require(files[name]==part["sha256"], "source part changed: "+name)
        if edit:
            require(files[name]==edit["files"][name], "edit changed a part: "+name)
    if edit:
        require(files[entry]!=edit["files"][entry], "edit did not change assembly bytes")
    for sub in ("package","relocated"):
        directory = local(folder/sub)
        _inventory(directory,names)
        for name in sorted(names):
            require(_stream(_file(directory/name),1<<32)[0]==files[name], sub+" changed: "+name)
    checks = _read_doc(folder/"interference.json")
    _expect(checks, job_sha256=digest, initial=hits, relocated=hits, full_travel_checked=False)
    return dict(assembly_sha256=files[entry], files=len(names), initial_interferences=hits,
                records=result["records"], open_warnings=warnings, instantaneous_dof=dof)


def _by_id(rows, expected, label):
    require(type(rows) is list, "missing "+label+" array")
    result = {}
    for row in rows:
        require(type(row) is dict and type(row.get("Id")) is str, "missing "+label+" Id")
        key = row["Id"]
        require(key in expected and key not in result, "duplicate or unknown "+label+" "+key)
        result[key] = row
    require(result.keys()==expected.keys(), "missing "+label+" "+", ".join(sorted(expected.keys()-result.keys())))
    return result


def _states(doc, spec, baseline=None, *, moving=False):
    bodies = {x["id"]:x for x in spec["instances"]}
    states = _by_id(doc["instances"], bodies, "instance")
    names = set()
    result = {}
    for key, row in states.items():
        target = bodies[key]
        _expect(row, File=target["file"], Fixed=key==spec["base"])
        name, config = row["Name"],row["Config"]
        require(all(type(x) is str and x.strip() for x in (name,config)) and name.casefold() not in names,
                "invalid occurrence or configuration: "+key)
        names.add(name.casefold())
        if baseline is not None:
            require((name,config)==(baseline[key]["Name"],baseline[key]["Config"]),
                    "occurrence or configuration changed: "+key)
        require(type(row["Constraint"]) is int and row["Constraint"] in (2,3),
                "invalid constraint status: "+key)
        body = dict(origin_mm=row["Origin"], rotation=row["Rotation"])
        # Round-off in measured unit vectors may be a few ulps above 1.
        # Keep the original values for comparison and test orthonormality separately.
        _vector(body["origin_mm"])
        _vector(body["rotation"],9,1+1e-8)
        r = body["rotation"]
        u,v,w = r[:3], r[3:6], r[6:]
        require(all(abs(hypot(*a)-1)<=1e-8 for a in (u,v,w)) and abs(_dot(u,v))<=1e-8 and
                hypot(*_delta(_cross(u,v),w))<=1e-8,"nonrigid occurrence: "+key)
        if not moving or key==spec["base"]:
            for field,tol in (("origin_mm",LENGTH),("rotation",DIRECTION)):
                require(max(map(abs,_delta(body[field],target[field])))<=tol, "pose changed: "+key+" "+field)
        result[key]=body
    return states,result


def _pair(row):
    return [(row["First"],row["KeyA"]),(row["Second"],row["KeyB"])]


def _close(x,y):
    return isclose(x,y,rel_tol=1e-8,abs_tol=0.)


def _compare(step, row, binding):
    """Only a reciprocal with reversed gear operands is algebraically equivalent."""
    kind = step["kind"]
    pair = [(binding[s]["instance"],binding[s]["key"]) for s in ("a","b")]
    actual = _pair(row)
    swapped = actual==pair[::-1]
    require(actual==pair or swapped and kind in (*CONCENTRIC,"parallel","coincident","gear","worm_gear"),
            "wrong instance, entity key or ordered roles")
    _expect(row,Kind=kind,Locked=kind=="concentric_locked")
    findings = []
    if kind in _DRIVES:
        require(type(row.get("Reverse")) is bool, "invalid Reverse")
        if row["Reverse"]!=bool(step["reverse"]):
            findings.append("direction_flag")
        if kind=="rack_pinion":
            pitch = number(row["PitchDiameter"],"pitch diameter",0,1e4)
            require(pitch>0 and abs(pitch-step["pitch_diameter_mm"])<=LENGTH, "wrong pitch diameter")
        else:
            n,d = (number(row[k],k,0,1e12) for k in ("Numerator","Denominator"))
            require(min(n,d)>0, "invalid gear terms")
            ratio = step["numerator"]/step["denominator"]
            effective = d/n if swapped else n/d
            if not _close(effective,ratio):
                require(not swapped and _close(effective,1/ratio), "wrong gear magnitude for bound entities")
                findings.append("reciprocal_readback")
            elif swapped:
                findings.append("swapped_gear_operands")
            elif not (_close(n,step["numerator"]) and _close(d,step["denominator"])):
                findings.append("scaled_ratio")
    elif kind=="cam_follower":
        require(type(row.get("Alignment")) is int and row["Alignment"] in (0,1,2), "invalid cam alignment")
        if row["Alignment"]!=2:
            findings.append("resolved_cam_alignment")
    else:
        if swapped:
            findings.append("symmetric_operand_order")
        _expect(row,Alignment=int(step["alignment"]=="opposed"))
        if kind in ("distance","limit_distance"):
            _expect(row,Flip=bool(step["flip"]))
            for k in (("Distance","Min","Max") if kind=="limit_distance" else ("Distance",)):
                actual = number(row[k],k,0,1e6)
                require(abs(actual-step[k.lower()+"_mm"])<=LENGTH, "wrong "+k)
    return findings


def _drift(old, new, kind):
    tracked = ["Kind","Locked","First","Second","KeyA","KeyB"]
    if kind in _DRIVES:
        tracked += ["Reverse"]
        tracked += ["PitchDiameter"] if kind=="rack_pinion" else ["Numerator","Denominator"]
    else:
        tracked += ["Alignment"]
        if kind in ("distance","limit_distance"):
            tracked += ["Flip","Distance"]
        if kind=="limit_distance":
            tracked += ["Min","Max"]
    changes = []
    for key in tracked:
        a,b = old.get(key),new.get(key)
        if type(a) in (int,float) and type(b) in (int,float) and key!="Alignment":
            if isclose(a,b,rel_tol=1e-10,abs_tol=1e-10):
                continue
        elif type(a) is type(b) and a==b:
            continue
        changes.append(key)
    return changes


def _axis_turn(before, now, axis):
    """Signed shortest step about a stationary axis from two row-basis rotations."""
    a,b = before["rotation"],now["rotation"]
    j = min((0,3,6),key=lambda i:abs(_dot(a[i:i+3],axis)))
    x,y = a[j:j+3],b[j:j+3]
    angle = atan2(_dot(axis,_cross(x,y)), _dot(x,y)-_dot(x,axis)*_dot(y,axis))
    require(abs(angle)<pi-.01, "near half-turn, sample more densely")
    return angle


def _travel(ref, bodies, *, linear=False):
    name = ref["instance"]
    first = bodies[0][name]
    p,n = _world(ref,first)
    values = [0.]
    for previous, current in zip(bodies,bodies[1:]):
        item = current[name]
        q,direction = _world(ref,item)
        delta = _delta(q,p)
        if linear:
            require(max(map(abs,_delta(item["rotation"],first["rotation"])))<=_ANGULAR and
                    hypot(*_cross(delta,n))<=_LINEAR, "rack departed from guide")
            values.append(_dot(delta,n))
        else:
            require(hypot(*_delta(direction,n))<=_ANGULAR and hypot(*delta)<=_LINEAR,
                    "axis rotated or shifted during measurement")
            values.append(values[-1]+_axis_turn(previous[name],item,n))
    return values


def _bidirectional(values, tolerance):
    changes = _delta(values[1:],values[:-1])
    return min(changes)<-2*tolerance and max(changes)>2*tolerance


def _evidence(step, bodies):
    """Compare two measured channels in a declared coordinate convention."""
    rack = step["kind"]=="rack_pinion"
    left = _travel(step["a"],bodies,linear=rack)
    right = _travel(step["b"],bodies)
    reverse = bool(step["reverse"])
    if rack:
        factor = (-1 if reverse else 1)*step["pitch_diameter_mm"]/2
        x,y,unit = right,left,"mm"
    else:
        factor = (1 if reverse else -1)*step["numerator"]/step["denominator"]
        if step["kind"]=="gear":
            n,m = (_world(step[k],bodies[0][step[k]["instance"]])[1] for k in ("a","b"))
            if _dot(n,m)<0:
                factor *= -1
        x,y,unit = left,right,"rad"
    tol = _LINEAR if rack else _ANGULAR
    expected = [v*factor for v in x]
    error = max(map(abs,_delta(y,expected)))
    positive = _bidirectional(x,_ANGULAR) and _bidirectional(expected,tol)
    # A fast shaft can cross a half-turn between samples. Never count
    # revolutions by forcing observations onto the expected branch.
    modular = None
    if not rack:
        residuals = [a-b for a,b in zip(y,expected)]
        if _close(abs(factor),round(abs(factor))) or _close(1/abs(factor),round(1/abs(factor))):
            modular = max(abs(remainder(v,2*pi*min(1.,abs(factor)))) for v in residuals)
    if error>tol and modular is not None and modular<=tol and min(1.,abs(factor))*pi>10*tol:
        state = "MODULO_ONLY"
    elif error>tol:
        state = "CONTRADICTED"
    elif not positive or not _bidirectional(y,tol):
        state = "INSUFFICIENT"
    else:
        state = "CORROBORATED"
    return dict(status=state, observable_unit=unit, shortest_step_max_error=error, tolerance=tol,
                modulo_error_rad=modular, expected_gain=factor, turns_verified=False,
                measured_gain=_dot(x,y)/_dot(x,x) if state!="MODULO_ONLY" and any(abs(v)>_ANGULAR for v in x) else None,
                shortest_step_input_range_rad=[min(x),max(x)], shortest_step_output_range=[min(y),max(y)],
                frames=len(bodies))


def _motion(doc, spec, digest, archive, baseline, issue):
    fields(doc,"schema","job_sha256","assembly_sha256","frames")
    _expect(doc,schema=1,job_sha256=digest,assembly_sha256=archive["assembly_sha256"])
    require(type(doc["frames"]) is list and 3<=len(doc["frames"])<=4096,
            "expected 3..4096 ordered pose frames")
    bodies = []
    changed = {}
    for i,frame in enumerate(doc["frames"]):
        fields(frame,"index","instances")
        _expect(frame,index=i)
        states,items = _states(frame,spec,baseline,moving=i!=0)
        for key,row in states.items():
            if row["Constraint"]!=baseline[key]["Constraint"]:
                item = changed.setdefault(key,dict(first_frame=i,observed=row["Constraint"],frames=0))
                item["frames"] += 1
        bodies.append(items)
    for key,item in changed.items():
        issue("DRIFT","motion","instance constraint differs from rebuilt state",entity=key,
              field="Constraint",initial=baseline[key]["Constraint"],**item)
    return bodies


def _cam_check(step, bodies, spec, intent):
    """Check an independently defined, fixed-axis cam with a translating follower."""
    if not intent:
        return dict(status="INSUFFICIENT", reason="guide and spindle intent required")
    motions = {x["instance"]:x for x in intent["inputs"]+intent["followers"]}
    a,b = (step[k]["instance"] for k in ("a","b"))
    drive, follower = motions.get(a,{}),motions.get(b,{})
    if drive.get("kind")!="rotation" or follower.get("kind")!="translation":
        return dict(status="INSUFFICIENT",reason="requires translating follower and fixed spindle")
    base = bodies[0]
    axis = drive["axis"]
    delta = _delta(drive["point_mm"],base[a]["origin_mm"])
    local_point = [_dot(delta,base[a]["rotation"][i:i+3]) for i in (0,3,6)]
    turns = _travel(dict(step["a"], point_mm=local_point),bodies)
    travel = _travel(dict(instance=b,point_mm=[0,0,0],
                          direction=[_dot(follower["axis"],base[b]["rotation"][i:i+3]) for i in (0,3,6)]),
                     bodies,linear=True)
    require(hypot(*_cross(axis,_world(step["a"],base[a])[1]))<=DIRECTION, "wrong intent cam axis")
    parts = {p["file"]:p for p in spec["parts"]}
    files = {i["id"]:i["file"] for i in spec["instances"]}
    shapes = [parts[files[k]]["plate"] for k in (a,b)]
    refs = [dict(direction=[0,0,1],point_mm=[shape["width_mm"]/2]*2+[0]) for shape in shapes]
    errors = []
    for frame in bodies:
        c,n = _world(refs[0],frame[a])
        f,m = _world(refs[1],frame[b])
        require(hypot(*_cross(n,m))<=DIRECTION,"cam and follower axes ceased to be parallel")
        delta = _delta(f,c)
        z = _dot(delta,n)
        lo,hi = sorted((z,z+shapes[1]["thickness_mm"]*_dot(m,n)))
        require(min(hi,shapes[0]["thickness_mm"])-max(lo,0)>LENGTH,"lost axial overlap")
        if step["a"]["surface"]=="cam_path":
            r = frame[a]["rotation"]
            angle = atan2(_dot(delta,r[:3]),_dot(delta,r[3:6]))
            pitch,_ = radial_cam.pitch_at(shapes[0]["pitch_mm"],angle)
        else:
            pitch = sum(s["width_mm"] for s in shapes)/2
        errors.append(abs(hypot(*_cross(delta,n))-pitch))
    ok = _bidirectional(turns,_ANGULAR) and _bidirectional(travel,_LINEAR)
    state = "CONTACT_SAMPLED" if ok else "INSUFFICIENT"
    return dict(status="CONTRADICTED" if max(errors)>_LINEAR else state,frames=len(bodies),
                max_radial_error_mm=max(errors),sample_tolerance_mm=_LINEAR,design_tolerance_mm=LENGTH,
                within_design_tolerance=max(errors)<=LENGTH,travel_range_mm=[min(travel),max(travel)],
                alignment_equivalence_verified=False)


def _inspect(folder, spec, digest, edit, original, intent, motion, issue, findings):
    stages = {}
    archive = {}
    try:
        archive = _archive(folder,spec,digest,edit)
        if archive["initial_interferences"]:
            issue("INTERFERENCE","interference","initial or relocated interference")
    except _ERRORS as exc:
        issue("MISMATCH","archive",str(exc))
    phases = (["original","catalog","changes"] if edit else ["inserted","catalog"])+list(_STAGES)+["interference"]
    if archive:
        records = archive["records"]
        # Never follow receipt-supplied paths. Unknown additions remain visible.
        expected = [p+".json" for p in phases]
        if type(records) is not list or any(type(k) is not str for k in records) or (
                [k for k in records if k in expected]!=expected):
            issue("MISMATCH","archive","missing or reordered canonical records")
        elif records!=expected:
            issue("UNVERIFIED","archive","additional records outside the canonical sequence")
    documents = {}
    for key in phases:
        try:
            doc = _read_doc(folder/(key+".json"))
            _expect(doc,job_sha256=digest)
            documents[key] = doc
        except _ERRORS as exc:
            issue("MISMATCH",key,str(exc))
    bindings = {}
    if "catalog" in documents:
        for view,recipe in (("target",spec),("original",original)):
            if recipe is not None:
                try:
                    rows = mate_resolve(recipe,documents["catalog"])["bindings"]
                    bindings[view] = {row["id"]:row for row in rows}
                except _ERRORS as exc:
                    issue("MISMATCH","catalog",str(exc),entity=view)
    if edit and "changes" in documents:
        old = {m["id"]:m for m in original["mates"]}
        new = {m["id"]:m for m in spec["mates"]}
        try:
            _expect(documents["changes"],source_files=edit["files"],
                    removed=[k for k,v in reversed(list(old.items())) if new.get(k)!=v],
                    created=[k for k,v in new.items() if old.get(k)!=v])
        except _ERRORS as exc:
            issue("MISMATCH","changes",str(exc))

    collected = {}
    baseline = first = None
    for stage in (phases[0],*_STAGES):
        if stage not in documents:
            continue
        doc = documents[stage]
        recipe = original if stage=="original" else spec
        view = "original" if stage=="original" else "target"
        expected = {m["id"]:m for m in recipe["mates"]} if stage!="inserted" else {}
        comparisons = {}
        stages[stage] = dict(instances=doc.get("instances"), mates=doc.get("mates"), comparisons=comparisons)
        try:
            states,_ = _states(doc,recipe,baseline)
            if stage==phases[0]:
                baseline = states
                if edit:
                    require({k:r["Name"] for k,r in states.items()}==edit["names"],"edit occurrence names changed")
            rows = _by_id(doc["mates"],expected,"mate")
            for key,row in states.items():
                if row["Constraint"]==3 and key!=recipe["base"] and not _seated(key,recipe,doc):
                    issue("UNVERIFIED",stage,"unexpected fully constrained moving occurrence",entity=key,
                          field="Constraint",observed=3)
                if first and first[0][key]["Constraint"]!=row["Constraint"]:
                    issue("DRIFT",stage,"instance constraint changed from assembled state",entity=key,
                          field="Constraint",initial=first[0][key]["Constraint"],observed=row["Constraint"])
            for key,step in expected.items():
                if first:
                    changed = _drift(first[1][key],rows[key],step["kind"])
                    if changed:
                        issue("DRIFT",stage,"mate readback changed from assembled state",entity=key,fields=changed)
                if view not in bindings:
                    comparisons[key]=["unbound"]
                    continue
                try:
                    notes = _compare(step,rows[key],bindings[view][key])
                    comparisons[key] = notes or ["match"]
                    for detail in notes:
                        collected.setdefault((view,key,detail),[]).append(stage)
                except _ERRORS as exc:
                    comparisons[key] = ["mismatch"]
                    issue("MISMATCH",stage,str(exc),entity=key)
            if stage=="assembled":
                first = states,rows
        except _ERRORS as exc:
            issue("MISMATCH",stage,str(exc))
    evidence = {}
    if motion is not None:
        try:
            require(baseline is not None and archive and "target" in bindings and
                    all(k in documents for k in _STAGES), "incomplete motion binding")
            rebuilt,_ = _states(documents["rebuilt"],spec,baseline)
            bodies = _motion(motion,spec,digest,archive,rebuilt,issue)
            for step in spec["mates"]:
                key = step["id"]
                try:
                    if step["kind"] in _DRIVES:
                        evidence[key] = _evidence(step,bodies)
                    elif step["kind"]=="cam_follower":
                        evidence[key] = _cam_check(step,bodies,spec,intent)
                    else:
                        continue
                except _ERRORS as exc:
                    evidence[key] = dict(status="CONTRADICTED",reason=str(exc))
                state = evidence[key]["status"]
                if state in ("CONTRADICTED","INSUFFICIENT","MODULO_ONLY"):
                    issue("MISMATCH" if state=="CONTRADICTED" else "UNVERIFIED",
                          "motion",state,entity=key)
        except _ERRORS as exc:
            issue("MISMATCH","motion",str(exc))

    for (view,key,detail),seen in collected.items():
        classification = "EQUIVALENT"
        if detail in ("direction_flag","reciprocal_readback","resolved_cam_alignment"):
            classification = "UNVERIFIED"
            if view=="target" and seen==list(_STAGES) and detail!="resolved_cam_alignment" and not any(
                    r.get("entity")==key and r["category"] in ("DRIFT","MISMATCH") for r in findings):
                state = evidence.get(key,{}).get("status")
                if state=="CORROBORATED":
                    classification = "MOTION_CORROBORATED"
                elif state=="CONTRADICTED":
                    classification = "MISMATCH"
        issue(classification,view,detail,entity=key,stages=seen)
    return archive,bindings,stages,evidence


def _raw_evidence(raw, spec, digest, archive, stages, evidence, bindings, issue):
    """Supplemental observations are untrusted. Preserve their exact declared scope."""
    if raw is None:
        return dict(status="NOT_SUPPLIED",provenance_verified=False)
    fields(raw,"schema","job_sha256","assembly_sha256","source_sha256","observations")
    _expect(raw,schema=1,job_sha256=digest,assembly_sha256=archive["assembly_sha256"])
    _digest(raw["source_sha256"])
    rows = raw["observations"]
    require(type(rows) is list and 0<len(rows)<=8192,"invalid supplemental observation count")
    drives = {m["id"]:m for m in spec["mates"] if m["kind"] in (*_DRIVES,"cam_follower")}
    require(drives and all(stage in stages for stage in _STAGES),"missing mechanical mates or stage records")
    structured = {stage:{r["Id"]:r for r in stages[stage]["mates"] if r["Id"] in drives}
                  for stage in _STAGES}
    seen, initial, differences, coverage = set(), {}, [], {}
    for index, item in enumerate(rows):
        fields(item,"stage","binding_origin","readback")
        stage = item["stage"]
        require(stage in (*_STAGES,"unassigned"),"invalid supplemental stage")
        row = item["readback"]
        key = row["Id"]
        require(key in drives,"unknown supplemental mate")
        step = drives[key]
        origin = item["binding_origin"]
        require(origin in ("observed","catalog_inferred"),"invalid binding origin")
        require(stage=="unassigned" or (key,stage) not in seen,"duplicate supplemental stage")
        seen.add((key,stage))
        kind = step["kind"]
        keys = ["Id","Kind","First","Second","KeyA","KeyB"]
        if kind=="cam_follower":
            keys += ["Alignment","DefinitionAlignment"]
            _expect(row,DefinitionAlignment=row["Alignment"])
        elif kind=="rack_pinion":
            keys += ["DiameterType","PitchDiameter","Reverse"]
            _expect(row,DiameterType=0)
        else:
            keys += ["Numerator","Denominator","Reverse"]
        fields(row,*keys)
        observed = dict(row,Locked=False)
        detail = _compare(step,observed,bindings["target"][key])
        if key in initial:
            changed = _drift(initial[key],observed,kind)
            if changed:
                issue("DRIFT","raw","supplemental readback changed",entity=key,fields=changed,index=index)
        else:
            initial[key]=observed
        comparison_stages = _STAGES if stage=="unassigned" else (stage,)
        diffs = {s:_drift(structured[s][key],observed,kind) for s in comparison_stages}
        item_diff = {s:v for s,v in diffs.items() if v}
        coverage.setdefault(key,[]).append(stage)
        if item_diff or detail:
            differences.append(dict(index=index,entity=key,stage=stage,
                                    against_structured=item_diff,against_request=detail))
        if origin!="observed" or stage=="unassigned":
            issue("UNVERIFIED","raw","inferred binding or unknown capture stage",entity=key,index=index)
    for key,step in drives.items():
        rows_for_key = [d for d in differences if d["entity"]==key]
        complete = set(coverage.get(key,[]))==set(_STAGES) and all(
            item["binding_origin"]=="observed" for item in rows if item["readback"]["Id"]==key)
        if not complete:
            issue("UNVERIFIED","raw","incomplete stage coverage",entity=key)
        if rows_for_key:
            notes = {item for d in rows_for_key for item in d["against_request"]}
            proof = evidence.get(key,{}).get("status","NOT_SUPPLIED")
            category = "UNVERIFIED"
            if complete and notes and notes<= {"scaled_ratio","swapped_gear_operands"}:
                category = "EQUIVALENT"
            elif complete and notes and notes<= {"direction_flag","reciprocal_readback","scaled_ratio"}:
                if proof=="CORROBORATED":
                    category = "MOTION_CORROBORATED"
            issue(category,"raw","supplemental reading differs",entity=key,details=sorted(notes),
                  signed_motion=proof,coverage=coverage[key])
    return dict(status="DIFFERENCES" if differences else "NO_DIFFERENCES_IN_SUPPLIED_ROWS",
                observations=rows,source_sha256=raw["source_sha256"],coverage=coverage,
                differences=differences,provenance_verified=False)


def mate_readback(job, results, *, intent=None, motion=None, raw=None):
    """Compare a staged assembly job to read-only receipts. Optional inputs are JSON objects."""
    path,request,digest = _job(job)
    require(request["operation"]=="assemble","mate-readback requires an assembly job")
    root,folder = _roots(results)
    original,spec = validate_edit(request) if "edit" in request else (None,request)
    strict = _strict(path,root)
    process = _process(root,digest)
    findings = []

    def issue(category, stage, message, **data):
        findings.append(dict(category=category,stage=stage,message=message,**data))

    diagnosis = None
    if intent is not None:
        diagnosis = mate_diagnose(spec,intent)
        if diagnosis["status"]!="OK":
            issue("MISMATCH","intent","independent design requirements conflict with job")
    archive,bindings,stages,evidence = _inspect(folder,spec,digest,request.get("edit"),
                                             original,intent,motion,issue,findings)
    if diagnosis and archive and diagnosis["instantaneous_dof"]!=archive["instantaneous_dof"]:
        issue("MISMATCH","archive","mobility differs from diagnostic rank")
    try:
        supplemental = _raw_evidence(raw,spec,digest,archive,stages,evidence,bindings,issue)
    except _ERRORS as exc:
        supplemental = dict(status="INVALID",error=str(exc),provenance_verified=False,
                            observations=raw.get("observations") if type(raw) is dict else None)
        issue("MISMATCH","raw",str(exc))
    for name in ("failure.json","worker-error.json","lab-error.json"):
        if local(folder/name).exists():
            issue("ERROR","component","failure receipt present: "+name)
    grades = {row["category"] for row in findings}
    if "MISMATCH" in grades or "ERROR" in grades:
        comparison = "MISMATCH"
    elif "DRIFT" in grades:
        comparison = "DRIFT"
    elif "UNVERIFIED" in grades:
        comparison = "UNVERIFIED"
    elif "MOTION_CORROBORATED" in grades:
        comparison = "MOTION_CORROBORATED"
    elif "EQUIVALENT" in grades:
        comparison = "EQUIVALENT"
    else:
        comparison = "MATCH"
    if process["status"]=="ERROR" or strict["status"]=="ERROR" or "ERROR" in grades:
        status = "ERROR"
    elif "INTERFERENCE" in grades or strict["status"]=="INTERFERENCE":
        status = "INTERFERENCE"
    elif comparison in ("MISMATCH","DRIFT") or strict["status"]=="REJECTED":
        status = "FAIL"
    else:
        status = "UNVERIFIED"
    require(_stream(_file(path),1<<20)[0]==digest,"job changed during review")
    return _result("mate-readback",status,job_sha256=digest, action="edit_copy" if original else "assemble",
                   comparison_scope="structured_receipts_and_declared_supplements",
                   raw_provenance_verified=False,
                   scope="offline_receipt_comparison", strict_audit=strict, process=process,
                   comparison=comparison, findings=findings, archive=archive, stages=stages,
                   bindings=bindings, signed_motion=evidence, intent_diagnosis=diagnosis,
                   supplemental=supplemental,
                   full_travel_verified=False,provenance_verified=False,cad_started=False)


def register(sub):
    parser = sub.add_parser("mate-readback",allow_abbrev=False,help=COMMANDS["mate-readback"])
    parser.add_argument("job",help="prepared assembly job.json")
    parser.add_argument("--results",required=True,help="session directory or lab/results")
    parser.add_argument("--intent",help="independent mate-diagnose design intent JSON")
    parser.add_argument("--motion",help="ordered measured poses with job and assembly digests")
    parser.add_argument("--raw",help="supplemental native definition observations JSON")


def dispatch(args):
    intent = _read_local(args.intent) if args.intent else None
    motion = _read_local(args.motion,32<<20) if args.motion else None
    raw = _read_local(args.raw,32<<20) if args.raw else None
    return mate_readback(args.job,args.results,intent=intent,motion=motion,raw=raw)
