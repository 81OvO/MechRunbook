"""The request selects dimensions and constraints. Operations are explicit."""
from ..agent.cli import _read
from . import fivebar


def register(commands):
    group = commands.add_parser("synthesis", allow_abbrev=False, help="synthesize planar mechanisms")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False, help="list synthesis tools and examples")
    command = ops.add_parser("fivebar", allow_abbrev=False, help="synthesize a symmetric two-input five-bar")
    command.add_argument("source", help="input JSON file or - for stdin")


def dispatch(args):
    info = dict(schema=1, tool="synthesis "+args.operation, native_status="NOT_RUN", engineering_release=False)
    if args.operation == "tools":
        return dict(info, status="OK", commands=["fivebar INPUT"], api=["mechrunbook.synthesis.fivebar"],
                    guide="examples/synthesis/README.md", examples={"fivebar":"examples/synthesis/fivebar.json"},
                    scope="Symmetric planar five-bar, straight strokes with quintic timing and two external gear pairs",
                    exit_codes={"0":"pass or tools", "1":"no feasible design", "2":"invalid input",
                                "3":"insufficient evidence or unresolved limits"})
    return {**info, **fivebar(_read(args.source))}
