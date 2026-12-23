"""Offline, paired timing review of two live backends. Never opens a model or a session."""

from hashlib import sha256
import json
import math
from pathlib import PureWindowsPath
import re
from statistics import median

from .. import __version__
from ..artifacts import _read, decode
from .validation import fields, local, require


COMMANDS = {"live-compare": "sw live-compare --pair ADDIN_REQUEST ADDIN_REPLY COM_REQUEST COM_REPLY "
                            "[--pair ...] (offline, paired live receipts)"}


def _digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode("ascii")).hexdigest()


def _time(n):
    require(type(n) in (int, float) and math.isfinite(n) and 0 <= n < 1e10, "invalid duration")
    return n


def _count(n):
    require(type(n) is int and 0 <= n < 2**63, "invalid count")
    return n


def _path(name):
    require(type(name) is str, "expected a model or output path")
    path = PureWindowsPath(name)
    require(path.is_absolute() and len(path.drive) == 2 and ".." not in path.parts
            and all(v == v.rstrip(" .") and ":" not in v for v in path.parts[1:]),
            "expected an absolute local Windows path")
    return path


def _workload(raw):
    request = decode(raw)
    fields(request, "op", "body")
    op, body = request["op"], request["body"]
    require(op in ("inspect", "batch", "edit") and type(body) is dict, "copy operation required")
    output = _path(body.pop("out"))
    source = _path(body["source"])
    files = body["files"]
    require(source.suffix.lower() == ".sldasm" and type(files) is dict and source.name in files
            and len(files) >= 2 and len({f.casefold() for f in files}) == len(files)
            and all(PureWindowsPath(k).name == k and type(v) is str and re.fullmatch("[0-9a-f]{64}", v)
                    for k, v in files.items()), "incomplete model identity")
    require(output != source.parent and source.parent not in output.parents, "output overlaps input")
    actions = body.get("actions", [])
    require(type(actions) is list and (op == "inspect") == (not actions)
            and all(type(a) is dict for a in actions), "unexpected action list")
    return _digest(request), output, op, actions, source, files


def _sample(request_path, reply_path, mode):
    raw = _read(local(request_path), 1 << 20)
    workload, output, op, actions, source, files = _workload(raw)
    response = _read(local(reply_path), 32 << 20)
    reply = decode(response)
    require(type(reply) is dict and type(reply["schema"]) is int and reply["schema"] == 1
            and reply["version"] == __version__ and reply["tool"] == "sw live"
            and reply["operation"] == "live" and reply["mode"] == mode and reply["op"] == op
            and reply["cad_started"] is False and not {"fault", "error", "outcome"}.intersection(reply)
            and reply["status"] == "OK" and reply["native_status"] == "UNVERIFIED"
            and reply["request_sha256"] == sha256(raw).hexdigest(), "wrong backend, status or request")
    identity = reply["request_id"]
    require(type(identity) is str and re.fullmatch("[0-9a-f]{32}", identity), "invalid request id")
    session = (_count(reply["session_pid"]), _count(reply["session_started_utc_ticks"]))
    require(all(session), "missing session identity")
    result = reply["result"]
    require(type(result) is dict and result["status"] == "OK"
            and not {"error", "pending", "cleanup_error", "error_type"}.intersection(result),
            "unsuccessful CAD operation")
    metrics = result["metrics"]
    stages, calls = metrics["stages_ms"], metrics["calls"]
    require(type(stages) is dict and stages and type(calls) is dict and calls, "missing counters")
    wall, inner = _time(reply["elapsed_ms"]), _time(metrics["elapsed_ms"])
    require(wall + 1 >= inner and inner > 0 and wall > 0, "inconsistent operation and controller times")
    stages = {k: _time(v) for k, v in stages.items()}
    calls = {k: _count(v) for k, v in calls.items()}
    require(sum(calls.values()) and max(stages.values()) <= inner + 1, "inconsistent stage or call counters")
    require(calls.get("ForceRebuild3", 0) == metrics["rebuilds"], "inconsistent rebuild counters")
    baseline_opens = len(files) * (2 if actions else 1)
    # ReplaceComponents2 may close a part. The copy engine explicitly reloads
    # missing part documents and reports those extra OpenDoc6 calls.
    replacements = sum(a["op"] == "replace" for a in actions)
    require(baseline_opens <= calls.get("OpenDoc6", 0) <= baseline_opens + replacements * (len(files) - 1)
            and calls.get("Save3", 0) == int(bool(actions)), "inconsistent open or save counters")
    for action, counter in (("add", "CreateMate"), ("delete", "DeleteSelection2"),
                            ("replace", "ReplaceComponents2")):
        require(calls.get(counter, 0) == sum(a["op"] == action for a in actions), "incorrect action count")
    sample = dict(mode=mode, request_id=identity, request_sha256=reply["request_sha256"],
                  reply_sha256=sha256(response).hexdigest(), controller_ms=wall, operation_ms=inner,
                  queue_ms=_time(reply["queue_ms"]), calls=calls, rebuilds=_count(metrics["rebuilds"]),
                  stages_ms=stages)
    require(result["committed"] is True and _path(result["output"]) == output
            and (op == "inspect" or result["reopened"] is True), "uncommitted copy or failed reopen")
    return workload, output, op, session, sample, _outcome(result, actions, source, files)


