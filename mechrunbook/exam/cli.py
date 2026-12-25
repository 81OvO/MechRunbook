"""Offline metadata audit. Only the ledger itself is read."""
import json

from .. import __version__
from ..blind.records import read
from .engine import SOURCES, audit


def tools():
    return dict(schema=1, version=__version__, tool="exam tools", status="OK",
                commands=["audit INPUT"], api="mechrunbook.exam.audit",
                pins=["--expect-freeze-sha256", "--expect-draw-sha256", "--expect-sha256"],
                guide="examples/exam/README.md", example="examples/exam/record.json",
                sources=list(SOURCES), scoring="first_attempt", files_checked=False,
                native_status="NOT_RUN", engineering_release=False, safety_release=False,
                exit_codes={"0":"tools", "1":"rule violation", "2":"input error", "3":"record only"})


def _commands(group):
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    task = ops.add_parser("audit", allow_abbrev=False)
    task.add_argument("source", help="score ledger JSON or - for stdin")
    task.add_argument("--expect-freeze-sha256", help="independently retained freeze digest")
    task.add_argument("--expect-draw-sha256", help="independently retained draw digest")
    task.add_argument("--expect-sha256", help="independently retained ledger digest")


def register(commands):
    _commands(commands.add_parser("exam", allow_abbrev=False, help="audit a frozen score ledger"))


def dispatch(args):
    if args.operation == "tools":
        return tools()
    return dict(audit(read(args.source), expect_sha256=args.expect_sha256,
                      expect_freeze_sha256=args.expect_freeze_sha256,
                      expect_draw_sha256=args.expect_draw_sha256), tool="exam audit")


def main(argv):
    from ..__main__ import Parser
    parser = Parser(prog="mechrunbook exam", allow_abbrev=False)
    _commands(parser)
    try:
        result = dispatch(parser.parse_args(argv))
    except (ValueError, OSError, RuntimeError, TypeError, ArithmeticError, LookupError) as exc:
        result = dict(tool="exam", status="ERROR", error=dict(type=type(exc).__name__, message=str(exc)))
    print(json.dumps(result, allow_nan=False))
    return {"FAIL":1, "ERROR":2, "UNVERIFIED":3}.get(result["status"], 0)
