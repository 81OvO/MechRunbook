"""Planar inverse dynamics with no native solver dependency."""
from . import fivebar
from .inputs import read


def register(commands):
    group = commands.add_parser("dynamics", allow_abbrev=False, help="check motion, loads and obstacles")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False, help="list dynamics tools")
    cmd = ops.add_parser("fivebar", allow_abbrev=False, help="check a five-bar with a tapered probe")
    cmd.add_argument("source", help="input JSON file or - for stdin")


def dispatch(args):
    info = dict(schema=1, tool="dynamics "+args.operation, native_status="NOT_RUN", engineering_release=False)
    if args.operation == "tools":
        return dict(info, status="OK", commands=["fivebar INPUT"], api=["mechrunbook.dynamics.fivebar"],
                    guide="examples/dynamics/README.md", examples={"fivebar":"examples/dynamics/fivebar.json"},
                    scope="Horizontal five-bar, prescribed pulse, continuous disk obstacles and static probe FEA",
                    exit_codes={"0":"pass or tools", "1":"failed screen", "2":"invalid input",
                                "3":"insufficient evidence or unresolved limits"})
    return {**info, **fivebar(read(args.source))}
