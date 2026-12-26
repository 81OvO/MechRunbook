"""Manufacturing-route review commands. Machine output is deliberately out of scope."""
from pathlib import Path

from .. import __version__
from .bundle import build, read, verify
from .engine import METHODS


def register(commands):
    group=commands.add_parser("process",allow_abbrev=False,help="audit manufacturing and service access")
    ops=group.add_subparsers(dest="operation",required=True)
    ops.add_parser("tools",allow_abbrev=False)
    run=ops.add_parser("review",allow_abbrev=False)
    run.add_argument("source")
    run.add_argument("--out")
    verify_op=ops.add_parser("verify",allow_abbrev=False)
    verify_op.add_argument("source")
    verify_op.add_argument("--expect-sha256")


def dispatch(args):
    op=args.operation
    meta=dict(tool="process "+op,schema=1,version=__version__,native_status="NOT_RUN",
              engineering_release=False,manufacturing_release=False,safety_release=False)
    if op=="tools":
        return dict(meta,status="OK",commands=["review INPUT [--out NEW_DIR]",
                    "verify DIR [--expect-sha256 HEX]"],operations=sorted(METHODS),
                    dependency="OCP",api="mechrunbook.process",guide="examples/process/README.md",
                    examples=["examples/process/blocked.json","examples/process/revised.json"],
                    scope="Nominal solids, zero pose, scoped checks under declared capabilities.",
                    exit_codes={"0":"scoped check or tools","1":"failed checks",
                                "2":"invalid input or evidence","3":"unverified requirements or geometry"})
    if op=="review":
        request=read(args.source)
        result=build(request,out=args.out)
        if args.out is None:
            return dict(meta,**result)
        root=Path(args.out)
    else:
        root=Path(args.source)
        result=verify(root,expect_sha256=args.expect_sha256)
        meta["verified"]=True
    return dict(meta,status=result["status"],revision=result["revision"],issues=result["issues"],
                manifest_sha256=result["manifest_sha256"],model_sha256=result["model_sha256"],
                requirements_sha256=result["requirements_sha256"],factory_status=result["factory_status"],
                artifact=str(root/"result.json"),route=str(root/"route.csv"))

