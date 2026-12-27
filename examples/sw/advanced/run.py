"""One controlled run of the synthetic SOLIDWORKS example. Never retries."""
import argparse
import ctypes
from datetime import timedelta
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import time

HERE = Path(__file__).resolve().parent
monitor = runpy.run_path(str(HERE.parent / "controlled.py"))
save, need = monitor["save"], monitor["need"]


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def digest(p):
    with p.open("rb") as f:
        sha = hashlib.sha256()
        for block in iter(lambda: f.read(1 << 20), b""):
            sha.update(block)
        return sha.hexdigest()


def registered(year):
    import winreg as w
    guid = "{0C9E68E3-D45F-43F3-881E-17B2273D87B7}"
    paths = [r"Classes\MechRunbook.Live", "Classes\\CLSID\\" + guid,
             "SolidWorks\\Addins\\" + guid, "SolidWorks\\AddInsStartup\\" + guid,
             f"SolidWorks\\SOLIDWORKS {year}\\Addins\\" + guid]
    for key in paths:
        for hive in (w.HKEY_CURRENT_USER, w.HKEY_LOCAL_MACHINE):
            for view in (w.KEY_WOW64_32KEY, w.KEY_WOW64_64KEY):
                try:
                    with w.OpenKey(hive, "Software\\" + key, 0, w.KEY_READ | view):
                        return True
                except FileNotFoundError:
                    pass
    return False


change = runpy.run_path(str(HERE.parent / "retrofit/change_set.py"))
five = runpy.run_path(str(HERE.parent / "fivebar/package.py"))
forms = runpy.run_path(str(HERE.parent / "forms/package.py"))
rotary = runpy.run_path(str(HERE.parent / "rotary/package.py"))
bridge = runpy.run_path(str(HERE.parent / "bridge/package.py"))
SIMULATION = ("simulation-probe", "simulation-solve")
FIXTURES = ("manufacture",) + SIMULATION
AXIS_MODES = FIXTURES + bridge["MODES"] + rotary["MODES"] + forms["MODES"] + five["OPERATIONS"] + change["MODES"] + ("position", "position-check", "probe", "build", "variant", "verify", "draw", "update", "inspect-drawings")


def sealed_package(a, args):
    """Read-only acceptance for a separately reviewed and pinned synthetic folder."""
    need(a.axis in ("verify", "inspect-drawings") and a.source is None and not getattr(a, "drawings_from", None)
         and a.intake and a.manifest and a.expect_sha256,
         "intake requires read-only inspection, folder, manifest and trusted manifest SHA-256")
    folder = a.intake.absolute()
    manifest = a.manifest.absolute()
    need(manifest.resolve(strict=True) == manifest and manifest.is_file() and not manifest.is_symlink()
         and manifest.stat().st_size < 8192, "invalid index")
    raw = manifest.read_bytes()
    need(hashlib.sha256(raw).hexdigest() == a.expect_sha256, "index mismatch")
    need(folder.is_dir() and folder.resolve(strict=True) == folder and not folder.is_symlink()
         and not a.out.resolve().is_relative_to(folder), "separate local reviewed folder required")
    audit = axis_audit()
    files = audit["decode"](raw)
    need(isinstance(files, dict) and set(files) == {"schema", "files"} and type(files["schema"]) is int
         and files["schema"] == 1 and isinstance(files["files"], dict) and files["files"].keys() == audit["COMPLETE"],
         "expected the complete synthetic drawing set")
    need(audit["inventory"](folder) == files["files"], "input content mismatch")
    return args + ["--source", str(folder)], files["files"]


def axis_audit():
    return runpy.run_path(str(HERE.parent / "axis/audit.py"))


