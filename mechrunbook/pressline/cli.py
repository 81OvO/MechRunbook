"""CLI for a pressure test station and transfer carriage."""
from pathlib import Path

from .. import __version__
from .bundle import build, read, verify


def register(commands):
    group = commands.add_parser("pressline", allow_abbrev=False, help="review transfer, pressure test and sorting")
    options = group.add_subparsers(dest="operation", required=True)
    options.add_parser("tools", allow_abbrev=False)
    job = options.add_parser("run", allow_abbrev=False)
    job.add_argument("source")
    job.add_argument("--out")
    replay = options.add_parser("verify", allow_abbrev=False)
    replay.add_argument("source")
    replay.add_argument("--expect-sha256")


def dispatch(args):
    op = args.operation
    info = dict(tool="pressline " + op, schema=1, version=__version__, native_status="NOT_RUN",
                engineering_release=False, manufacturing_release=False, safety_release=False, production_release=False)
    if op == "tools":
        return dict(info, status="OK", api="mechrunbook.pressline", guide="examples/pressline/README.md",
                    commands=["run INPUT [--out NEW_DIR]", "verify DIR [--expect-sha256 HEX]"],
                    example="examples/pressline/ring.json", counterexample="examples/pressline/blocked.json",
                    exit_codes={"0": "tools", "1": "failed screen", "2": "invalid input or evidence",
                                "3": "offline model only"})
    if op == "run":
        value = build(read(args.source), out=args.out)
        if args.out is None:
            return dict(value, tool=info["tool"])
        root = Path(args.out)
    else:
        root = Path(args.source)
        value = verify(root, expect_sha256=args.expect_sha256)
        info["verified"] = True
    return dict(info, status=value["status"], screening_status=value["screening_status"],
                manifest_sha256=value["manifest_sha256"], requirements_sha256=value["requirements_sha256"],
                input_sha256=value["input_sha256"], revision=value["revision"], issues=value["issues"],
                period_s=value["cycle"]["period_s"], reserve_mm=value["cycle"]["reserve_mm"],
                pairs_checked=value["sweep"]["pairs_checked"], artifact=str(root / "result.json"))
