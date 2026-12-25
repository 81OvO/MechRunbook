"""CLI for reviewing planar assembly delivery records."""
from ..agent.cli import _read
from . import check


def register(commands):
    group = commands.add_parser("delivery", allow_abbrev=False, help="reconcile planar CAD delivery records")
    ops = group.add_subparsers(dest="operation",required=True)
    ops.add_parser("tools",allow_abbrev=False,help="list delivery tools")
    cmd = ops.add_parser("check",allow_abbrev=False,help="check assembly, edit, motion, drawing and BOM")
    cmd.add_argument("source",help="input JSON file or - for stdin")


def dispatch(args):
    info = dict(schema=1,tool="delivery "+args.operation,native_status="NOT_RUN",engineering_release=False)
    if args.operation == "tools":
        return dict(info,status="OK",commands=["check INPUT"],api=["mechrunbook.delivery.check"],
                    guide="examples/delivery/README.md",examples={"check":"examples/delivery/check.json"},
                    scope="Offline comparison of two declared sessions, no native or manual verification",
                    exit_codes={"0":"tools","1":"mismatch","2":"invalid request","3":"offline records"})
    return {**info,**check(_read(args.source))}
