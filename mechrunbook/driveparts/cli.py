"""Discover, dimension, exchange and replay a local drive component."""
from .. import __version__
from ..bridge.bundle import read
from .bundle import build, verify
from .model import KINDS, describe


def register(commands):
    group = commands.add_parser("driveparts", allow_abbrev=False, help="build and measure drive parts")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    for name in ("describe", "build", "verify"):
        op = ops.add_parser(name, allow_abbrev=False)
        op.add_argument("source")
        if name == "describe":
            op.add_argument("--detail", choices=("compact", "detailed"), required=True)
        elif name == "build":
            op.add_argument("--out", required=True)
        else:
            op.add_argument("--expect-sha256", required=True)


def dispatch(args):
    if args.operation == "tools":
        return dict(tool="driveparts tools", schema=1, status="OK", version=__version__,
                    api="mechrunbook.driveparts", guide="examples/driveparts/README.md",
                    commands=["describe SPEC --detail compact|detailed", "build INPUT --out NEW",
                              "verify DIR --expect-sha256 MANIFEST_HASH"], kinds=list(KINDS),
                    example="examples/driveparts/pinion.json", counterexample="examples/driveparts/thin.json",
                    units="mm", angle_unit="deg", native_status="NOT_RUN", engineering_release=False,
                    manufacturing_release=False, safety_release=False)
    if args.operation == "verify":
        return verify(args.source, expect_sha256=args.expect_sha256)
    request = read(args.source)
    if args.operation == "describe":
        return describe(request, detail=args.detail)
    return build(request, out=args.out)
