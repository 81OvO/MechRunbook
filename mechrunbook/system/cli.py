"""Offline system screening and pinned replay."""
from ..agent.cli import _read
from . import review


def register(commands):
    group = commands.add_parser("system", allow_abbrev=False, help="review modular machine designs")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    cmd = ops.add_parser("review", allow_abbrev=False, help="check interfaces, timing and service space")
    cmd.add_argument("source", help="one JSON file or - for stdin")
    cmd.add_argument("--expect-sha256", help="previously retained review digest")


def dispatch(args):
    info = dict(schema=1, tool="system "+args.operation, native_status="NOT_RUN", engineering_release=False)
    if args.operation == "tools":
        return dict(info, status="OK", commands=["review INPUT [--expect-sha256 HEX]"],
                    api=["mechrunbook.system.review"], guide="examples/system/README.md",
                    example="examples/system/review.json", scope="Single substitutions and axial service sweeps",
                    exit_codes={"0":"tools", "1":"failed checks", "2":"invalid input or pin", "3":"model only"})
    return {**info, **review(_read(args.source), expect_sha256=args.expect_sha256)}
