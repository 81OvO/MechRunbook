"""Verify saved assembly evidence without connecting to a CAD process."""

from datetime import datetime
from math import isclose

from ..units import finite
from .environment import describe_version
from .files import _stream
from .mate_host import _check_mobility, _read_doc
from .mates import CONCENTRIC, _digest, _result, mate_resolve
from .native import _expect, _file, _inventory, _vector, _close, _process_error
from .validation import local, require


def _stamp(value):
    require(type(value) is str, "missing timestamp")
    t = datetime.fromisoformat(value)
    require(t.tzinfo is not None, "missing timezone")
    return t


def _edition(before, after):
    start, end = before.get("preflight",{}), after.get("logs",{})
    require(type(start) is dict and type(end) is dict, "invalid event monitor receipts")
    if "application" not in before and "application" not in after and "year" not in start and "year" not in end:
        return  # Legacy reports did not identify the monitored edition.
    app = before.get("application")
    require(type(app) is dict and type(after.get("application")) is dict, "missing application version")
    info = describe_version(app.get("file_version"))
    require(info["year"] is not None, "unknown settings year")
    # Recommendations can change between review and capture.
    for key in ("file_version", "year", "service_pack"):
        for record in (app, after["application"]):
            _expect(record, **{key:info[key]})
    _expect(start, year=info["year"])
    _expect(end, year=info["year"])


def _monitor(root, digest, worker, code, environment, dof):
    before = _read_doc(root/"before.json")
    after = _read_doc(root/"after.json")
    _expect(before, job_sha256=digest, environment=environment, expect_dof=dof)
    _expect(after, host_exit=code, sw_pid=worker["sw_pid"])
    require(type(worker["sw_pid"]) is int and worker["sw_pid"]>0, "missing process identity")
    _edition(before,after)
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


