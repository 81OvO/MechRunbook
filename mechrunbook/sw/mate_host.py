"""Explicit process boundary for native assembly jobs. The validator has no CAD entry point."""

from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
import runpy
import time

from ..artifacts import _read, decode
from .environment import APP_HELP
from .files import _stream
from .mates import mate_list, _result
from .native import _expect, _file, _invoke, _inventory, _schema
from .validation import local, new_output, require

COMMANDS = {
    "mate-validate": "sw mate-validate JOB --validator MateCheck.exe [--expect-dof N] [--simulate] : offline only",
    "mate-execute": "sw mate-execute JOB --help : separate authorization, monitored exclusive CAD session only",
    "mate-audit": "sw mate-audit JOB --results SESSION : review native receipts and relocated references offline",
}


def register(sub):
    for name, help_text in COMMANDS.items():
        p = sub.add_parser(name, allow_abbrev=False, help=help_text)
        p.add_argument("job", help="prepared job.json")
        if name == "mate-audit":
            p.add_argument("--results", required=True, help="session directory above lab/")
            continue
        p.add_argument("--validator", required=True, help="trusted offline MateCheck.exe")
        p.add_argument("--expect-dof", type=int, required=name == "mate-execute",
                       help="design mobility at a regular pose, 0 for discovery")
        if name == "mate-validate":
            p.add_argument("--simulate", action="store_true", help="test plate jobs with an in-memory substitute")
            continue
        mode = p.add_mutually_exclusive_group(required=True)
        mode.add_argument("--approved-local", action="store_true", help="explicitly authorized one-time local run")
        mode.add_argument("--isolated-vm", action="store_true", help="explicitly authorized disposable VM")
        for item in ("app", "lab", "assembly-template", "part-template", "sha256", "out"):
            p.add_argument("--"+item, required=item != "part-template", help=APP_HELP if item=="app" else None)


def _job(job):
    path = _file(job, "job.json")
    raw = _read(path, 1 << 20)
    request = decode(raw)
    require(type(request) is dict and "source_dir" not in request, "expected staged data")
    if "edit" in request:
        from .mate_edit import validate_edit
        validate_edit(request)
        files=request["edit"]["files"]
        folder=path.parent/"model"
        _inventory(folder,list(files))
        remaining=1 << 30
        for name,expected in files.items():
            actual,size=_stream(_file(folder/name),remaining)
            require(actual==expected,"edit input changed: "+name)
            remaining-=size
        return path,request,sha256(raw).hexdigest()
    mate_list(request)
    imports = [p for p in request["parts"] if "sha256" in p]
    if imports:
        folder = path.parent/"model"
        _inventory(folder, [item["file"] for item in imports])
        budget = 1 << 30
        for item in imports:
            digest, size = _stream(_file(folder/item["file"]), budget)
            require(digest == item["sha256"], "staged part digest mismatch")
            budget -= size
    return path, request, sha256(raw).hexdigest()


def _check_mobility(spec, observed):
    # Independent of validator and receipt assertions, including the extra
    # spin constraint of a deliberately locked concentric mate.
    from .mate_diagnose import _transmission_check
    instances = {item["id"]:item for item in spec["instances"]}
    problems, planned = _transmission_check(spec, instances)
    require(not problems and (planned is None or planned==observed), "transmission mobility mismatch")


def mate_validate(job, validator, *, expect_dof=None, simulate=False):
    path, spec, digest = _job(job)
    cmd = "--simulate" if simulate else "--validate"
    extra = [] if expect_dof is None else ["--expect-dof", str(expect_dof)]
    code, doc = _invoke(validator, "MateCheck.exe", cmd, path, *extra, timeout=60)
    require(code == 0, "unexpected validator exit")
    _expect(doc, status="VALIDATED", tool="sw.mate-check", operation=spec["operation"], job_sha256=digest,
            instances=len(spec["instances"]), mates=len(spec["mates"]), cad_started=False,
            cad_verified=False, client_drag_verified=False, engineering_release=False,
            generated=0 if "edit" in spec else sum("plate" in p for p in spec["parts"]),
            imports=len(spec["parts"]) if "edit" in spec else sum("sha256" in p for p in spec["parts"]))
    dof = doc["instantaneous_dof"]
    require(dof is None if spec["operation"]=="discover" else type(dof) is int and dof>0, "invalid mobility")
    _check_mobility(spec,dof)
    if expect_dof is not None:
        require(type(expect_dof) is int and expect_dof == (dof or 0),
                f"design mobility mismatch, expected {expect_dof}, computed {dof}")
    checks = doc["offline_checks"]
    require(type(checks) is list and "baseline" in checks if simulate else checks is None,
            "missing or unexpected simulation checks")
    return _result("mate-validate", "VALIDATED", job_sha256=digest, action="edit_copy" if "edit" in spec else spec["operation"],
                   instantaneous_dof=dof, generated=doc["generated"], imports=doc["imports"],
                   instances=doc["instances"], mates=doc["mates"], offline_checks=checks,
                   scope="offline contract, geometry and local instantaneous mobility", cad_started=False)


