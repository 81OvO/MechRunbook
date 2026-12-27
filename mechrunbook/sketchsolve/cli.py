"""Host-free sketch solve, solid rebuild and deterministic replay."""
from ..agent.cli import _read
from . import build, solve, tools, verify


def register(commands):
    group = commands.add_parser("sketchsolve", allow_abbrev=False,
                                help="solve planar constraints and rebuild linked feature trees")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    for op in ("solve", "build", "verify"):
        parser = ops.add_parser(op, allow_abbrev=False)
        parser.add_argument("source")
        if op == "build":
            parser.add_argument("--out", required=True)
        if op == "verify":
            parser.add_argument("--expect-sha256", required=True)


def dispatch(args):
    if args.operation == "tools":
        return tools()
    if args.operation == "verify":
        return verify(args.source, expect_sha256=args.expect_sha256)
    request = _read(args.source)
    if args.operation == "solve":
        return solve(request)
    return build(request, out=args.out)
