"""File boundary for the pure-Python cantilever solver."""
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

from .. import __version__, artifacts
from .engine import solve

FILES = ("input.json", "results.json", "nodes.csv", "modes.csv", "convergence.csv",
         "report.html", "manifest.json")


def register(commands):
    parser = commands.add_parser("fea", allow_abbrev=False, help="analyse a uniform cantilever beam")
    ops = parser.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False, help="describe the beam model and its outputs")
    run = ops.add_parser("solve", allow_abbrev=False, help="run two meshes and analytical checks")
    run.add_argument("source", help="input JSON file, or - for stdin")
    run.add_argument("--out", help="new directory for the complete study")
    verify = ops.add_parser("verify", allow_abbrev=False, help="recompute all seven files")
    verify.add_argument("folder")
    verify.add_argument("--expect-sha256", help="independently retained manifest digest")


def _json(value):
    return (json.dumps(value, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("ascii")


def _csv(records):
    stream = StringIO(newline="")
    first = next(records)
    writer = csv.DictWriter(stream, fieldnames=list(first))
    writer.writeheader()
    writer.writerow(first)
    writer.writerows(records)
    return stream.getvalue().encode("utf-8-sig")


def _modes(result):
    for name in ("modal", "buckling"):
        for row in result[name]:
            for node, displacement in zip(result["nodes"], row["shape"], strict=True):
                yield dict(study=name, axis=row["axis"], order=row["order"],
                           frequency_Hz=row.get("frequency_Hz"), critical_load_N=row.get("critical_load_N"),
                           factor=row.get("factor"), relative_residual=row["relative_residual"],
                           node=node["node"], z_mm=node["z_mm"], shape=displacement)


def _export(request, result):
    from .report import render
    files = {
        "input.json": _json(request),
        "results.json": _json(result),
        "nodes.csv": _csv(iter(result["nodes"])),
        "modes.csv": _csv(_modes(result)),
        "convergence.csv": _csv(iter(result["convergence"])),
        "report.html": render(request, result).encode("utf-8"),
    }
    files["manifest.json"] = _json(dict(schema=1, solver="fea.cantilever_rect_z.v1",
                                        status=result["status"],
                                        files={k: sha256(v).hexdigest() for k, v in files.items()}))
    return files


def _read(path):
    try:
        return artifacts.read_request(path)
    except RecursionError as exc:
        raise ValueError("excessive input nesting") from exc


def _verify(folder):
    if (folder.is_symlink() or folder.is_junction() or not folder.is_dir()
            or {p.name for p in folder.iterdir()} != set(FILES)):
        raise ValueError("expected a complete fea directory with exactly seven files")
    for path in folder.iterdir():
        if path.is_symlink() or path.is_junction() or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError(f"expected a unique regular file: {path.name}")
    request = _read(folder/"input.json")
    result = solve(request)
    records = _export(request, result)
    for name, expected in records.items():
        path = folder/name
        if path.stat().st_size != len(expected) or path.read_bytes() != expected:
            raise ValueError(f"recomputed output differs: {name}")
    return result, records


def dispatch(args):
    op = args.operation
    answer = dict(tool="fea "+op, schema=1, version=__version__, mode="offline", native_status="NOT_RUN")
    if op == "tools":
        return dict(answer, status="OK", commands=["fea solve INPUT [--out NEW_DIR]",
                    "fea verify DIR [--expect-sha256 HEX]"],
                    example="examples/fea/cantilever.json", method="examples/fea/METHOD.md",
                    api="mechrunbook.fea.solve", files=list(FILES),
                    scope="Euler-Bernoulli rectangular cantilever on +Z. Two uncoupled bending planes.",
                    exit_codes={"0": "OK or solved", "1": "numerical checks failed", "2": "input or file error"})
    if op == "verify":
        result, records = _verify(Path(args.folder))
        if args.expect_sha256 is not None and sha256(records["manifest.json"]).hexdigest() != args.expect_sha256.lower():
            raise ValueError("fea manifest digest differs from independent pin")
        answer["verified"] = True
    else:
        request = _read(args.source)
        result = solve(request)
        if args.out is None:
            return dict(answer, **result)
        folder = Path(args.out)
        if folder.is_symlink() or folder.is_junction() or folder.exists():
            raise FileExistsError(f"choose a new directory: {folder}")
        records = _export(request, result)
        folder.mkdir(parents=True, exist_ok=False)
        for name, data in records.items():
            with (folder/name).open("xb") as stream:
                stream.write(data)
        answer.update(artifact=str(folder/"results.json"), html=str(folder/"report.html"))
    return dict(answer, status=result["status"], summary=result["summary"], warnings=result["warnings"],
                manifest_sha256=sha256(records["manifest.json"]).hexdigest())
