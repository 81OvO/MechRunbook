"""One offline JSON response per catalog invocation."""
import json

from .. import __version__
from ..agent.cli import _read
from .engine import review
from .spec import SCHEMA, UNITS


def tools():
    return dict(schema=1, version=__version__, tool="catalog tools", status="OK",
                commands=["review INPUT"], api="mechrunbook.catalog.review",
                guide="examples/catalog/README.md", example="examples/catalog/cell.json",
                kinds={k:dict(interfaces=names, required=required, optional=optional)
                       for k, (names, required, optional) in SCHEMA.items()},
                supported_units={unit:list(choices) for unit, choices in UNITS.items()},
                max_combinations=2048, engineering_release=False, native_status="NOT_RUN",
                exit_codes={"0":"tools or PASS", "1":"FAIL", "2":"input error", "3":"UNVERIFIED"})


def _commands(group):
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    check = ops.add_parser("review", allow_abbrev=False)
    check.add_argument("source", help="catalog and requirements JSON or - for stdin")


def register(commands):
    _commands(commands.add_parser("catalog", allow_abbrev=False, help="review catalog drive and diverter candidates"))


def dispatch(args):
    if args.operation == "tools":
        return tools()
    return dict(review(_read(args.source)), tool="catalog review")


def main(argv):
    from ..__main__ import Parser
    parser = Parser(prog="mechrunbook catalog", allow_abbrev=False)
    _commands(parser)
    try:
        result = dispatch(parser.parse_args(argv))
    except (ValueError, OSError, RuntimeError, TypeError, ArithmeticError, LookupError) as exc:
        result = dict(tool="catalog", status="ERROR", error=dict(type=type(exc).__name__, message=str(exc)))
    print(json.dumps(result, allow_nan=False))
    return {"FAIL":1, "ERROR":2, "UNVERIFIED":3}.get(result["status"], 0)
