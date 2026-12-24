"""CLI and reproducible offline exchanges for four-component axis screening."""
import csv
from hashlib import sha256
import io
import json
from pathlib import Path

from .. import __version__, artifacts
from .engine import select

COMPONENTS = ("motor", "screw", "bearing", "reducer")
FILES = ("input.json", "selection.json", "combinations.csv", "checks.csv", "report.html")
MANIFEST = "manifest.json"


def register(commands):
    sizing = commands.add_parser("sizing", allow_abbrev=False, help="screen a horizontal ball-screw axis")
    ops = sizing.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False, help="describe sizing inputs and outputs")
    plan = ops.add_parser("select", allow_abbrev=False, help="evaluate the whole catalog")
    plan.add_argument("source", help="input JSON file, or - for stdin")
    plan.add_argument("--out", help="new directory for the complete JSON, HTML and CSV results")
    ops.add_parser("verify", allow_abbrev=False, help="recompute an exported selection").add_argument("folder")


def _csv(rows):
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\r\n")
    for row in rows:
        # Text is made inert for spreadsheet import. Numeric values remain numeric.
        w.writerow(["'"+v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                    and v not in ("=", "<=", ">=") else v for v in row])
    return buf.getvalue().encode("utf-8-sig")


def _matrix(result):
    fields = sorted(result["combinations"][0]["metrics"])
    yield ["position", *COMPONENTS, "feasible", "cost_points", "worst_utilization", "reasons", *fields]
    for n, row in enumerate(result["combinations"], 1):
        yield [n, *(row["ids"][key] for key in COMPONENTS), row["feasible"], row["cost_points"],
               row["worst_utilization"], "|".join(row["reasons"]), *(row["metrics"][k] for k in fields)]


def _checks(result):
    names = ("key", "actual", "op", "limit", "unit", "pass", "utilization", "margin_pct")
    yield ["position", *COMPONENTS, *names]
    for n, row in enumerate(result["combinations"], 1):
        for check in row["checks"]:
            yield [n, *(row["ids"][key] for key in COMPONENTS), *(check[key] for key in names)]


def _json(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n").encode("ascii")


def _export(request, result):
    from .report import render
    records = {
        "input.json": _json(request),
        "selection.json": _json(result),
        "combinations.csv": _csv(_matrix(result)),
        "checks.csv": _csv(_checks(result)),
        "report.html": render(request, result).encode("utf-8"),
    }
    records[MANIFEST] = _json(dict(schema=1, version=__version__, status=result["status"],
                                   files={k:sha256(v).hexdigest() for k,v in records.items()}))
    return records


def _read(source):
    try:
        return artifacts.read_request(source)
    except RecursionError as exc:
        raise ValueError("excessive input nesting") from exc


def _regular(path):
    if path.is_symlink() or path.is_junction():
        raise ValueError(f"expected a regular local path: {path.name}")
    if not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError(f"missing or linked output: {path.name}")


def _verify(folder):
    if (folder.is_symlink() or folder.is_junction() or not folder.is_dir()
            or {p.name for p in folder.iterdir()} != {*FILES, MANIFEST}):
        raise ValueError("expected a complete sizing directory with exactly six files")
    for path in folder.iterdir():
        _regular(path)
    request = _read(folder/"input.json")
    result = select(request)
    for name, expected in _export(request, result).items():
        path = folder/name
        if path.stat().st_size != len(expected) or path.read_bytes() != expected:
            raise ValueError(f"recomputed output differs: {name}")
    return result


def _summary(op, result):
    winner = result["combinations"][0] if result["feasible_count"] else None
    return dict(tool="sizing "+op, schema=1, version=__version__, status=result["status"],
                total=result["total"], feasible_count=result["feasible_count"],
                recommended=winner["ids"] if winner else None, illustrative=True)


def dispatch(args):
    op = args.operation
    if op == "tools":
        return dict(tool="sizing tools", schema=1, version=__version__, status="OK", mode="offline",
                    commands=["sizing select INPUT [--out NEW_DIR]", "sizing verify DIR"],
                    example="examples/sizing/axis.json", method="examples/sizing/METHOD.md",
                    components=COMPONENTS, files=[*FILES, MANIFEST],
                    scope="Illustrative catalog, horizontal ball-screw axis, no procurement approval",
                    exit_codes={"0":"OK or feasible", "1":"no feasible combination", "2":"input or file error"})
    if op == "verify":
        result = _verify(Path(args.folder))
        return dict(_summary(op, result), verified=True)
    request = _read(args.source)
    result = select(request)
    summary = _summary(op, result)
    if args.out is None:
        return dict(summary, **result)
    folder = Path(args.out)
    if folder.exists() or folder.is_symlink() or folder.is_junction():
        raise FileExistsError(f"choose a new directory: {folder}")
    records = _export(request, result)
    folder.mkdir(parents=True, exist_ok=False)
    for name, data in records.items():
        with (folder/name).open("xb") as stream:
            stream.write(data)
    return dict(summary, artifact=str(folder/"selection.json"), html=str(folder/"report.html"),
                manifest_sha256=sha256(records[MANIFEST]).hexdigest())

