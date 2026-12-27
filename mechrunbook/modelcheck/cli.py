"""Command registration. Discover the tool without loading Open CASCADE."""
from pathlib import Path

from .bundle import build, measure, read, tools, verify


def register(commands):
    group = commands.add_parser("modelcheck", allow_abbrev=False, help="audit machine solids and revisions")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    for op in ("measure", "build", "verify"):
        cmd = ops.add_parser(op, allow_abbrev=False)
        cmd.add_argument("source")
        if op == "build":
            cmd.add_argument("--out", required=True)
        else:
            cmd.add_argument("--expect-sha256", required=op == "verify")


def dispatch(args):
    if args.operation == "tools":
        return tools()
    if args.operation == "measure":
        return measure(args.source, expect_sha256=args.expect_sha256)
    if args.operation == "verify":
        return verify(args.source, expect_sha256=args.expect_sha256)
    return build(read(args.source), base_dir=Path(args.source).parent, out=args.out)