def parent_snapshot(parent, audit):
    records = ("before.json", "after.json", "checked.json", "lab/supervisor.json", "lab/worker.json",
               "lab/events.jsonl", "lab/results.json")
    need(parent.is_dir() and parent.resolve() == parent and not parent.is_symlink(), "invalid upstream directory")
    hashes = {}
    for name in records:
        p = parent/name
        need(p.is_file() and p.resolve() == p and not p.is_symlink(), "invalid upstream evidence path")
        hashes[name] = digest(p)
    return dict(run=str(parent), evidence_sha256=hashes, files=audit["inventory"](parent/"lab/models"))


def checked_parent(parent, audit):
    receipt = parent_snapshot(parent, audit)
    summary = audit["audit"](parent)
    data = audit["decode"]((parent/"lab/results.json").read_bytes())
    need(data["sha256"] == receipt["files"] and summary["operation"] == data["operation"] and
         summary["requested_mm_rev"] == data["requested_lead_mm_rev"] and
         receipt == parent_snapshot(parent, audit), "upstream changed during audit")
    receipt.update(operation=summary["operation"], lead_mm=summary["requested_mm_rev"])
    return receipt, data


def paired_source(a, parents):
    """Validate both parents before creating any directory or starting a host."""
    audit = axis_audit()
    roots = [p.absolute() for p in (a.source, a.drawings_from)]
    out = a.out.absolute()
    need(not out.exists() and out.resolve() == out and all(not out.is_relative_to(p) for p in roots)
         and not roots[0].is_relative_to(roots[1]) and not roots[1].is_relative_to(roots[0]),
         "separate upstream runs and fresh output required")
    variant, current = checked_parent(roots[0], audit)
    drawings, original = checked_parent(roots[1], audit)
    need(variant["operation"] == "variant" and set(variant["files"]) == audit["MODELS"]
         and drawings["operation"] in audit["DRAW_MODES"] and set(drawings["files"]) == audit["COMPLETE"]
         and "axis_drawings_" + audit["DRAW_MODES"][drawings["operation"]] in original,
         "expected a model-only variant and a complete drawing run")
    edit = current["incremental_edit"]
    need(a.lead_mm == variant["lead_mm"] == edit["lead_mm_rev"] and
         drawings["lead_mm"] == edit["previous_lead_mm_rev"] != a.lead_mm and
         edit["before"] == {k: drawings["files"][k] for k in audit["MODELS"]},
         "drawings must refer to the exact models and pitch preceding this variant")
    parents.update(variant=variant, drawings=drawings)
    return {**variant["files"], **{k: drawings["files"][k] for k in audit["DRAWINGS"]}}


def paired_checks(parents, folder, hashes):
    audit = axis_audit()
    checks = {}
    for role, parent in parents.items():
        try:
            now = parent_snapshot(Path(parent["run"]), audit)
            unchanged = all(parent[k] == value for k, value in now.items())
        except (OSError, ValueError, RuntimeError):
            unchanged = False
        checks[role+"_parent_unchanged"] = unchanged
    try:
        checks["source_unchanged"] = audit["inventory"](folder) == hashes
    except (OSError, ValueError, RuntimeError):
        checks["source_unchanged"] = False
    return checks


def stage_pair(parents, folder, hashes):
    folder.mkdir()
    for name in sorted(hashes):
        parent = parents["drawings" if name.endswith(".SLDDRW") else "variant"]
        src = Path(parent["run"])/"lab/models"/name
        need(src.is_file() and src.resolve() == src and not src.is_symlink() and digest(src) == hashes[name],
             "paired source changed before staging")
        with src.open("rb") as inp, (folder/name).open("xb") as dst:
            shutil.copyfileobj(inp, dst)
    need(all(paired_checks(parents, folder, hashes).values()), "paired input or upstream changed")


