"""CLI registration and JSON responses for free solid modelling."""
import json
from pathlib import Path

from .. import __version__
from ..agent.cli import _read
from .bundle import build, verify
from .spec import OPS


def tools():
    return dict(schema=1, tool="solid tools", version=__version__, status="OK",
                commands=["build FILE --out NEW_DIR", "verify DIR [--expect-sha256 HEX]"],
                operations=sorted(OPS), api="mechrunbook.solid", guide="docs/solid.md",
                example="examples/solid/profile.json", dependency="cadquery-ocp-novtk 8",
                units="mm", angle_unit="deg", native_status="NOT_RUN", engineering_release=False,
                exit_codes={"0": "tools or successful solid", "2": "input, kernel or evidence error"})


def _commands(group):
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    make = ops.add_parser("build", allow_abbrev=False)
    make.add_argument("source")
    make.add_argument("--out", required=True)
    check = ops.add_parser("verify", allow_abbrev=False)
    check.add_argument("source")
    check.add_argument("--expect-sha256")


def register(commands):
    _commands(commands.add_parser("solid", allow_abbrev=False, help="parametric boundary representation and STEP"))


def dispatch(args):
    if args.operation == "tools":
        return tools()
    if args.operation == "build":
        folder = Path(args.out)
        result = build(_read(args.source), folder)
    else:
        folder = Path(args.source)
        result = verify(folder, expect_sha256=args.expect_sha256)
    return dict(result, tool="solid " + args.operation, artifact=str(folder/"result.json"),
                model=str(folder/"model.step"))


def main(argv):
    from ..__main__ import Parser
    parser = Parser(prog="mechrunbook solid", allow_abbrev=False)
    _commands(parser)
    try:
        result = dispatch(parser.parse_args(argv))
    except (ValueError, OSError, RuntimeError, TypeError, ArithmeticError, LookupError) as exc:
        result = dict(tool="solid", status="ERROR", error=dict(type=type(exc).__name__, message=str(exc)))
    print(json.dumps(result, allow_nan=False))
    return 2 if result["status"] == "ERROR" else 0
