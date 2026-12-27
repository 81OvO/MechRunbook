"""Offline entry points. Never start or connect to a host."""
from ..agent.cli import _read
from .bundle import build, tools, verify


def register(commands):
    group = commands.add_parser("featuretree", allow_abbrev=False, help="build and replay a mechanical part")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    make = ops.add_parser("build", allow_abbrev=False)
    make.add_argument("source")
    make.add_argument("--out", required=True)
    check = ops.add_parser("verify", allow_abbrev=False)
    check.add_argument("directory")
    check.add_argument("--expect-sha256", required=True)


def dispatch(args):
    if args.operation == "tools":
        return tools()
    if args.operation == "build":
        return build(_read(args.source), out=args.out)
    return verify(args.directory, expect_sha256=args.expect_sha256)
