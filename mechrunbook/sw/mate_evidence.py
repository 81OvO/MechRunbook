"""Verify saved assembly evidence without connecting to a CAD process."""

from datetime import datetime
from math import isclose

from ..units import finite
from .files import _stream
from .mate_host import _read_doc
from .mates import _digest, _result, mate_resolve
from .native import _expect, _file, _inventory, _vector, _close, _process_error
from .validation import local, require


def _stamp(value):
    require(type(value) is str, "missing timestamp")
    t = datetime.fromisoformat(value)
    require(t.tzinfo is not None, "missing timezone")
    return t


def _monitor(root, digest, worker, code, environment, dof):
    before = _read_doc(root/"before.json")
    after = _read_doc(root/"after.json")
    _expect(before, job_sha256=digest, environment=environment, expect_dof=dof)
    _expect(after, host_exit=code, sw_pid=worker["sw_pid"])
    require(type(worker["sw_pid"]) is int and worker["sw_pid"]>0, "missing process identity")
    b, a = before["preflight"], after["logs"]
    for entry in (b,a):
        _expect(entry, hits=[], cad_pids=[])
        require(set(entry["channels"]) == {"Application","System"}, "missing event log")
    require(_stamp(a["from"]) == _stamp(b["from"]) <= _stamp(b["through"]) <= _stamp(worker["sw_start"])
            < _stamp(worker["sw_exit"]) <= _stamp(after["host_returned"])
            and (_stamp(a["through"])-_stamp(after["host_returned"])).total_seconds() >= 16,
            "observation interval does not cover the process and post-exit window")
    prefs = before["settings_before"]
    require(set(prefs) == {"AddInsStartup","General","Colors","Feature Colors"} and
            prefs == after["settings_after"], "selected settings missing or changed")
    for row in prefs.values():
        _digest(row["sha256"])
        require(type(row["count"]) is int and row["count"]>0, "empty setting sample")


def _states(doc, request):
    states = doc["instances"]
    expected = {i["id"]:i for i in request["instances"]}
    require(type(states) is list and len(states)==len(expected), "component count mismatch")
    result, names = {}, set()
    for row in states:
        key = row["Id"]
        item = expected[key]
        grounded = key==request["base"]
        _expect(row, File=item["file"], Fixed=grounded)
        require(type(row["Constraint"]) is int and (row["Constraint"]==2 or grounded and row["Constraint"]==3),
                "constraint or lock mismatch on "+key)
        name, conf = row["Name"], row["Config"]
        require(all(type(x) is str and x.strip() for x in (name,conf)) and
                name.casefold() not in names and key not in result, "duplicate or empty occurrence")
        names.add(name.casefold())
        result[key] = name, conf
        _close(_vector(row["Origin"]),item["origin_mm"],1e-5)
        _close(_vector(row["Rotation"],9),item["rotation"],1e-6)
    return result


def _mates(doc, request, bindings):
    rows = doc["mates"]
    require(type(rows) is list and len(rows)==len(bindings), "mate count changed")
    found = {x["Id"]:x for x in rows}
    require(len(found)==len(rows), "duplicate mate")
    for step in request["mates"]:
        kind = step["kind"]
        row, refs = found[step["id"]], bindings[step["id"]]
        _expect(row, Kind=kind, Locked=False)
        actual = [(row["First"],row["KeyA"]), (row["Second"],row["KeyB"])]
        pair = [(refs[k]["instance"],refs[k]["key"]) for k in ("a","b")]
        require(actual==pair or kind in ("parallel","coincident","concentric") and actual==pair[::-1],
                "wrong instance or face on "+step["id"])
        if kind=="gear":
            _expect(row, Reverse=bool(step["reverse"]))
            a,b = finite(row["Numerator"],"numerator"),finite(row["Denominator"],"denominator")
            require(a>0 and b>0 and isclose(a/b, step["numerator"]/step["denominator"],rel_tol=1e-8),
                    "gear ratio changed")
        else:
            _expect(row, Alignment=int(step["alignment"]=="opposed"))
        if kind in ("distance","limit_distance"):
            _expect(row, Flip=bool(step["flip"]))
            for k in (("Distance","Min","Max") if kind=="limit_distance" else ("Distance",)):
                require(abs(finite(row[k],k)-step[k.lower()+"_mm"])<=1e-5, "dimension changed")


