"""Shop drawing CLI. Optional geometry bindings are not needed for discovery."""
from pathlib import Path

from .. import artifacts
from .bundle import audit, build, header, survey, verify


def register(commands):
    group=commands.add_parser("shopprints",allow_abbrev=False,help="plot and audit STEP drawings and BOM")
    ops=group.add_subparsers(dest="operation",required=True)
    ops.add_parser("tools",allow_abbrev=False)
    for name in ("survey","build","audit","verify"):
        cmd=ops.add_parser(name,allow_abbrev=False)
        cmd.add_argument("source")
        if name in ("build","audit"):
            cmd.add_argument("--out",required=name=="build")
        if name=="audit":
            cmd.add_argument("--drawing",required=True)
        if name=="verify":
            cmd.add_argument("--expect-sha256",required=True)


def dispatch(args):
    op=args.operation
    if op=="tools":
        return dict(header(op),status="OK",api="mechrunbook.shopprints",guide="examples/shopprints/README.md",
                    commands=["survey STEP","build INPUT --out NEW","audit INPUT --drawing SVG [--out NEW]",
                              "verify DIR --expect-sha256 MANIFEST_SHA256"],
                    example="examples/shopprints/guide.json",counterexample="examples/shopprints/conflict.json",
                    slot_example="examples/shopprints/slot.json",slot_counterexample="examples/shopprints/two-holes.json",
                    artifacts=["sheet.svg","sheet.dxf","bom.csv","result.json","manifest.json"],
                    scope="Local OCCT STEP projection, sections and supplied drawing requirements. Review only.")
    if op=="survey":
        return survey(args.source)
    if op=="verify":
        return verify(args.source,expect_sha256=args.expect_sha256)
    req=artifacts.read_request(args.source)
    base=Path(args.source).parent
    if op=="audit":
        return audit(req,args.drawing,out=args.out,base_dir=base)
    return build(req,out=args.out,base_dir=base)

