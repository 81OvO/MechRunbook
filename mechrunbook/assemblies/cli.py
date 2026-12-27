"""CLI for static assembly variants."""

from . import build, tools, verify


def register(commands):
    group = commands.add_parser("assemblies", allow_abbrev=False,
                                help="design, revise and inspect a hierarchical assembly")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    make = ops.add_parser("build", allow_abbrev=False)
    make.add_argument("source")
    make.add_argument("--out", required=True)
    check = ops.add_parser("verify", allow_abbrev=False)
    check.add_argument("source")
    check.add_argument("--expect-sha256", required=True)


def dispatch(args):
    if args.operation == "tools":
        return tools()
    if args.operation == "verify":
        return verify(args.source, expect_sha256=args.expect_sha256)
    from ..agent.cli import _read
    return build(_read(args.source), out=args.out)