def axis_args(a, parents=None):
    if a.axis in bridge["MODES"]:
        return bridge["approval"](a)
    if a.axis in rotary["MODES"]:
        return rotary["approval"](a)
    if a.axis in FIXTURES:
        need(a.controlled_local and all(getattr(a, k, None) is None for k in
             ("source", "lead_mm", "intake", "manifest", "change_set", "expect_sha256", "drawings_from")),
             "Fixture requires an isolated, synthetic, controlled run")
        return ["--axis", a.axis], {}
    if a.axis in forms["MODES"]:
        return forms["approval"](a)
    if a.axis in five["OPERATIONS"]:
        return five["approval"](a)
    if a.axis in change["MODES"] or getattr(a, "change_set", None) is not None:
        return change["approval"](a)
    intake = any(getattr(a, key, None) is not None for key in ("intake", "manifest", "expect_sha256"))
    paired = getattr(a, "drawings_from", None) is not None
    need(not paired or (a.axis == "update" and not intake and a.source is not None),
         "--drawings-from requires update and a checked --source variant, without intake options")
    need(not intake or a.axis in ("verify", "inspect-drawings"), "read-only inspection required")
    if not a.axis:
        need(a.lead_mm is None and a.source is None, "choose an axis operation")
        return [], {}
    import math
    need(a.controlled_local and a.lead_mm is not None and math.isfinite(a.lead_mm)
         and 0.5 <= a.lead_mm <= 20, "controlled operation and positive lead (0.5..20 mm/rev) required")
    args = ["--axis", a.axis, "--lead-mm", str(a.lead_mm)]
    if intake:
        return sealed_package(a, args)
    if paired:
        hashes = paired_source(a, {} if parents is None else parents)
        return args + ["--source", str(a.out.absolute()/"paired-input")], hashes
    need((a.source is not None) == (a.axis not in ("probe", "build")), "source run mismatch")
    if a.source is None:
        return args, {}
    parent = a.source.absolute()
    audit = axis_audit()
    if a.axis == "position-check":
        position = runpy.run_path(str(HERE.parent / "axis/position.py"))
        receipt, evidence = checked_parent(parent, {**audit, "audit": position["audit"]})
        need(receipt["operation"] == "position", "expected checked positioned axis")
        args += ["--position-mm", str(evidence["position"]["travel_mm"])]
    else:
        receipt, evidence = checked_parent(parent, audit)
    if a.axis == "position":
        need(receipt["operation"] in ("build", "variant"), "expected centred model-only axis")
    if a.axis in ("position", "position-check"):
        w = read(parent / "lab/worker.json")
        need(digest(parent / "lab/worker.json") == receipt["evidence_sha256"]["lab/worker.json"],
             "upstream identity changed")
        receipt.update(host_pid=w["sw_pid"], job=w["job"])
        if a.axis == "position-check":
            receipt.update(travel_mm=evidence["position"]["travel_mm"])
        if parents is not None:
            parents.update(position=receipt)
    folder = parent / "lab/models"
    hashes = receipt["files"]
    need(not a.out.resolve().is_relative_to(parent), "separate output directory required")
    names = set(hashes)
    models, drawings = audit["MODELS"], audit["DRAWINGS"]
    complete = audit["COMPLETE"]
    allowed = {"position": [models], "position-check": [models], "draw": [models], "update": [models | drawings], "variant": [models, complete],
               "verify": [models, complete], "inspect-drawings": [complete]}
    need(names in allowed[a.axis] and ((a.axis in ("position", "variant")) != (a.lead_mm == receipt["lead_mm"])),
         "source inventory or lead does not match operation")
    return args + ["--source", str(folder)], hashes


