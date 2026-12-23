"""Explicit trusted binaries only. All evidence checks run offline."""

from datetime import datetime
from hashlib import sha256
import json
import os
import subprocess

from .. import __version__
from ..artifacts import _read, decode
from ..units import finite
from .files import _stream, validate_assembly, MAX_BYTES
from .environment import APP_HELP
from .geometry import plate
from .validation import fields, local, new_output, require


def register(sub):
    def command(name, purpose):
        p = sub.add_parser(name, allow_abbrev=False, help=purpose, description=purpose)
        if name != "isolation-test":
            p.add_argument("job", help="prepared job.json")
        if name in ("isolation-test", "execute"):
            p.add_argument("--lab", required=True, help="trusted local build of SwLab.exe")
            p.add_argument("--out", required=True, help="fresh local directory")
        return p

    validate = command("validate", "Check the contract and bytes with an offline C# validator")
    validate.add_argument("--validator", required=True, help="trusted local build of SwJob.exe")
    command("isolation-test", "Exercise a private desktop and Job with helper processes only, no CAD")
    execute = command("execute", "Start CAD only with explicit approval and independent monitoring")
    mode = execute.add_mutually_exclusive_group(required=True)
    mode.add_argument("--isolated-vm", action="store_true",
                      help="attest to a dedicated disposable VM and explicit approval")
    mode.add_argument("--controlled-local", action="store_true",
                      help="requires explicit local risk approval, exclusive use and independent monitoring")
    execute.add_argument("--sha256", required=True, help="previously reviewed lowercase job SHA-256")
    execute.add_argument("--app", required=True, help=APP_HELP)
    execute.add_argument("--template", help="trusted blank .prtdot for part only")
    audit_cmd = command("audit", "Recheck one native evidence bundle offline. Never releases engineering")
    audit_cmd.add_argument("--results", required=True, help="lab directory with success or failure receipts")
    audit_cmd.add_argument("--review", help="independent review JSON, see native/README.md")


def _result(op, status, **kw):
    return dict(schema=1, version=__version__, tool="sw "+op, operation=op, status=status,
                native_status=status if op == "execute" else "NOT_RUN",
                mode="lab" if op == "execute" else "offline",
                cad_verified=False, motion_verified=False, engineering_release=False, **kw)


def _file(path, name=None):
    f = local(path)
    require(f.is_file() and (name is None or f.name.lower() == name.lower()),
            "expected local file " + (name or str(f)))
    return f


def _bytes(path):
    return _read(_file(path), 16777216)


def _schema(doc):
    require(type(doc) is dict and type(doc.get("schema")) is int and doc["schema"] == 1,
            "expected object with schema 1")


def _expect(doc, **expected):
    for key, value in expected.items():
        require(type(doc.get(key)) is type(value) and doc[key] == value, "unexpected " + key)


def _inventory(directory, names):
    folder = local(directory)
    require(folder.is_dir() and {item.name for item in folder.iterdir()} == set(names),
            "incomplete or unexpected evidence in " + folder.name)


def _job(path):
    source = _file(path, "job.json")
    raw = _read(source, 1048576)
    job = decode(raw)
    _schema(job)
    op = job.get("operation")
    if op == "part":
        fields(job, "schema", "operation", "part")
        plate(job["part"])
    else:
        require(op in ("inspect", "drive", "rebuild", "interference"), "unknown native operation")
        fields(job, "schema", "operation", "assembly", "driver")
        request = dict(schema=1, source_dir="model", assembly=job["assembly"], driver=job["driver"])
        folder, normalized, _ = validate_assembly(op, request, source.parent, source)
        require(job == normalized, "expected canonical assembly manifest")
        _inventory(folder, [f["name"] for f in job["assembly"]["files"]])
    return source, job, sha256(raw).hexdigest()