def _outcome(result, actions, source, files):
    steps = result["steps"]
    require(type(steps) is list and len(steps) == len(actions), "incomplete operation steps")
    for index, (step, action) in enumerate(zip(steps, actions)):
        op = action["op"]
        name = action["instance" if op == "replace" else "name"]
        require(type(step) is dict and _count(step["index"]) == index and step["status"] == "OK"
                and step["op"] == op and step["name"] == name, "inconsistent action order or result")
        _time(step["elapsed_ms"])
    saved = result["files"]
    require(type(saved) is dict and saved.keys() == files.keys()
            and all(saved[k] == v for k, v in files.items() if k != source.name or not actions)
            and re.fullmatch("[0-9a-f]{64}", saved[source.name])
            and (not actions or saved[source.name] != files[source.name]), "model files changed unexpectedly")
    model = result["model"]
    require(model["type"] == "assembly" and model["file"] == source.name, "wrong assembly")
    instances, mates = {}, {}
    for row in model["instances"]:
        key = row["instance"]
        require(key not in instances and row["file"] in files and type(row["fixed"]) is bool,
                "ambiguous instance in assembly")
        instances[key] = [row[k] for k in ("file", "configuration", "fixed", "hidden",
                                           "constrained", "transform", "faces")]
    require(instances, "missing assembly instances")
    for mate in model["mates"]:
        key = mate["name"]
        require(key not in mates, "ambiguous mate in assembly")
        require({"type", "error", "warning", "suppressed", "sides"} <= mate.keys()
                and (mate["type"] == -1 or "alignment" in mate), "incomplete mate")
        mates[key] = {k: v for k, v in mate.items() if k != "id"}
    # Exact structural comparison. Generated document IDs and save-time assembly
    # bytes can vary. A pose difference prevents a paired timing conclusion.
    parts = sorted(model["parts"], key=lambda p: p["file"])
    require([p["file"] for p in parts] == sorted(files.keys() - {source.name}), "missing parts")
    features = [{k: v for k, v in f.items() if k != "id"} for f in model["features"]]
    return _digest([model["configuration"], model["needs_rebuild"], instances, mates, parts, features])


def _summary(samples):
    def group(field):
        keys = sorted({k for row in samples for k in row[field]})
        return {k: median(row[field].get(k, 0) for row in samples) for k in keys}
    return dict(controller_ms=median(s["controller_ms"] for s in samples),
                operation_ms=median(s["operation_ms"] for s in samples),
                stages_ms=group("stages_ms"), calls=group("calls"),
                rebuilds=median(s["rebuilds"] for s in samples))


def compare_live(pairs):
    """Compare 1..32 pairs from one session, without certifying their provenance."""
    require(type(pairs) in (tuple, list) and 1 <= len(pairs) <= 32, "expected 1..32 pairs")
    rows, ids, outputs = [], set(), set()
    reference = None
    for pair in pairs:
        require(type(pair) in (list, tuple) and len(pair) == 4, "expected two request/reply pairs")
        row = {}
        for mode, req, reply in (("addin", *pair[:2]), ("external", *pair[2:])):
            workload, output, op, session, sample, outcome = _sample(req, reply, mode)
            key = workload, session, outcome, sample["rebuilds"], sample["calls"]["OpenDoc6"], sorted(sample["stages_ms"])
            if reference is None:
                reference = key
            require(key == reference, "workload, session, results or rebuild schedule differ")
            require(output not in outputs and sample["request_id"] not in ids, "reused output or request id")
            outputs.add(output)
            ids.add(sample["request_id"])
            row[mode] = sample
        row["external_minus_addin_ms"] = {
            k: row["external"][k] - row["addin"][k] for k in ("controller_ms", "operation_ms")}
        rows.append(row)
    return dict(schema=1, version=__version__, operation="live-compare", tool="sw live-compare",
                mode="offline", status="UNVERIFIED", native_status="NOT_RUN", cad_started=False,
                provenance_verified=False, speedup_verified=False, motion_verified=False,
                workload_sha256=workload, compared_state_sha256=outcome, action=op, pairs=len(rows), samples=rows,
                session_pid=session[0], session_started_utc_ticks=session[1],
                medians={mode: _summary([row[mode] for row in rows]) for mode in ("addin", "external")},
                median_paired_external_minus_addin_ms={
                    k: median(row["external_minus_addin_ms"][k] for row in rows)
                    for k in ("controller_ms", "operation_ms")})


def register(sub):
    parser = sub.add_parser("live-compare", allow_abbrev=False, help=COMMANDS["live-compare"])
    parser.add_argument("--pair", required=True, action="append", nargs=4,
                        metavar=("ADDIN_REQUEST", "ADDIN_REPLY", "COM_REQUEST", "COM_REPLY"))