def _seated(key, request, doc):
    """A support is seated only after three independent base plane mates exist."""
    from .mates import _cross, _dot
    active = {row["Id"] for row in doc.get("mates", [])}
    first = normal = None
    for step in request["mates"]:
        if step["id"] not in active or step["kind"] not in ("coincident", "distance"):
            continue
        a, b = step["a"], step["b"]
        if b["instance"] == request["base"]:
            a, b = b, a
        if a["instance"] != request["base"] or b["instance"] != key:
            continue
        direction = a["direction"]
        if first is None:
            first = direction
        elif normal is None:
            n = _cross(first, direction)
            if _dot(n, n) > 1e-12:
                normal = n
        elif abs(_dot(normal, direction)) > 1e-6:
            return True
    return False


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
        require(type(row["Constraint"]) is int and (row["Constraint"]==2 or
                row["Constraint"]==3 and (grounded or _seated(key, request, doc))),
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
    require(len(found)==len(rows) and found.keys()==bindings.keys(), "duplicate or unknown mate")
    for step in request["mates"]:
        kind = step["kind"]
        row, refs = found[step["id"]], bindings[step["id"]]
        _expect(row, Kind=kind, Locked=kind=="concentric_locked")
        actual = [(row["First"],row["KeyA"]), (row["Second"],row["KeyB"])]
        pair = [(refs[k]["instance"],refs[k]["key"]) for k in ("a","b")]
        require(actual==pair or (kind in CONCENTRIC or kind in ("parallel","coincident")) and actual==pair[::-1],
                "wrong instance or reference on "+step["id"])
        if kind=="cam_follower":
            # The native closest alignment is mandatory, with the profile first.
            _expect(row, Alignment=2)
        elif kind in ("gear","worm_gear"):
            _expect(row, Reverse=bool(step["reverse"]))
            a,b = finite(row["Numerator"],"numerator"),finite(row["Denominator"],"denominator")
            require(a>0 and b>0 and isclose(a/b, step["numerator"]/step["denominator"],rel_tol=1e-8),
                    "gear ratio changed")
        elif kind=="rack_pinion":
            _expect(row, Reverse=bool(step["reverse"]))
            pitch = finite(row.get("PitchDiameter"), "pitch diameter")
            require(0 < pitch <= 10000 and abs(pitch-step["pitch_diameter_mm"]) <= 1e-5,
                    "rack pitch diameter changed")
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
    edit = spec.get("edit")
    if edit:
        from .mate_edit import validate_edit
        original,spec = validate_edit(spec)
    errors = [local(lab/f) for f in ("worker-error.json","lab-error.json")]
    if any(f.is_file() for f in errors):
        a,b = [_read_doc(f) if f.is_file() else {} for f in errors]
        failure = _process_error(a,b,op,digest)
        failure.update(open_warnings=None)
        detail = local(folder/"failure.json")
        if detail.is_file():
            record = _read_doc(detail)
            _expect(record, status="ERROR", job_sha256=digest)
            failure.update(component_stage=record["stage"], component_error=record["error"])
            warnings=record.get("open_warnings")
            if type(warnings) is dict and all(type(v) is int for v in warnings.values()):
                failure["open_warnings"]=warnings
        if failure.get("sw_exit_code")==0 and failure.get("close_posted") is True:
            failure["shutdown"]="EXIT_CODE_ZERO"
        # Keep the first component fault visible even if the application later
        # failed at shutdown. Missing observations must not look like zero hits.
        before,after=local(root/"before.json"),local(root/"after.json")
        failure.update(event_hits=None,selected_settings_unchanged=None,post_session_pids=None)
        if before.is_file() and after.is_file():
            b0,b1=_read_doc(before),_read_doc(after)
            logs=b1.get("logs",{})
            if (b0.get("job_sha256")==digest and type(failure.get("sw_pid")) is int and failure["sw_pid"]>0
                    and b1.get("sw_pid")==failure["sw_pid"]
                    and type(logs) is dict):
                try:
                    _edition(b0,b1)
                except ValueError:
                    logs = {}
                if type(logs.get("hits")) is list:
                    failure["event_hits"]=len(logs["hits"])
                if type(logs.get("cad_pids")) is list:
                    failure["post_session_pids"]=logs["cad_pids"]
                if (logs and type(b0.get("settings_before")) is dict and type(b1.get("settings_after")) is dict
                        and set(b0["settings_before"])=={"AddInsStartup","General","Colors","Feature Colors"}):
                    try:
                        for data in (b0["settings_before"],b1["settings_after"]):
                            require(data.keys()==b0["settings_before"].keys(),"incomplete setting sample")
                            for item in data.values():
                                require(type(item) is dict and type(item.get("count")) is int and item["count"]>0,
                                        "invalid setting sample")
                                _digest(item.get("sha256"))
                    except ValueError:
                        pass  # Unknown is distinct from a verified match or a definite change.
                    else:
                        failure["selected_settings_unchanged"]=b0["settings_before"]==b1["settings_after"]
        return _result("mate-audit","ERROR",job_sha256=digest,action="edit_copy" if edit else op,provenance_verified=False,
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
    _check_mobility(spec,dof)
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
    warning_set=filenames | ({"edit:"+entry} if edit else set())
    require(type(warnings) is dict and set(warnings)==warning_set and
            all(type(code) is int and code in (0,2,32,34) for code in warnings.values()), "missing or unexpected open warning")
    if edit:
        for part in spec["parts"]:
            key=part["file"]
            require(result["files"][key]==edit["files"][key], "edited job altered a part")
        require(result["files"][entry]!=edit["files"][entry],"no assembly change")
    for part in spec["parts"]:
        if "sha256" in part:
            require(result["files"][part["file"]]==part["sha256"], "source part changed")
    for sub in (("package","relocated") if assembling else ("model",)):
        directory = local(folder/sub)
        _inventory(directory,filenames)
        for file in filenames:
            require(_stream(_file(directory/file),1<<32)[0]==result["files"][file],"saved file changed: "+file)
    phases = ["original","catalog","changes"] if edit else ["inserted","catalog"]
    if assembling:
        phases += ["assembled","saved","reopened","rebuilt","interference"]
    require(result["records"]==[k+".json" for k in phases], "unexpected record sequence")
    records = {k:_read_doc(folder/(k+".json")) for k in phases}
    for doc in records.values():
        _expect(doc, job_sha256=digest)
    catalog = records["catalog"]
    if edit:
        baseline = _states(records["original"],original)
        require({k:v[0] for k,v in baseline.items()}==edit["names"],"baseline occurrence mismatch")
        refs={v["id"]:v for v in mate_resolve(original,catalog)["bindings"]}
        _mates(records["original"],original,refs)
        old={m["id"]:m for m in original["mates"]}
        new={m["id"]:m for m in spec["mates"]}
        _expect(records["changes"],removed=[k for k,m in reversed(list(old.items())) if new.get(k)!=m],
                created=[k for k,m in new.items() if old.get(k)!=m],source_files=edit["files"])
    else:
        baseline = _states(records["inserted"], spec)
        _expect(records["inserted"],mates=[])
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
    return _result("mate-audit",status,job_sha256=digest,action="edit_copy" if edit else op,instances=len(baseline),mates=len(spec["mates"]),
                   instantaneous_dof=dof if assembling else None,initial_interferences=hits,
                   package=str(folder/"package"/entry) if assembling else None, catalog=str(folder/"catalog.json"),
                   reopened_file=str(folder/"relocated"/entry) if assembling else None,
                   relocated_reopen=assembling,full_travel_checked=False,scope="offline_receipt_consistency",
                   shutdown_code=0,event_hits=0,selected_settings_unchanged=True,open_warnings=warnings,
                   evidence_consistent=True,provenance_verified=False)