def _invoke(binary, name, *args, timeout):
    require(os.name == "nt", "Windows required for native executables")
    exe = _file(binary, name)
    run = subprocess.run([str(exe), *map(str, args)], shell=False, cwd=exe.parent,
                         stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    require(not run.stderr and len(run.stdout) <= 1048576, "unexpected native output")
    doc = decode(run.stdout)
    _schema(doc)
    if run.returncode == 2 and doc.get("status") == "ERROR":
        raise ValueError("native error: " + str(doc.get("error", "")))
    return run.returncode, doc


def _vector(value, size=3):
    require(type(value) is list and len(value) == size, "unexpected vector size")
    return [finite(x, "vector component") for x in value]


def _close(actual, expected, tolerance):
    require(all(abs(x-y) <= tolerance for x, y in zip(actual, expected, strict=True)),
            "vector mismatch")


def _geometry(record, stats, validator=False):
    fields(record, "area_mm2" if validator else "expected_mm3", "volume_mm3", "centroid_mm", "holes")
    _expect(record, holes=stats["hole_count"])
    key = "area_mm2" if validator else "expected_mm3"
    expected = stats["area_mm2"] if validator else stats["volume_mm3"]
    require(abs(finite(record[key], key)/expected - 1) <= 1e-10, "reference mismatch")
    require(abs(finite(record["volume_mm3"], "volume")/stats["volume_mm3"] - 1) <= 1e-6,
            "part volume mismatch")
    _close(_vector(record["centroid_mm"]), stats["centroid_mm"], 1e-4)


def _validate(args, path, job, digest):
    code, doc = _invoke(args.validator, "SwJob.exe", "--validate", path, timeout=120)
    require(code == 0, "native validation failed")
    _expect(doc, tool="sw.validate", status="VALIDATED", operation=job["operation"],
            job_sha256=digest, scope="contract_and_bytes", cad_verified=False,
            cad_started=False, engineering_release=False)
    if job["operation"] == "part":
        _expect(doc, name=job["part"]["name"], positions=0, model_files=0)
        _geometry(doc["part"], plate(job["part"])[1], validator=True)
    else:
        _expect(doc, name=job["assembly"]["entry"], model_files=len(job["assembly"]["files"]),
                positions=len(job["driver"]["values"]) if job["driver"] else 1, part=None)
    return _result("validate", "VALIDATED", job_sha256=digest, job_operation=job["operation"],
                   cad_started=False, receipt=doc)


def _isolation(args):
    target = new_output(args.out)
    code, doc = _invoke(args.lab, "SwLab.exe", "--isolation-test", "--out", target, timeout=60)
    require(code == 0, "isolation test failed")
    _expect(doc, tool="sw.isolation-test", status="PASS", private_desktop=True,
            assigned_job=True, inherited_job=True, normal_drain=True, forced_cleanup=True,
            supervisor_outside=True, cad_started=False, cad_verified=False, engineering_release=False)
    require(decode(_bytes(target/"isolation.json")) == doc, "missing or inconsistent test report")
    return _result("isolation-test", "PASS", cad_started=False, artifact=str(target/"isolation.json"),
                   receipt=doc)


def _execute(args, path, job, digest):
    require((args.isolated_vm, args.controlled_local) in ((True, False), (False, True))
            and args.sha256 == digest, "explicit environment and reviewed digest required")
    environment = "isolated-vm" if args.isolated_vm else "controlled-local"
    app = _file(args.app, "SLDWORKS.exe")
    dest = new_output(args.out)
    require(not dest.is_relative_to(path.parent), "choose output outside job directory")
    options = ["--"+environment, "--job", path, "--sha256", digest, "--app", app, "--out", dest]
    if job["operation"] == "part":
        require(args.template is not None, "part requires an approved template")
        template = _file(args.template)
        require(template.suffix.lower() == ".prtdot", "expected .prtdot")
        options.extend(("--template", template))
    else:
        require(args.template is None, "assembly does not accept a template")
    code, doc = _invoke(args.lab, "SwLab.exe", *options, timeout=390)
    require(code in (1, 3), "unexpected laboratory status")
    status = "INTERFERENCE" if code == 1 else "UNVERIFIED"
    _expect(doc, status=status, tool="sw.lab", environment=environment, job_sha256=digest, operation=job["operation"],
            worker_exit_code=code, sw_exit_code=0, active_job_processes=0,
            events="UNVERIFIED", settings="UNVERIFIED", engineering_release=False)
    require(decode(_bytes(dest/"lab.json")) == doc, "missing or inconsistent lab receipt")
    return _result("execute", status, environment=environment, job_sha256=digest, job_operation=job["operation"],
                   artifact=str(dest/"lab.json"), receipt=doc)


def dispatch(args):
    if args.operation == "isolation-test":
        return _isolation(args)
    if args.operation == "audit":
        return audit(args.job, args.results, args.review)
    require(args.operation in ("validate", "execute"), "unknown native operation")
    return (_validate if args.operation == "validate" else _execute)(args, *_job(args.job))


def _components(rows, part_names):
    require(type(rows) is list and rows, "missing components")
    poses, identities, ids = {}, {}, set()
    for row in rows:
        fields(row, "id", "file", "configuration", "translation_mm", "rotation", "constraint_code")
        name, conf, filename = row["id"], row["configuration"], row["file"]
        require(all(type(s) is str and s.strip() for s in (name, conf, filename))
                and name.casefold() not in ids and filename.lower() in part_names,
                "bad component identity or file")
        ids.add(name.casefold())
        require(type(row["constraint_code"]) is int and row["constraint_code"] in (2, 3),
                "invalid constraint status")
        r = _vector(row["rotation"], 9)
        for i in range(3):
            for j in range(i, 3):
                dot = sum(r[3*i+k] * r[3*j+k] for k in range(3))
                require(abs(dot - (i == j)) <= 1e-6, "non-orthogonal rotation")
        det = (r[0]*(r[4]*r[8]-r[5]*r[7]) - r[1]*(r[3]*r[8]-r[5]*r[6])
               + r[2]*(r[3]*r[7]-r[4]*r[6]))
        require(abs(det-1) <= 1e-6, "improper rotation")
        poses[name] = (_vector(row["translation_mm"]), r)
        identities[name] = (filename.lower(), conf)
    require({v[0] for v in identities.values()} == part_names, "incomplete component inventory")
    return poses, identities


def _assembly(job, read):
    parts = {f["name"].lower() for f in job["assembly"]["files"][1:]}
    driven = job["driver"]
    if driven:
        initial = read("initial.json")
        fields(initial, "components")
        original, ids = _components(initial["components"], parts)
    driver = driven or dict(name=None, unit=None, values=[None])
    hits = 0
    for index, value in enumerate(driver["values"]):
        sample = read(f"sample-{index:04d}.json")
        fields(sample, "index", "value", "driver", "unit", "components", "hits")
        _expect(sample, index=index, driver=driver["name"], unit=driver["unit"])
        _, identities = _components(sample["components"], parts)
        if driven:
            require(ids == identities, "component set changed")
            require(abs(finite(sample["value"], "readback")-value) <= 1e-8, "driver readback mismatch")
        else:
            _expect(sample, value=None)
        if job["operation"] == "interference":
            require(type(sample["hits"]) is list, "missing interference results")
            for hit in sample["hits"]:
                fields(hit, "members", "possible", "ignored", "volume_mm3")
                members = hit["members"]
                require(type(members) is list and members and all(type(v) is str and v in identities
                        for v in members) and len(set(members)) == len(members),
                        "invalid interference members")
                require(type(hit["possible"]) is bool and type(hit["ignored"]) is bool
                        and finite(hit["volume_mm3"], "overlap volume") >= 0, "invalid interference")
                hits += 1
        else:
            _expect(sample, hits=None)
    if driven:
        restore = read("restored.json")
        fields(restore, "driver", "initial", "components")
        _expect(restore, driver=driven["name"])
        finite(restore["initial"], "initial driver")
        returned, identities = _components(restore["components"], parts)
        require(identities == ids, "restored component set changed")
        for key, (translation, rotation) in original.items():
            _close(returned[key][0], translation, 1e-5)
            _close(returned[key][1], rotation, 1e-6)
    return hits, len(driver["values"])


def _problem(receipt, op, digest, *, supervisor):
    """Check a failure snapshot. Never reinterpret a host status as the CAD exit code."""
    _schema(receipt)
    _expect(receipt, status="ERROR", tool="sw.lab", engineering_release=False)
    require(receipt["environment"] in ("isolated-vm", "controlled-local"), "bad environment")
    names = ("schema", "tool", "status", "environment", "error", "engineering_release")
    exc = receipt["error"]
    if not supervisor and "job_sha256" not in receipt:
        # The original combined test used WaitForExit(30000) && ExitCode == 0.
        fields(receipt, *names)
        fields(exc, "type", "message")
        _expect(exc, type="InvalidDataException", message="abnormal SW shutdown")
        return "shutdown"
    _expect(receipt, job_sha256=digest, operation=op)
    fields(exc, "type", "message", "hresult")
    require(type(exc["type"]) is str and exc["type"] and type(exc["message"]) is str
            and type(exc["hresult"]) is int, "invalid exception")
    prefix = "worker" if supervisor else "sw"
    extra = () if supervisor else ("sw_exit_hex", "close_posted", "component_complete", "recorded_component")
    fields(receipt, *names, "job_sha256", "operation", "stage", "observed", "timed_out", *extra,
           *(prefix+"_"+k for k in ("pid", "start", "exit", "exit_code")))
    stage = receipt["stage"]
    timeout = receipt["timed_out"]
    require(type(timeout) is bool and type(stage) is str and stage, "invalid failure stage")
    pid, code = receipt[prefix+"_pid"], receipt[prefix+"_exit_code"]
    require(pid is None or type(pid) is int and pid > 0, "invalid process identity")
    require(code is None or type(code) is int and -(2**31) <= code < 2**31 and pid is not None,
            "invalid native exit code")
    observed = datetime.fromisoformat(receipt["observed"])
    require(observed.tzinfo, "missing observation time zone")
    start = receipt[prefix+"_start"]
    end = receipt[prefix+"_exit"]
    if start is not None:
        start = datetime.fromisoformat(start)
        require(pid is not None and start.tzinfo and start <= observed, "invalid process start")
    if end is not None:
        end = datetime.fromisoformat(end)
        require(code is not None and start and end.tzinfo and start <= end <= observed,
                "invalid process exit")
    if not supervisor:
        _expect(receipt, sw_exit_hex=None if code is None else f"0x{code & 0xffffffff:08X}")
        require(type(receipt["component_complete"]) is bool and type(receipt["close_posted"]) is bool,
                "bad worker state")
        if stage == "shutdown":
            _expect(receipt, close_posted=True)
            if op not in ("assemble","discover"):
                _expect(receipt, component_complete=True)
            require(pid is not None and start, "missing shutdown identity")
            if timeout:
                _expect(exc, type="TimeoutException")
            elif exc["message"] == "nonzero SW exit code":
                require(code not in (None, 0) and end is not None, "missing nonzero process exit")
            else:
                require(code != 0, "contradictory shutdown failure")
    return stage


def _process_error(worker, supervisor, op, digest):
    if supervisor:
        _problem(supervisor, op, digest, supervisor=True)
    if worker and worker.get("status") == "ERROR":
        stage = _problem(worker, op, digest, supervisor=False)
        if supervisor:
            _expect(supervisor, environment=worker["environment"])
        shutdown = "FAILED" if stage in ("shutdown", "shutdown_guard", "close_request") else "UNVERIFIED"
        failure = worker
    else:
        require(supervisor, "missing failure receipt")
        stage, failure, shutdown = supervisor["stage"], supervisor, "UNVERIFIED"
    info = {key: worker.get(key) for key in ("sw_pid", "sw_exit_code", "sw_start", "sw_exit",
                                             "sw_exit_hex", "close_posted")}
    return dict(**info, error=failure["error"], stage=stage, shutdown=shutdown,
                environment=failure["environment"], timed_out=failure.get("timed_out"),
                supervisor_error=supervisor or None)


def audit(job_path, results, review=None):
    """Recompute expected records from a trusted job, never from listed paths."""
    source, job, digest = _job(job_path)
    root = local(results)
    require(not root.is_relative_to(source.parent), "evidence must be outside the job")
    names = {f.name for f in root.iterdir()}
    failed_run = bool({"worker-error.json", "lab-error.json"} & names)
    if failed_run:
        require(names <= {"lab-error.json", "worker-error.json", "worker.json", "results"}
                and not {"worker.json", "worker-error.json"} <= names, "conflicting failure receipts")
    else:
        _inventory(root, ["lab.json", "worker.json", "results"])
    folder = local(root/"results")
    hashes, records = {}, []

    def data(file):
        raw = _bytes(file)
        hashes[file.relative_to(root).as_posix()] = sha256(raw).hexdigest()
        return raw

    def record(name):
        records.append(name)
        return decode(data(folder/name))

    op = job["operation"]
    common = ("schema", "job_sha256", "events", "settings", "engineering_release")
    receipts = []
    failure = {}
    worker = {}
    if "worker.json" in names:
        worker = decode(data(root/"worker.json"))
        fields(worker, *common, "component", "environment", "sw_pid", "sw_start", "sw_exit", "sw_exit_code")
        receipts.append(worker)
    if failed_run:
        if "worker-error.json" in names:
            worker = decode(data(root/"worker-error.json"))
            require(type(worker) is dict and worker.get("status") == "ERROR", "invalid worker error")
        supervisor = decode(data(root/"lab-error.json")) if "lab-error.json" in names else {}
        require("lab-error.json" not in names or type(supervisor) is dict and supervisor, "invalid supervisor")
        failure = _process_error(worker, supervisor, op, digest)
        if not local(folder/"result.json").is_file():
            require(not worker.get("component_complete") and "worker.json" not in names,
                    "missing completed component evidence")
            require(review is None, "cannot review an incomplete component")
            return _result("audit", "ERROR", scope="incomplete_native_evidence", cad_started=False,
                           job_sha256=digest, job_operation=op, component_complete=False,
                           recorded_component=None, evidence_consistent=False, provenance_verified=False,
                           **failure)
    else:
        lab = decode(data(root/"lab.json"))
        fields(lab, *common, "status", "tool", "environment", "operation", "worker_exit_code",
               "sw_exit_code", "active_job_processes")
        receipts.append(lab)
    result = decode(data(folder/"result.json"))
    fields(result, *common, "operation", "status", "records", "documents_remaining", "exit")
    for receipt in (*receipts, result):
        _schema(receipt)
        _expect(receipt, job_sha256=digest, engineering_release=False,
                settings="UNVERIFIED", events="UNVERIFIED")
    require(data(folder/"input.sha256") in ((digest+"\n").encode(), (digest+"\r\n").encode()),
            "worker input digest mismatch")
    extra = []
    part_evidence = None
    if op == "part":
        stats = plate(job["part"])[1]
        created = record("geometry-created.json")
        _geometry(created, stats)
    opened = record("open.json")
    fields(opened, "read_only", "error", "warning")
    _expect(opened, read_only=True, error=0)
    require(type(opened["warning"]) is int and opened["warning"] in (0, 2, 32, 34), "unexpected warning")
    if op == "part":
        reopened = record("geometry-reopened.json")
        _geometry(reopened, stats)
        filename = job["part"]["name"]+".SLDPRT"
        extra.append(filename)
        saved = record("saved.json")
        fields(saved, "file", "sha256", "reopened")
        actual, _ = _stream(_file(folder/filename), MAX_BYTES)
        _expect(saved, file=filename, sha256=actual, reopened=True)
        hashes["results/"+filename] = actual
        part_evidence = dict(saved=saved, opened=opened, created=created, reopened=reopened)
        hits, positions = 0, 0
    else:
        extra.append("model")
        files = job["assembly"]["files"]
        _inventory(folder/"model", [f["name"] for f in files])
        for file in files:
            item = _file(folder/"model"/file["name"])
            src = source.parent/"model"/file["name"]
            require(not item.samefile(src), "expected separate model copy")
            actual, _ = _stream(item, src.stat().st_size)
            require(actual == file["sha256"], "working copy changed")
            hashes[item.relative_to(root).as_posix()] = actual
        hits, positions = _assembly(job, record)
    _inventory(folder, ["result.json", "input.sha256", *records, *extra])
    component = "INTERFERENCE" if hits else "COMPONENT_FINISHED"
    _expect(result, status=component, operation=op, records=records, documents_remaining=0, exit="UNVERIFIED")
    environment = failure["environment"] if failed_run else lab["environment"]
    require(environment in ("isolated-vm", "controlled-local"), "missing execution environment")
    if "worker.json" in names:
        _expect(worker, component=component, sw_exit_code=0, environment=environment)
        require(type(worker["sw_pid"]) is int and worker["sw_pid"] > 0, "invalid CAD PID")
        start, end = (datetime.fromisoformat(worker[k]) for k in ("sw_start", "sw_exit"))
        require(start.tzinfo and end.tzinfo and start < end, "bad CAD timestamps")
    elif "component_complete" in worker:
        _expect(worker, component_complete=True, recorded_component=component)
    if not failed_run:
        _expect(lab, status="INTERFERENCE" if hits else "UNVERIFIED", tool="sw.lab",
                worker_exit_code=1 if hits else 3, sw_exit_code=0, active_job_processes=0, operation=op)
    key = sha256(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    events = settings = "UNVERIFIED"
    reviewer = None
    if review is not None:
        note = decode(_bytes(review))
        fields(note, "schema", "job_sha256", "evidence_sha256", "reviewer", "events", "settings")
        _schema(note)
        _expect(note, job_sha256=digest, evidence_sha256=key)
        reviewer, events, settings = note["reviewer"], note["events"], note["settings"]
        require(type(reviewer) is str and reviewer.strip() and events in ("CLEAN", "ERROR")
                and settings in ("UNCHANGED", "CHANGED"), "invalid independent review")
    failed = events == "ERROR" or settings == "CHANGED"
    status = "INTERFERENCE" if hits else ("FAIL" if failed else "UNVERIFIED")
    if failed_run:
        status = "ERROR"
    else:
        failure = dict(environment=environment, sw_pid=worker["sw_pid"])
    return _result("audit", status, scope="offline_evidence_consistency", cad_started=False,
                   job_sha256=digest, job_operation=op, evidence_sha256=key, evidence_consistent=True,
                   positions=positions, hits=hits if op == "interference" else None,
                   recorded_component=component, component_complete=True, part_evidence=part_evidence, **failure,
                   reviewer=reviewer, events=events, settings=settings,
                   provenance_verified=False)
