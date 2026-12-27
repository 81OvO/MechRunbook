"""Command-line entry points. Discovery does not load the geometry kernel."""
from .bundle import base, build, read, verify


def register(commands):
    parser = commands.add_parser("fabrication", allow_abbrev=False,
                                 help="build and check folded sheets or welded frames")
    ops = parser.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    make = ops.add_parser("build", allow_abbrev=False)
    make.add_argument("source")
    make.add_argument("--out", required=True)
    check = ops.add_parser("verify", allow_abbrev=False)
    check.add_argument("source")
    check.add_argument("--expect-sha256", required=True)


def dispatch(args):
    if args.operation == "tools":
        return dict(base("tools"), status="OK", api="mechrunbook.fabrication",
                    guide="examples/fabrication/README.md",
                    commands=["build INPUT --out NEW_DIR", "verify DIR --expect-sha256 MANIFEST_HASH"],
                    example="examples/fabrication/guard.json",
                    counterexample="examples/fabrication/collision.json",
                    examples={k: "examples/fabrication/"+k+".json"
                              for k in ("guard", "frame", "collision", "overlap")},
                    scope="Parallel bends and straight hollow members with triangular fillet welds",
                    dependency="Optional cadquery-ocp-novtk 8 for build and verify")
    if args.operation == "verify":
        return verify(args.source, expect_sha256=args.expect_sha256)
    return build(read(args.source), out=args.out)
