"""CLI for portable manufacturing review drawings and two base inspection checks."""
from hashlib import sha256
import json
from pathlib import Path

from .. import __version__, artifacts
from .fit import fit
from .engine import fields, number, scalar
from .package import COMMON, WELDED, package, read, replay


def register(commands):
    parser = commands.add_parser("manufacture", allow_abbrev=False, help="review bearing fits, plate or welded details")
    ops = parser.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False, help="describe drawing and replay commands")
    ops.add_parser("fit", allow_abbrev=False, help="check bearing seat fits, process and access").add_argument("source")
    run = ops.add_parser("build", allow_abbrev=False, help="create a new drawing set with BOM and inspection limits")
    run.add_argument("source", help="design JSON or - for stdin")
    run.add_argument("--out", required=True, help="new directory")
    ops.add_parser("verify", allow_abbrev=False, help="recompute drawings, tables and hashes").add_argument("folder")
    check = ops.add_parser("inspect", allow_abbrev=False, help="replay and compare final length and underside Ra")
    check.add_argument("folder")
    check.add_argument("source", help="measurement JSON or - for stdin")


def _check(result, digest, data):
    fields(data, "measurements", "schema", "manifest_sha256", "length_mm", "ra_um")
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise ValueError("schema must be integer 1")
    if data["manifest_sha256"] != digest:
        raise ValueError("measurements reference a different package")
    checks = []
    for field, rule in zip(("length_mm", "ra_um"), result["inspection"], strict=True):
        value = scalar(number(data[field], field, 0, 1000000, "0.000001"))
        if value == 0:
            raise ValueError(f"{field} reading must be positive")
        passed = (rule["minimum"] is None or value >= rule["minimum"]) and value <= rule["maximum"]
        checks.append(dict(rule, actual=value, passed=passed))
    return dict(status="PASS" if all(row["passed"] for row in checks) else "FAIL",
                scope="Final base length and underside Ra only", checks=checks)


def _fit_request(path):
    from ..agent.cli import _convert
    from ..optimize.cli import _Integer, _Real
    try:
        raw = artifacts._read(path, 1048576)
        spec = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs,
                          parse_constant=artifacts._float, parse_int=_Integer, parse_float=_Real)
        nested = spec.get("bearings") if type(spec) is dict else None
        if type(nested) is dict and nested.get("mode") == "course":
            nested.pop("prices", None)
        return _convert(spec)
    except RecursionError as error:
        raise ValueError("excessive input nesting") from error


def dispatch(args):
    op = args.operation
    answer = dict(tool="manufacture "+op, schema=1, version=__version__, native_status="NOT_RUN")
    if op == "tools":
        return dict(answer, status="OK", commands=["manufacture fit INPUT", "manufacture build INPUT --out NEW_DIR",
                    "manufacture verify DIR", "manufacture inspect DIR MEASUREMENTS"],
                    examples={m:f"examples/manufacture/{m}.json" for m in ("welded", "plate", "fit")},
                    fit_guide="examples/manufacture/fit.md", fit_api="mechrunbook.manufacture.fit",
                    guide="examples/manufacture/README.md", api="mechrunbook.manufacture.build",
                    files={"plate":list(COMMON), "welded":list(WELDED)},
                    scope="Bearing support fits and access, finished plates or identical full-width ribs. Review only.",
                    exit_codes={"0":"built, replayed or checks passed", "1":"outside limit",
                                "2":"input, layout or file error", "3":"assumptions or insufficient evidence"})
    if op == "fit":
        return dict(answer, **fit(_fit_request(args.source)))
    if op == "build":
        folder = Path(args.out)
        if folder.exists() or folder.is_symlink() or folder.is_junction():
            raise FileExistsError(f"choose a new directory: {folder}")
        result, files = package(read(args.source))
        folder.mkdir(parents=True, exist_ok=False)
        for name, data in files.items():
            with (folder/name).open("xb") as handle:
                handle.write(data)
        answer["artifact"] = str(folder/"results.json")
    else:
        result, files = replay(args.folder)
        answer["verified"] = True
    digest = sha256(files["manifest.json"]).hexdigest()
    answer.update({k:result[k] for k in ("drawing", "revision", "purpose", "status", "weld_total_mm", "sheets")})
    answer.update(manifest_sha256=digest, bom_rows=len(result["bom"]), parts=len(result["instances"]))
    if op == "inspect":
        answer.update(_check(result, digest, read(args.source)))
    return answer
