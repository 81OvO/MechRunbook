"""Offline impact model CLI registration and one JSON response."""
import json

from .. import __version__
from ..agent.cli import _read
from .engine import solve


def tools():
    return dict(schema=1, version=__version__, tool="impact tools", status="OK",
                commands=["solve INPUT"], api="mechrunbook.impact.solve",
                guide="examples/impact/README.md", example="examples/impact/stop.json",
                scope="guided mass, one cantilever strike and first release",
                native_status="NOT_RUN", engineering_release=False,
                exit_codes={"0":"tools or PASS", "1":"FAIL", "2":"invalid input", "3":"UNVERIFIED"})


def _commands(group):
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    run = ops.add_parser("solve", allow_abbrev=False)
    run.add_argument("source", help="impact JSON or - for stdin")


def register(commands):
    _commands(commands.add_parser("impact", allow_abbrev=False, help="contact dynamics and cyclic damage"))


def dispatch(args):
    if args.operation == "tools":
        return tools()
    return dict(solve(_read(args.source)), tool="impact solve")


def main(argv):
    from ..__main__ import Parser
    parser = Parser(prog="mechrunbook impact", allow_abbrev=False)
    _commands(parser)
    try:
        result = dispatch(parser.parse_args(argv))
    except (ValueError, OSError, RuntimeError, TypeError, ArithmeticError, LookupError) as exc:
        result = dict(tool="impact", status="ERROR", error=dict(type=type(exc).__name__, message=str(exc)))
    print(json.dumps(result, allow_nan=False))
    return {"FAIL":1, "ERROR":2, "UNVERIFIED":3}.get(result["status"], 0)
