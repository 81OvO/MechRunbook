"""Discover and run an offline concept study."""
from ..agent.cli import _read
from . import explore


def register(commands):
    group = commands.add_parser("concept", allow_abbrev=False, help="generate and compare design alternatives")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False, help="list concept study tools")
    cmd = ops.add_parser("explore", allow_abbrev=False, help="enumerate and compare alternative structures")
    cmd.add_argument("source", help="one JSON file or - for stdin")


def dispatch(args):
    info = dict(schema=1, tool="concept "+args.operation, native_status="NOT_RUN", engineering_release=False)
    if args.operation == "tools":
        return dict(info, status="OK", commands=["explore INPUT"], api=["mechrunbook.concept.explore"],
                    guide="examples/concept/README.md",
                    examples={k:f"examples/concept/{k}.json" for k in ("course", "engineering")},
                    scope="Externally formulated principles, declared units and finite parameter domains",
                    exit_codes={"0":"tools", "1":"no feasible row", "2":"invalid input", "3":"conditional study"})
    return {**info, **explore(_read(args.source))}
