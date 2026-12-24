"""Run one bounded design loop or replay the entire review directory with no CAD."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from .. import __version__, artifacts, manufacture
from ..fea import cli as beam
from ..optimize.cli import _Integer, _Real
from .brief import compile_brief
from .engine import plan
from .solid import plate_step


def register(commands):
    group = commands.add_parser("agent", allow_abbrev=False, help="design and verify a solid cantilever from a brief")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False, help="list inputs, stops and review files")
    run = ops.add_parser("run", allow_abbrev=False, help="plan, choose, check and correct within the original constraints")
    run.add_argument("source", help="brief JSON or - for stdin")
    run.add_argument("--out", required=True, help="new directory")
    check = ops.add_parser("verify", allow_abbrev=False, help="rerun all decisions and compare every file")
    check.add_argument("folder")
    check.add_argument("--expect-sha256", help="trusted, independently retained root manifest digest")


def _convert(value):
    if type(value) is _Integer:
        return int(value)
    if type(value) is _Real:
        result = artifacts._float(value)
        if Decimal(value) != Decimal(str(result)):
            raise ValueError("input precision would be lost")
        return result
    if type(value) is dict:
        return {k: _convert(value[k]) for k in sorted(value)}
    if type(value) is list:
        return [_convert(item) for item in value]
    return value


def _read(path):
    try:
        data = artifacts._read(path, 1048576)
        spec = json.loads(data.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs,
                          parse_constant=artifacts._float, parse_int=_Integer, parse_float=_Real)
        if type(spec) is dict and spec.get("mode") == "course":
            spec.pop("prices", None)
        return _convert(spec)
    except RecursionError as error:
        raise ValueError("excessive input nesting") from error


def _json(data):
    return (json.dumps(data, sort_keys=True, ensure_ascii=True, allow_nan=False, indent=2) + "\n").encode("ascii")


def _digest(data):
    return sha256(data).hexdigest()


def _bundle(request):
    from .report import render
    brief, clauses = compile_brief(request)
    spec, result, studies, drawing = plan(brief)
    attempts = result["attempts"]
    ok = result["status"] == "PASS"
    if (len(studies) != result["attempt_count"] or len(attempts) != len(studies)
            or ok != (drawing is not None) or drawing != result["manufacturing"]
            or ok != (result["recommended"] is not None)
            or ok != bool(attempts and attempts[-1]["passed"])):
        raise ValueError("inconsistent design and delivery verdict")
    # A clause input must retain its original lines. Replaying it repeats unit conversion.
    original = request if "requirements" in request else spec
    files = {"input.json": _json(original), "results.json": _json(result)}
    if len(files["input.json"]) > 1048576:
        raise ValueError("canonical input exceeds 1 MiB")
    events = []

    def event(action, **fields):
        events.append(dict(sequence=len(events)+1, action=action, **fields))

    event("requirements", input_sha256=_digest(files["input.json"]), clauses=clauses,
          requirements={k:spec.get(k) for k in ("task","limits","finish")}, missing=result["missing"],
          loads=result["loads"], mode=result["mode"])
    if not result["missing"]:
        event("screen", ranked=[dict(id=c["id"], reasons=c["reasons"]) for c in result["candidates"]])
    for j, (attempt, pair) in enumerate(zip(attempts, studies, strict=True), 1):
        task, solved = pair
        if (task != attempt["input"] or solved["summary"] != attempt["summary"]
                or attempt["iteration"] != j or (attempt["passed"] and solved["status"] != "SOLVED")):
            raise ValueError("inconsistent verification record")
        folder = f"studies/{j:02}/"
        data = beam._export(task, solved)
        files.update({folder+name: blob for name, blob in data.items()})
        event("design", iteration=j, candidate=attempt["id"], study=folder,
              width_mm=task["width_x_mm"], thickness_mm=task["height_y_mm"], length_mm=task["length_mm"])
        event("verify", iteration=j, candidate=attempt["id"], passed=attempt["passed"],
              numerical_status=solved["status"], checks=attempt["checks"], reasons=attempt["reasons"],
              study_sha256=_digest(data["manifest.json"]))
        if not attempt["passed"]:
            event("feedback", iteration=j, rejected=attempt["id"], reasons=attempt["reasons"],
                  evidence=attempt["feedback"], excluded=attempt["excluded"], next_candidate=attempt["next"])
    if ok:
        last = attempts[-1]
        if (last["id"] != result["recommended"] or last["input"]["width_x_mm"] != drawing["width_mm"]
                or last["input"]["height_y_mm"] != drawing["thickness_mm"]
                or spec["task"]["span_mm"] != drawing["length_mm"]
                or any(drawing.get(k) != value for k,value in spec["finish"].items())
                or not all(c["passed"] for c in last["checks"])):
            raise ValueError("drawing does not match the verified candidate")
        sheets = manufacture.export(drawing)
        files["part.step"] = plate_step(drawing)
        files.update({"drawing/"+name: blob for name, blob in sheets.items()})
        event("draw", design=last["id"], drawing=drawing["drawing"], revision=drawing["revision"],
              solid_sha256=_digest(files["part.step"]), manifest_sha256=_digest(sheets["manifest.json"]))
    event("stop", status=result["status"], reason=result["stop"], recommended=result["recommended"],
          remaining=result["remaining"], results_sha256=_digest(files["results.json"]), engineering_release=False)
    files["trace.jsonl"] = b"".join((json.dumps(e, sort_keys=True, allow_nan=False)+"\n").encode("ascii")
                                    for e in events)
    files["report.html"] = render(spec, result).encode("utf-8")
    files["manifest.json"] = _json(dict(schema=1, generator="agent.cantilever.v1", version=__version__,
                                        status=result["status"], stop=result["stop"],
                                        files={k:_digest(v) for k,v in files.items()}))
    return result, files


def _regular(path, directory=False):
    if (path.is_symlink() or path.is_junction()
            or not (path.is_dir() if directory else path.is_file() and path.stat().st_nlink == 1)):
        raise ValueError(f"expected local directory or unique regular file: {path.name}")


def _verify(root, expected):
    _regular(root, True)
    _regular(root/"input.json")
    result, files = _bundle(_read(root/"input.json"))
    if expected is not None and _digest(files["manifest.json"]) != expected.lower():
        raise ValueError("root manifest differs from pinned digest")
    # Derive the allowed tree from the new computation, never from an old manifest.
    dirs = {p.as_posix() for k in files for p in Path(k).parents}
    for folder in sorted(dirs):
        directory = root/folder
        _regular(directory, True)
        allowed = {Path(k).name for k in dirs.union(files) if k != "." and Path(k).parent == Path(folder)}
        if {p.name for p in directory.iterdir()} != allowed:
            raise ValueError(f"unexpected file set in {folder}")
    for k, blob in files.items():
        path = root/k
        _regular(path)
        if path.stat().st_size != len(blob) or path.read_bytes() != blob:
            raise ValueError(f"recomputed output differs: {k}")
    return result, files


def _write(root, files):
    root.mkdir(parents=True, exist_ok=False)
    for name, blob in files.items():
        path = root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(blob)


def dispatch(args):
    op = args.operation
    base = dict(tool="agent "+op, version=__version__, schema=1, native_status="NOT_RUN", engineering_release=False)
    if op == "tools":
        return dict(base, status="OK", commands=["agent run INPUT --out NEW_DIR",
                    "agent verify DIR [--expect-sha256 SHA256]"], guide="examples/agent/README.md",
                    examples={k:f"examples/agent/{k}.json" for k in
                              ("engineering","course","repair","impossible","budget","missing","brief")},
                    api="mechrunbook.agent.solve", scope="Review of a uniform rectangular cantilever from supplied stock",
                    files=["input.json","results.json","report.html","trace.jsonl","manifest.json"],
                    conditional=["studies/NN/","drawing/","part.step"], exit_codes={"0":"pass", "1":"design stopped", "2":"input or evidence error"})
    root = Path(args.out if op == "run" else args.folder)
    if op == "run":
        if root.exists() or root.is_symlink() or root.is_junction():
            raise FileExistsError(f"choose a new directory: {root}")
        result, files = _bundle(_read(args.source))
        _write(root, files)
    else:
        result, files = _verify(root, args.expect_sha256)
        base["verified"] = True
    keys = ("mode","status","stop","missing","total","attempt_count","recommended")
    return dict(base, **{k:result[k] for k in keys}, artifact=str(root/"results.json"),
                html=str(root/"report.html"), manifest_sha256=_digest(files["manifest.json"]),
                drawing=str(root/"drawing/base.svg") if result["status"] == "PASS" else None)