def _read_doc(path):
    data = decode(_read(_file(path), 32 << 20))
    _schema(data)
    return data


def _store(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=True, allow_nan=False, indent=2)


def mate_execute(job, validator, *, lab, app, assembly_template, sha256, out, expect_dof,
                 part_template=None, approved_local=False, isolated_vm=False):
    """Single authorized run. Never attach to an existing session or retry a failed attempt."""
    require(type(approved_local) is bool and type(isolated_vm) is bool and approved_local != isolated_vm,
            "separate explicit authorization required")
    path, spec, digest = _job(job)
    require(digest == sha256, "reviewed job SHA-256 mismatch")
    require(type(expect_dof) is int, "explicit design mobility required")
    pre = mate_validate(path, validator, expect_dof=expect_dof)
    require(pre["job_sha256"] == digest and bool(pre["generated"]) == (part_template is not None),
            "job changed or incorrect part template usage")
    files = dict(lab=_file(lab,"MateLab.exe"), app=_file(app,"SLDWORKS.exe"), validator=_file(validator,"MateCheck.exe"),
                 assembly_template=_file(assembly_template))
    require(files["assembly_template"].suffix.lower()==".asmdot", "blank .asmdot required")
    if part_template is not None:
        files["part_template"] = _file(part_template)
        require(files["part_template"].suffix.lower()==".prtdot", "blank .prtdot required")
    dest = new_output(out)
    require(dest.parent.is_dir() and not dest.is_relative_to(path.parent) and len(str(dest/"lab/results"))<=144,
            "short fresh directory with existing parent outside job required")
    for part in spec["parts"]:
        if "plate" in part:
            directory = dest/"lab/results"/("part-"+Path(part["file"]).stem)
            require(len(str(directory).encode("utf-16-le"))//2<=144, "shorter directory needed for generated part")
    environment = "controlled-local" if approved_local else "isolated-vm"
    opts = ["--"+environment, "--job", path, "--sha256", digest, "--app", files["app"], "--out", dest/"lab",
            "--assembly-template", files["assembly_template"], "--expect-dof", str(expect_dof), "--approved-mates"]
    if part_template is not None:
        opts += ["--part-template",files["part_template"]]
    hashes = {name:_stream(file,1<<32)[0] for name,file in files.items()}
    monitor = runpy.run_path(str(Path(__file__).resolve().parents[2]/"examples/sw/controlled.py"))
    app_info = monitor["application"](files["app"])
    year = app_info["year"]
    baseline = monitor["snapshot"](year)
    start = monitor["now"]()-timedelta(seconds=2)
    first = monitor["query"](start, year=year)
    require(not first["hits"] and not first["cad_pids"], "existing session or recent incident")
    dest.mkdir()
    _store(dest/"before.json", dict(schema=1, job_sha256=digest, preflight=first, settings_before=baseline,
                                   hashes=hashes, application=app_info, environment=environment, expect_dof=expect_dof))
    code, pid = 2, 0
    try:
        code, receipt = _invoke(files["lab"], "MateLab.exe", *opts, timeout=360)
        _store(dest/"execute.json",receipt)
    except ValueError:
        if not any((dest/"lab"/name).is_file() for name in ("worker-error.json","lab-error.json")):
            raise
    finally:
        finish = monitor["now"]()
        time.sleep(17)
        for name in ("worker.json","worker-error.json"):
            if (dest/"lab"/name).is_file():
                pid = _read_doc(dest/"lab"/name).get("sw_pid") or 0
                break
        logs = monitor["query"](start, pid, year=year)
        after = monitor["snapshot"](year)
        try:
            observed_app = monitor["application"](files["app"])
        except (OSError, ValueError):
            observed_app = None  # Preserve logs, then reject the incomplete version check.
        _store(dest/"after.json", dict(schema=1, host_exit=code, sw_pid=pid, logs=logs,
                                       host_returned=finish.isoformat(), settings_after=after, application=observed_app))
        require(app_info==observed_app, "selected SLDWORKS.exe version changed during monitoring")
    result = mate_audit(path, dest)
    require(result["job_sha256"]==digest and (code,result["status"]) in
            ((1,"INTERFERENCE"),(3,"UNVERIFIED"),(2,"ERROR")), "job or session result changed")
    result.update(operation="mate-execute",tool="sw mate-execute",mode="lab",native_status=result["status"])
    _store(dest/"audit.json",result)
    return result


def mate_audit(job, results):
    from .mate_evidence import review
    return review(*_job(job), local(results))


def dispatch(args):
    if args.operation=="mate-audit":
        return mate_audit(args.job,args.results)
    if args.operation=="mate-validate":
        return mate_validate(args.job,args.validator,expect_dof=args.expect_dof,simulate=args.simulate)
    options=vars(args).copy()
    for field in ("tool","operation"):
        options.pop(field)
    return mate_execute(**options)
