"""Discovery stays independent of the optional geometry kernel."""
from .. import artifacts
from .bundle import build, header, verify


def register(commands):
    group = commands.add_parser("shapeops", allow_abbrev=False,
                                help="construct, exchange and inspect multi-body solids")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    make = ops.add_parser("build", allow_abbrev=False)
    make.add_argument("source")
    make.add_argument("--out", required=True)
    check = ops.add_parser("verify", allow_abbrev=False)
    check.add_argument("folder")
    check.add_argument("--expect-sha256", required=True)


def tools():
    return dict(header("tools"), status="OK", api="mechrunbook.shapeops",
                commands=["build INPUT --out NEW", "verify DIR --expect-sha256 MANIFEST_HASH"],
                guide="examples/shapeops/README.md", example="examples/shapeops/duct.json",
                counterexample="examples/shapeops/thin.json",
                examples={name: f"examples/shapeops/{name}.json"
                          for name in ("duct", "thin", "rail", "partition", "overlap")},
                required=["schema", "units", "revision", "features", "outputs", "checks"],
                optional=["parameters"], dependency="cadquery-ocp-novtk 8 for build and verify",
                features=["box", "cylinder", "extrude", "revolve", "fillet", "transform",
                          "split", "derive", "loft", "sweep", "cut", "fuse", "common"],
                checks=["thickness", "surface", "clearance", "overlap", "turn"],
                automatic=["topology", "volume", "STEP readback", "output pair overlap"],
                exit_codes={"0": "computed", "1": "check failed", "2": "invalid request or evidence",
                            "3": "inconclusive measurement"})


def dispatch(args):
    if args.operation == "tools":
        return tools()
    if args.operation == "verify":
        return verify(args.folder, expect_sha256=args.expect_sha256)
    try:
        request = artifacts.read_request(args.source)
    except RecursionError as exc:
        raise ValueError("excessive request nesting") from exc
    return build(request, out=args.out)
