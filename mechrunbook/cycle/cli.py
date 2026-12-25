"""Offline event replay only. No equipment connection."""
import json

from .. import __version__
from ..agent.cli import _read
from .engine import run


def tools():
    return dict(schema=1, version=__version__, tool="cycle tools", status="OK",
                commands=["run INPUT"], api="mechrunbook.cycle.run",
                guide="examples/cycle/README.md", example="examples/cycle/line.json",
                events=["start", "move", "process", "signal", "end"],
                faults=["estop", "guard_open", "trip"],
                native_status="NOT_RUN", engineering_release=False, safety_release=False,
                exit_codes={"0":"tools", "1":"failed replay", "2":"input error", "3":"offline model only"})


def _commands(group):
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    task = ops.add_parser("run", allow_abbrev=False)
    task.add_argument("source", help="event replay JSON or - for stdin")


def register(commands):
    _commands(commands.add_parser("cycle", allow_abbrev=False, help="trace motion, stops and maintenance access"))


def dispatch(args):
    if args.operation == "tools":
        return tools()
    return dict(run(_read(args.source)), tool="cycle run")


def main(argv):
    from ..__main__ import Parser
    parser = Parser(prog="mechrunbook cycle", allow_abbrev=False)
    _commands(parser)
    try:
        result = dispatch(parser.parse_args(argv))
    except (ValueError, OSError, RuntimeError, TypeError, ArithmeticError, LookupError) as exc:
        result = dict(tool="cycle", status="ERROR", error=dict(type=type(exc).__name__, message=str(exc)))
    print(json.dumps(result, allow_nan=False))
    return {"FAIL":1, "ERROR":2, "UNVERIFIED":3}.get(result["status"], 0)