def close_audit(out, s, w):
    """Reject process, event and COM lifecycle mismatches before issuing any receipt."""
    audit = axis_audit()
    events = [audit["decode"](line) for line in (out / "lab/events.jsonl").read_bytes().splitlines()]
    before, after = [read(out / (name + ".json")) for name in ("before", "after")]
    audit["functional_exit"](out, s, w, before, after, events, False)
    stages = [e["stage"] for e in events]
    need(stages.count("document_scope_drained") == 1 and
         max(i for i, stage in enumerate(stages) if stage == "close_doc") <
         stages.index("document_scope_drained") < stages.index("modules_pre_shutdown") and
         events[stages.index("document_scope_drained")]["details"] == {"documents": 0},
         "missing document scope cleanup")
    for doc in (s, w):
        need(doc["sw_pid"] == after["pid"] == s["owner"]["pid"] and doc["job"] == s["owner"]["job"]
             and doc["sw_exit_utc"] == w["sw_exit_utc"] and doc["sw_exit_hex"] == "0x00000000"
             and doc["sw_exit_confirmed"] is doc["document_scope_drained"] is doc["release_quiet"] is True
             and doc["application_rcw_remaining"] == 0 and doc["release_idle_ms"] >= 3000
             and doc["release_samples"] >= 4 and doc["bytes_unchanged"] is True
             and doc["load_mode"] == "none" and not doc.get("error"), "incomplete exit measurements")
    need(all(s[k] == w[k] for k in ("release_idle_ms", "release_samples"))
         and before["preferences"] == after["preferences"] and all(after["checks"].values()),
         "inconsistent exit or settings")


def run(a):
    # Only a fresh directory created by this call can receive evidence.
    # Preserve the first error, even if the outer monitor also fails.
    archive = []
    try:
        return _run(a, archive)
    except Exception as error:
        if archive:
            try:
                bridge["capture"](archive[0], error)
            except Exception as failure:
                error.add_note("Bridge evidence capture failed: " + str(failure))
        raise


