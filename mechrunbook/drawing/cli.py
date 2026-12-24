"""JSON entry points for review sheets."""
from .. import __version__
from ..agent.cli import _read
from .engine import render, verify


def register(commands):
    group = commands.add_parser("drawing", allow_abbrev=False, help="project and check an editable part")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    draw = ops.add_parser("render", allow_abbrev=False)
    draw.add_argument("source")
    draw.add_argument("--out", required=True)
    check = ops.add_parser("verify", allow_abbrev=False)
    check.add_argument("source")
    check.add_argument("--expect-sha256")


def dispatch(args):
    op = args.operation
    base = dict(schema=1, tool="drawing "+op, version=__version__, engineering_release=False,
                native_status="NOT_RUN")
    if op == "tools":
        return dict(base, status="OK", api="mechrunbook.drawing", dependency="OCP",
                    commands=["render INPUT --out NEW_DIR", "verify DIR [--expect-sha256 HEX]"],
                    guide="examples/drawing/README.md", units="mm", format="SVG")
    if op == "render":
        return {**base, **render(_read(args.source), args.out)}
    return {**base, **verify(args.source, expect_sha256=args.expect_sha256)}
