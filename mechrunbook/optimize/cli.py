"""Offline CLI and reproducible exports for the design search."""
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

from .. import __version__, artifacts
from .engine import normalize, solve

FILES = ("input.json", "results.json", "candidates.csv", "checks.csv",
         "pareto.csv", "report.html", "manifest.json")


def register(commands):
    parser = commands.add_parser("optimize", allow_abbrev=False, help="search a discrete cantilever design grid")
    ops = parser.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False, help="describe engineering and course modes")
    run = ops.add_parser("solve", allow_abbrev=False, help="evaluate all designs and select one feasible option")
    run.add_argument("source", help="request JSON file, or - for stdin")
    run.add_argument("--out", help="new directory for the complete study")
    ops.add_parser("verify", allow_abbrev=False, help="recompute all seven files").add_argument("folder")


def _json(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))+"\n").encode("ascii")


def _csv(columns, records):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader()
    writer.writerows(records)
    return stream.getvalue().encode("utf-8-sig")


def _matrix(row):
    names = ("id", "iteration", "section", "width_x_mm", "height_y_mm", "wall_mm", "weak_axis",
             "feasible", "pareto")
    return {**{k: row[k] for k in names}, **row["complexity"], **row["metrics"],
            **row.get("cost", {}), "reasons": "|".join(row["reasons"])}


def _export(spec, result):
    from .report import render
    rows = result["candidates"]
    fields = list(_matrix(rows[0]))
    checks = (dict(id=row["id"], **check) for row in rows for check in row["checks"])
    files = {
        "input.json": _json(spec),
        "results.json": _json(result),
        "candidates.csv": _csv(fields, (_matrix(row) for row in rows)),
        "checks.csv": _csv(["id", *rows[0]["checks"][0]], checks),
        "pareto.csv": _csv(fields, (_matrix(row) for row in rows if row["pareto"])),
        "report.html": render(spec, result).encode("utf-8"),
    }
    files["manifest.json"] = _json(dict(schema=1, solver="optimize.cantilever.v1", mode=spec["mode"],
                                        status=result["status"], files={k:sha256(v).hexdigest() for k,v in files.items()}))
    return files


class _Integer(str):
    """Discard ignored price literals before applying the interpreter integer limit."""


class _Real(str):
    """Defer floating-point conversion until course-mode prices have been discarded."""


def _convert(value):
    if type(value) is _Integer:
        return int(value)
    if type(value) is _Real:
        return artifacts._float(value)
    if type(value) is dict:
        return {k:_convert(value[k]) for k in sorted(value)}
    if type(value) is list:
        return [_convert(v) for v in value]
    return value


def _read(path):
    try:
        data = artifacts._read(path, 1048576)
        request = json.loads(data.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs,
                             parse_constant=artifacts._float, parse_float=_Real, parse_int=_Integer)
        if type(request) is dict and request.get("mode") == "course":
            request.pop("prices", None)
        # Canonical key order also applies on the first render and on replay.
        return normalize(_convert(request))
    except RecursionError as exc:
        raise ValueError("excessive input nesting") from exc


def _verify(folder):
    if (folder.is_symlink() or folder.is_junction() or not folder.is_dir()
            or {p.name for p in folder.iterdir()} != set(FILES)):
        raise ValueError("expected an optimize directory with exactly seven files")
    for path in folder.iterdir():
        if path.is_symlink() or path.is_junction() or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError(f"expected a unique regular file: {path.name}")
    spec = _read(folder/"input.json")
    result = solve(spec)
    files = _export(spec, result)
    for name, expected in files.items():
        path = folder/name
        if path.stat().st_size != len(expected) or path.read_bytes() != expected:
            raise ValueError(f"recomputed output differs: {name}")
    return result, files


def dispatch(args):
    op = args.operation
    answer = dict(tool="optimize "+op, schema=1, version=__version__, native_status="NOT_RUN")
    if op == "tools":
        return dict(answer, status="OK", commands=["optimize solve INPUT [--out NEW_DIR]", "optimize verify DIR"],
                    examples={m:f"examples/optimize/{m}.json" for m in ("engineering","course")},
                    guide="examples/optimize/README.md", api="mechrunbook.optimize.solve", files=list(FILES),
                    scope="Uniform bar and rectangular tube. Engineering uses priced stock. Course prioritizes simplicity.",
                    exit_codes={"0":"OK or feasible", "1":"infeasible", "2":"input, calculation or file error"})
    if op == "verify":
        result, files = _verify(Path(args.folder))
        answer["verified"] = True
    else:
        spec = _read(args.source)
        result = solve(spec)
        if args.out is None:
            return dict(answer, **result)
        folder = Path(args.out)
        if folder.exists() or folder.is_symlink() or folder.is_junction():
            raise FileExistsError(f"choose a new directory: {folder}")
        files = _export(spec, result)
        folder.mkdir(parents=True, exist_ok=False)
        for name, data in files.items():
            with (folder/name).open("xb") as handle:
                handle.write(data)
        answer.update(artifact=str(folder/"results.json"), html=str(folder/"report.html"))
    fields = ("mode", "status", "total", "feasible_count", "pareto_count", "recommended")
    return dict(answer, **{k:result[k] for k in fields}, manifest_sha256=sha256(files["manifest.json"]).hexdigest())