def _run(a, archive):
    parents = {}
    extra, source_hashes = axis_args(a, parents)
    position_parent = parents.pop("position", None)
    project = forms if a.axis in forms["MODES"] else five if a.axis in five["OPERATIONS"] else change
    if a.axis in rotary["MODES"]:
        project = rotary
    if a.axis in bridge["MODES"]:
        project = bridge
    tool = a.tool.resolve(strict=True)
    out = a.out.absolute()
    need(tool.name.lower() == "examplelab.exe" and not out.exists(), "fresh output and local example build required")
    if not a.controlled_local:
        return subprocess.run([tool, "--dry-run", "--out", out], timeout=75).returncode
    need(os.name == "nt" and not ctypes.windll.shell32.IsUserAnAdmin(), "non-elevated Windows account required")
    need(not any(k.startswith("MECHRUNBOOK_LIVE") for k in os.environ), "unexpected live environment")
    params = ["app", "part", "assembly", "drawing"]
    paths = [getattr(a, key).resolve(strict=True) for key in params]
    meta = monitor["application"](paths[0])
    year = meta["year"]
    start = monitor["now"]() - timedelta(seconds=2)
    pre = monitor["query"](start, year=year)
    need(not pre["cad_pids"] and not pre["hits"] and not registered(year), "existing host, incident or add-in mapping")
    prefs = monitor["snapshot"](year)
    hashes = [digest(p) for p in [tool, *paths]]
    sim_inputs = []
    if a.axis in SIMULATION:
        location = paths[0].parent
        interop = "SolidWorks.Interop.cosworks.dll"
        sim_inputs = [tool.parent / interop, location / "api/redist" / interop,
                      *(location / "Simulation" / n for n in ("cosworks.dll", "star.exe", "cwanalysisproc.exe", "cwmeshproc.exe"))]
        need(all(p.resolve(strict=True) == p and p.is_file() for p in sim_inputs), "missing Simulation installation")
        sim_hashes = {str(p): digest(p) for p in sim_inputs}
        need(sim_hashes[str(sim_inputs[0])] == sim_hashes[str(sim_inputs[1])], "Simulation API mismatch")
    out.mkdir()
    if a.axis in bridge["MODES"]:
        archive.append(out)
    if sim_inputs:
        save(out / "simulation-inputs.json", sim_hashes)
    if a.change_set:
        project["isolate"](a, out, source_hashes)
    if parents:
        stage_pair(parents, out/"paired-input", source_hashes)
    save(out / "before.json", dict(application=meta, preferences=prefs, hashes=hashes, observed=pre, registered=False, axis=a.axis,
                                   lead_mm=a.lead_mm, source_sha256=source_hashes, intake_sha256=a.expect_sha256 if a.intake else None,
                                   change_sha256=a.expect_sha256 if a.change_set else None,
                                   paired_parents=parents, **({"position_parent": position_parent} if position_parent else {})))
    lab = out / "lab"
    args = [tool, "--controlled-local", "--out", lab]
    for key, p in zip(params, paths):
        args.extend(["--" + key, p])
    args.extend(extra)
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=960 if a.axis else 540)
        save(out / "execute.json", dict(code=result.returncode, stdout=result.stdout.decode("utf8", "replace"),
                                       stderr=result.stderr.decode("utf8", "replace")))
    except subprocess.TimeoutExpired as error:
        if archive:
            save(out / "bridge-timeout.json", dict(timeout_s=error.timeout, completed=False,
                 stdout=(error.stdout or b"").decode("utf8", "replace"),
                 stderr=(error.stderr or b"").decode("utf8", "replace")))
        raise
    finally:
        time.sleep(17)
        pid = read(lab / "owner.json")["pid"] if (lab / "owner.json").exists() else 0
        events = monitor["query"](start, pid, year=year)
        after = monitor["snapshot"](year)
        checks = dict(no_incident=not events["hits"], no_cad=not events["cad_pids"],
                      same_settings=prefs == after, unregistered=not registered(year),
                      unchanged=hashes == [digest(p) for p in [tool, *paths]],
                      no_session=not (lab / "session/session.json").exists())
        if sim_inputs:
            checks["simulation_inputs"] = sim_hashes == {str(p): digest(p) for p in sim_inputs}
        if parents:
            checks.update(paired_checks(parents, out/"paired-input", source_hashes))
        elif a.change_set:
            checks.update(project["checks"](a, out, source_hashes))
        elif source_hashes:
            folder = a.intake.absolute() if a.intake else a.source.resolve() / "lab/models"
            if a.intake:
                checks["index_unchanged"] = digest(a.manifest) == a.expect_sha256
            checks["source_unchanged"] = source_hashes == {p.name: digest(p) for p in folder.iterdir()}
        if position_parent:
            try:
                now = parent_snapshot(Path(position_parent["run"]), axis_audit())
                checks["position_parent_unchanged"] = all(position_parent[k] == v for k, v in now.items())
            except (OSError, ValueError, RuntimeError):
                checks["position_parent_unchanged"] = False
        save(out / "after.json", dict(logs=events, checks=checks, preferences=after, pid=pid))
        print(checks)
    s = read(lab / "supervisor.json")
    w = read(lab / "worker.json")
    print("native", result.returncode, s.get("sw_exit_hex"), w.get("failed_stage"), w.get("error"))
    need(all(checks.values()) and result.returncode == 3 and s.get("native_component_passed") and
         s["job_empty"] and s["sw_exit_code"] == w["sw_exit_code"] == 0 and w["documents_closed"]
         and w["save_reopen_verified"] and s["template_sha256"] == w["template_sha256"] == hashes[2:],
         "inspect native, shutdown and incident evidence before any further operation")
    close_audit(out, s, w)
    evidence = read(lab / "results.json")
    need(evidence["sha256"] == {p.name: digest(p) for p in (lab / "models").iterdir()}, "output changed")
    if a.axis:
        need(evidence["operation"] == a.axis and evidence["requested_lead_mm_rev"] == a.lead_mm
             and s["axis_mode"] == w["axis_mode"] == a.axis and s["lead_mm_rev"] == w["lead_mm_rev"] == a.lead_mm,
             "operation mismatch")
        if a.axis in ("verify", "inspect-drawings", "position-check"):
            need(evidence["sha256"] == source_hashes, "read-only relocation changed content")
    if a.axis in ("position", "position-check"):
        need(evidence["sha256"].keys() == axis_audit()["MODELS"] and
             evidence["position"]["edited"] is (a.axis == "position") and
             abs(evidence["position"]["travel_mm"]) > 0.1, "incomplete position check")
        if a.axis == "position":
            changed = {k for k in source_hashes if source_hashes[k] != evidence["sha256"][k]}
            need(changed == {"ServoAxis.SLDASM", "BallScrew.SLDPRT"}, "unexpected edit scope")
    if a.axis == "manufacture":
        required = {"MR-240-01.SLDPRT", "MR-240-02.SLDPRT", "MR-240-00.SLDASM"}
        required.update("MR-240-" + item + ext for item in ("00", "01") for ext in (".SLDDRW", ".pdf"))
        need(evidence["sha256"].keys() == required, "incomplete manufacturing example")
    if a.axis in bridge["MODES"]:
        bridge["check_output"](out, evidence, source_hashes)
    elif a.axis in rotary["MODES"]:
        rotary["check_output"](out, a.axis, evidence, source_hashes)
        rotary["check_function"](out, a.axis, evidence)
    elif a.axis in forms["MODES"]:
        forms["check_output"](a.axis, evidence["sha256"], source_hashes)
    elif a.axis in five["OPERATIONS"]:
        five["check_output"](a.axis, evidence["sha256"], source_hashes)
    elif a.change_set:
        need(set(evidence["sha256"]) == change["OUTPUTS"][a.axis], "incomplete change result")
        if a.axis == "retrofit-verify":
            need(evidence["sha256"] == {k: source_hashes[k] for k in change["FULL"]},
                 "read-only migration changed content")
    if a.axis in SIMULATION:
        sim = evidence["simulation"]
        need(sim["api"] and sim["studies"] == (3 if a.axis == "simulation-solve" else 0)
             and sim["solved"] is (a.axis == "simulation-solve"), "unexpected Simulation scope")
        if sim["solved"]:
            db = lab / "analysis"
            need({p.relative_to(db).as_posix(): digest(p) for p in db.rglob("*") if p.is_file()}
                 == evidence["analysis_sha256"], "Simulation files changed")
            for name in ("static", "frequency", "buckling"):
                need(read(db / (name + ".json"))["status"] == "PASS", "missing result")
    if archive:
        bridge["capture"](out, None)
    save(out / "checked.json", dict(native_examples_verified=True, engineering_release=False, manual_drag_verified=False,
                                    evidence_sha256=digest(lab / "results.json")))
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--controlled-local", action="store_true")
    p.add_argument("--tool", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    for key in ("app", "part", "assembly", "drawing"):
        p.add_argument("--" + key, type=Path)
    p.add_argument("--axis", choices=AXIS_MODES)
    p.add_argument("--lead-mm", type=float)
    p.add_argument("--source", type=Path, help="trusted checked run directory, never an arbitrary model folder")
    p.add_argument("--drawings-from", type=Path, help="update only: checked complete run preceding the model-only variant")
    p.add_argument("--intake", type=Path, help="trusted complete synthetic folder, read-only inspection only")
    p.add_argument("--change-set", type=Path, help="separately approved drive, forms or five-bar package")
    p.add_argument("--manifest", type=Path, help="reviewed intake hashes")
    p.add_argument("--expect-sha256", help="pinned digest of the reviewed intake manifest")
    args = p.parse_args()
    if args.controlled_local and not all((args.app, args.part, args.assembly, args.drawing)):
        p.error("supply a trusted executable and the three trusted blank templates")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    create.restype = ctypes.c_void_p
    ctypes.set_last_error(0)
    gate = create(None, 0, r"Local\MechRunbook_CAD_Control")
    need(gate and ctypes.get_last_error() != 183, "another capture is active")
    try:
        return run(args)
    finally:
        kernel.CloseHandle(ctypes.c_void_p(gate))


if __name__ == "__main__":
    raise SystemExit(main())
