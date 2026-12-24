"""CLI for portable manufacturing review drawings and two base inspection checks."""
from hashlib import sha256
from pathlib import Path

from .. import __version__
from .engine import fields, number, scalar
from .package import COMMON, WELDED, package, read, replay


def register(commands):
    parser = commands.add_parser("manufacture", allow_abbrev=False, help="detail a plate or twin-rib weldment")
    ops = parser.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False, help="describe drawing and replay commands")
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


def dispatch(args):
    op = args.operation
    answer = dict(tool="manufacture "+op, schema=1, version=__version__, native_status="NOT_RUN")
    if op == "tools":
        return dict(answer, status="OK", commands=["manufacture build INPUT --out NEW_DIR",
                    "manufacture verify DIR", "manufacture inspect DIR MEASUREMENTS"],
                    examples={m:f"examples/manufacture/{m}.json" for m in ("welded", "plate")},
                    guide="examples/manufacture/README.md", api="mechrunbook.manufacture.build",
                    files={"plate":list(COMMON), "welded":list(WELDED)},
                    scope="Finished plate or identical full-width ribs with four continuous fillet runs. Review only.",
                    exit_codes={"0":"built, replayed or two readings in range", "1":"reading outside limit",
                                "2":"input, layout or file error"})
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
