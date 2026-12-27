"""MechRunbook discovery and commands for the offline gearbox workflow."""
from .. import __version__
from ..bridge.bundle import read
from . import build, layout, verify


def register(commands):
    group = commands.add_parser("gearbox", allow_abbrev=False, help="size and build a two-stage helical reducer")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    for operation in ("layout", "build", "verify"):
        cmd = ops.add_parser(operation, allow_abbrev=False)
        cmd.add_argument("source")
        if operation == "build":
            cmd.add_argument("--out", required=True)
        elif operation == "verify":
            cmd.add_argument("--expect-sha256", required=True)


def dispatch(args):
    op = args.operation
    if op == "tools":
        return dict(tool="gearbox tools", schema=1, version=__version__, status="OK",
            api="mechrunbook.gearbox", guide="examples/gearbox/README.md",
            commands=["layout INPUT", "build INPUT --out NEW", "verify DIR --expect-sha256 MANIFEST_HASH"],
            example="examples/gearbox/reducer.json", counterexample="examples/gearbox/short-shim.json",
            optional_dependency="OCCT via OCP 8 for build and verify", units="mm", angle_unit="deg",
            native_status="NOT_RUN", engineering_release=False, manufacturing_release=False,
            safety_release=False, scope="Offline nominal sizing, static B-rep checks and STEP replay")
    if op == "verify":
        return dict(verify(args.source, expect_sha256=args.expect_sha256), tool="gearbox verify")
    req = read(args.source)
    return layout(req) if op == "layout" else build(req, out=args.out)
