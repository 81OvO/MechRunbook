"""Offline design or review of a pinned bridge capture. Never starts a host."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
pkg = runpy.run_path(str(HERE / "package.py"))
strict = pkg["bolted"]
decode, ordinary, need = (pkg[k] for k in ("decode", "ordinary", "need"))


def planning(folder):
    source = pkg["inventory"](folder)
    raw = (folder / "bridge.json").read_bytes()
    d = pkg["validate"](decode(raw))
    need(d["schema"] == 2 and sha256(raw).hexdigest() == source["bridge.json"], "bolted schema 2 required")
    return dict(status="UNVERIFIED", operation="bridge-issue", revision=d["revision"], source=source,
                initial=strict["intent"](d, d["initial_mm"]), revised=strict["intent"](d, d["gauge_mm"]),
                planned=dict(bed_mates=17, loaded_mates=21, empty_mates=19, drag_frames=144,
                             folder_files=sorted(pkg["OUTPUT"] | {"M6x25.SLDPRT", "PressDry.SLDASM"})),
                thread_model="M6 envelope 16 mm deep, 5 mm pilot to 20 mm, smooth nominal shank",
                host_status="NOT_RUN", native_readback=False, manual_drag_verified=False, engineering_release=False)


def inspect(folder, pin):
    """Audit an independently pinned capture. A historical session lacking it is never upgraded."""
    ordinary(folder, True)
    lab = folder / "lab"
    ordinary(lab, True)
    manifest = folder / "bridge-capture.json"
    index = manifest if manifest.exists() else lab / "results.json"
    if not index.exists():
        index = lab / "events.jsonl"
    ordinary(index)
    raw = index.read_bytes()
    need(isinstance(pin, str) and sha256(raw).hexdigest() == pin.lower(), "wrong capture digest")
    inventory = pkg["capture_inventory"](folder)
    issues = []

    def document(key):
        if key not in inventory["files"]:
            return {}
        data = (folder/key).read_bytes()
        need(sha256(data).hexdigest() == inventory["files"][key], "capture changed during inspection")
        return decode(data)

    if index != manifest:
        issues.append("historical or incomplete capture")
    else:
        ack = decode(raw)
        if (ack.get("schema") != 1 or ack.get("status") != "UNVERIFIED" or ack.get("error") is not None or
                ack.get("engineering_release") is not False):
            issues.append("failed or incomplete runner")
        if any(ack.get(k) != v for k, v in inventory.items()):
            issues.append("evidence changed")
    if inventory["missing"] or inventory["unreadable"] or set(pkg["PARTIAL_NAMES"]).intersection(inventory["files"]):
        issues.append("missing or partial evidence")
    w, s = document("lab/worker.json"), document("lab/supervisor.json")
    data = document("lab/results.json")
    source = document("before.json").get("source_sha256")
    warnings, findings = [], []
    events = []
    if "lab/events.jsonl" in inventory["files"]:
        for line in (lab/"events.jsonl").read_bytes().splitlines():
            try:
                events.append(decode(line))
            except ValueError:
                issues.append("truncated or invalid event")
                break
        warnings = [e["details"] for e in events if e["stage"] in ("open", "bridge_edit") and e["details"].get("w")]
        findings = [e["details"] for e in events if e["stage"] == "bridge_finding"]
    component_checks = {}
    problems = (ValueError, KeyError, TypeError, IndexError, OSError, AssertionError, OverflowError, AttributeError)
    try:
        need(data and source and data.get("operation") == "bridge-issue", "missing issue result")
        need(document("reviewed-index.json") == decode(pkg["encoded"](source)), "approved source set changed")
        need("evidence changed" not in issues, "changed capture")
        component_checks = pkg["assess_output"](folder, data, source) or {}
        if component_checks:
            strict["require_clean"](component_checks)
        need(not findings, "native findings")
        record_status = "CONSISTENT"
    except problems as error:
        issues.append("records: " + str(error))
        record_status = "FAIL"
    try:
        need(w and s and type(w.get("sw_exit_code")) is type(s.get("sw_exit_code")) is int and
             w["sw_exit_code"] == s["sw_exit_code"] == 0, "nonzero or unobserved application exit")
        need(s.get("worker_exit_code") == 3, "failed or missing worker completion")
        need(not any(k.startswith("lab/") for k in inventory["unreadable"] + inventory["missing"]) and
             all(name in inventory["files"] for name in ("after.json", "before.json", "execute.json")),
             "missing host evidence")
        runner = runpy.run_path(str(HERE.parent / "advanced/run.py"))
        runner["close_audit"](folder, s, w)
        strict["exit_prefix"](lab)
        host_status = "CONSISTENT"
    except problems as error:
        issues.append("host: " + str(error))
        host_status = "FAIL"
    if findings:
        issues.append("native findings retained")
    need(inventory == pkg["capture_inventory"](folder) and index.read_bytes() == raw, "evidence changed during review")
    return dict(status="FAIL" if issues else "UNVERIFIED", record_status=record_status, host_status=host_status,
                issues=issues, findings=findings, warnings=warnings, events=len(events), missing=inventory["missing"],
                component_checks=component_checks,
                supervisor_exit_hex=s.get("sw_exit_hex"), worker_observed_exit_hex=w.get("sw_exit_hex"),
                worker_exit_code=s.get("worker_exit_code"), pin_file=index.name, sha256=pin.lower(),
                engineering_release=False, manual_drag_verified=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--session", action="store_true", help="review a captured run instead of planning a job")
    parser.add_argument("--expect-sha256")
    args = parser.parse_args()
    try:
        need(args.session == bool(args.expect_sha256), "session review requires a trusted evidence digest")
        root = args.directory.absolute()
        result = inspect(root, args.expect_sha256) if args.session else planning(root)
    except (ValueError, KeyError, TypeError, OSError, IndexError, OverflowError, RecursionError) as error:
        print(json.dumps(dict(status="ERROR", message=str(error))))
        return 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 1 if result["status"] == "FAIL" else 3


if __name__ == "__main__":
    raise SystemExit(main())
