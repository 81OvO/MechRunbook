"""JSON entry points for the turned-part design review."""
import json

from .. import __version__
from ..agent.cli import _read
from .bundle import build, verify


def tools():
    return dict(schema=1, version=__version__, tool="turning tools", status="OK",
                commands=["build INPUT --out NEW_DIR", "verify DIR --expect-sha256 HASH"],
                api="mechrunbook.turning", functions=["review", "build", "verify"],
                guide="examples/turning/README.md", example="examples/turning/pair.json",
                dependency="cadquery-ocp-novtk 8 for STEP", units="mm", angle_unit="deg",
                files=["input.json", "result.json", "inspection.csv", "manifest.json",
                       "<id>.step", "<id>.svg", "<id>.dxf"],
                native_status="NOT_RUN", engineering_release=False,
                exit_codes={"0":"tools or successful screening", "1":"failed design checks retained",
                            "2":"invalid input, geometry or evidence"})


def _commands(group):
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    make = ops.add_parser("build", allow_abbrev=False)
    make.add_argument("source")
    make.add_argument("--out", required=True)
    check = ops.add_parser("verify", allow_abbrev=False)
    check.add_argument("source")
    check.add_argument("--expect-sha256", required=True)


def register(commands):
    _commands(commands.add_parser("turning", allow_abbrev=False, help="review stepped shafts and sleeves"))


def dispatch(args):
    if args.operation == "tools":
        return tools()
    if args.operation == "build":
        response = build(_read(args.source), args.out)
    else:
        response = verify(args.source, expect_sha256=args.expect_sha256)
    return dict(response, tool="turning " + args.operation)


def main(argv):
    from ..__main__ import Parser
    parser = Parser(prog="mechrunbook turning", allow_abbrev=False)
    _commands(parser)
    try:
        result = dispatch(parser.parse_args(argv))
    except (ValueError, OSError, RuntimeError, TypeError, ArithmeticError, LookupError) as exc:
        result = dict(tool="turning", status="ERROR", error=dict(type=type(exc).__name__, message=str(exc)))
    print(json.dumps(result, allow_nan=False))
    return {"FAIL":1, "ERROR":2}.get(result["status"], 0)