def review(path, spec, digest, root):
    """Check the claimed component results and physical byte sets. No provenance claim."""
    require(root.is_dir() and not root.is_relative_to(path.parent), "separate session required")
    lab = local(root/"lab")
    folder = local(lab/"results")
    op = spec["operation"]
    errors = [local(lab/f) for f in ("worker-error.json","lab-error.json")]
    if any(f.is_file() for f in errors):
        a,b = [_read_doc(f) if f.is_file() else {} for f in errors]
        failure = _process_error(a,b,op,digest)
        detail = local(folder/"failure.json")
        if detail.is_file():
            record = _read_doc(detail)
            _expect(record, status="ERROR", job_sha256=digest)
            failure.update(component_stage=record["stage"], component_error=record["error"])
        if failure.get("sw_exit_code")==0 and failure.get("close_posted") is True:
            failure["shutdown"]="EXIT_CODE_ZERO"
        return _result("mate-audit","ERROR",job_sha256=digest,action=op,provenance_verified=False,
                       evidence_consistent=False,**failure)
    _inventory(lab, ["lab.json","worker.json","results"])
    require(not local(folder/"failure.json").exists(), "worker failure recorded")
    main = _read_doc(lab/"lab.json")
    worker = _read_doc(lab/"worker.json")
    result = _read_doc(folder/"result.json")
    require(main == _read_doc(root/"execute.json"), "inconsistent supervisor receipt")
    assembling = op=="assemble"
    entry = spec["name"]+".SLDASM" if assembling else None
    _expect(result, job_sha256=digest, operation=op, assembly=entry, relocated_reopen=assembling,
            documents_remaining=0, client_drag_verified=False, engineering_release=False, exit="UNVERIFIED")
    dof = result["instantaneous_dof"]
    require(type(dof) is int and (dof>0 if assembling else dof==0), "invalid instantaneous mobility")
    hits = result["initial_interferences"]
    require(type(hits) is int and hits>=0 if assembling else hits is None, "invalid interference result")
    status, code = ("INTERFERENCE",1) if hits else ("UNVERIFIED",3)
    _expect(result, status="INTERFERENCE" if hits else "COMPONENT_FINISHED")
    env = main["environment"]
    require(env in ("controlled-local","isolated-vm"), "unknown environment")
    for doc in (main,worker):
        _expect(doc, job_sha256=digest, sw_exit_code=0, environment=env, events="UNVERIFIED",
                settings="UNVERIFIED", engineering_release=False)
    _expect(main, tool="sw.lab", operation=op, status=status, worker_exit_code=code, active_job_processes=0)
    _expect(worker, component=result["status"])
    _monitor(root,digest,worker,code,env,dof)

    filenames = {p["file"] for p in spec["parts"]}
    if assembling:
        filenames.add(entry)
    require(type(result["files"]) is dict and set(result["files"])==filenames, "wrong file inventory")
    warnings = result["open_warnings"]
    require(type(warnings) is dict and set(warnings)==filenames and
            all(type(code) is int and code in (0,2,32,34) for code in warnings.values()), "missing or unexpected open warning")
    for part in spec["parts"]:
        if "sha256" in part:
            require(result["files"][part["file"]]==part["sha256"], "source part changed")
    for sub in (("package","relocated") if assembling else ("model",)):
        directory = local(folder/sub)
        _inventory(directory,filenames)
        for file in filenames:
            require(_stream(_file(directory/file),1<<32)[0]==result["files"][file],"saved file changed: "+file)
    phases = ["inserted","catalog"]
    if assembling:
        phases += ["assembled","saved","reopened","rebuilt","interference"]
    require(result["records"]==[k+".json" for k in phases], "unexpected record sequence")
    records = {k:_read_doc(folder/(k+".json")) for k in phases}
    for doc in records.values():
        _expect(doc, job_sha256=digest)
    baseline = _states(records["inserted"], spec)
    _expect(records["inserted"],mates=[])
    catalog = records["catalog"]
    if assembling:
        bindings = {row["id"]:row for row in mate_resolve(spec,catalog)["bindings"]}
        for stage in ("assembled","saved","reopened","rebuilt"):
            require(_states(records[stage],spec)==baseline,"occurrence or configuration changed")
            _mates(records[stage],spec,bindings)
        _expect(records["interference"], initial=hits, relocated=hits, full_travel_checked=False)
    else:
        from .mates import _local_ref
        instances = {row["id"]:row for row in spec["instances"]}
        seen = set()
        for face in catalog["faces"]:
            _local_ref(face,instances,catalog=True)
            pair = face["instance"],face["key"]
            require(pair not in seen,"duplicate face")
            seen.add(pair)
    return _result("mate-audit",status,job_sha256=digest,action=op,instances=len(baseline),mates=len(spec["mates"]),
                   instantaneous_dof=dof if assembling else None,initial_interferences=hits,
                   package=str(folder/"package"/entry) if assembling else None, catalog=str(folder/"catalog.json"),
                   reopened_file=str(folder/"relocated"/entry) if assembling else None,
                   relocated_reopen=assembling,full_travel_checked=False,scope="offline_receipt_consistency",
                   shutdown_code=0,event_hits=0,selected_settings_unchanged=True,open_warnings=warnings,
                   evidence_consistent=True,provenance_verified=False)
