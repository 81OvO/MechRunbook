"""MechRunbook entry point for neutral geometry takeover."""
from pathlib import Path

from .. import artifacts
from . import build, scan, tools, verify


def register(commands):
    group = commands.add_parser("remodel", allow_abbrev=False, help="inspect and edit STEP solids")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    for op in ("scan", "build", "verify"):
        cmd = ops.add_parser(op, allow_abbrev=False)
        cmd.add_argument("source")
        if op == "build":
            cmd.add_argument("--out", required=True)
        if op == "verify":
            cmd.add_argument("--expect-sha256", required=True)


def dispatch(args):
    if args.operation == "tools":
        return tools()
    if args.operation == "scan":
        return scan(args.source)
    if args.operation == "build":
        base = Path.cwd() if args.source == "-" else Path(args.source).parent
        return build(artifacts.read_request(args.source), out=args.out, base_dir=base)
    return verify(args.source, expect_sha256=args.expect_sha256)
