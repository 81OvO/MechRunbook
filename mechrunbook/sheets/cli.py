"""Offline drawing-set interface."""
from pathlib import Path

from .. import __version__
from ..machine.graph import encode
from .bundle import build, read, verify
from .spec import inspect


def register(commands):
    group = commands.add_parser("sheets", allow_abbrev=False, help="generate and audit a drawing set")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools",allow_abbrev=False)
    for name in ("inspect","build","verify"):
        job = ops.add_parser(name,allow_abbrev=False)
        job.add_argument("source")
        if name == "verify":
            job.add_argument("--expect-sha256")
        else:
            job.add_argument("--out",required=True)


def dispatch(args):
    op = args.operation
    meta = dict(tool="sheets "+op,schema=1,version=__version__,native_status="NOT_RUN",
                engineering_release=False,manufacturing_release=False)
    if op == "tools":
        return dict(meta,status="OK",commands=["inspect MODEL --out NEW_REQUEST.json",
                    "build INPUT --out NEW_DIR","verify DIR [--expect-sha256 HEX]"],
                    dependency="OCP",api="mechrunbook.sheets",guide="examples/sheets/README.md",
                    example="examples/sheets/bracket.json",scope="Axis-aligned planar and cylindrical references",
                    exit_codes={"0":"scoped check, draft or tools","1":"failed sheet checks",
                                "2":"invalid input or evidence","3":"unresolved coverage or intent"})
    if op == "inspect":
        data = inspect(read(args.source))
        with Path(args.out).open("xb") as stream:
            stream.write(encode(data))
        return dict(meta,status="DRAFT",model_sha256=data["model_sha256"],artifact=str(args.out))
    if op == "build":
        root = Path(args.out)
        result = build(read(args.source),out=root)
    else:
        root = Path(args.source)
        result = verify(root,expect_sha256=args.expect_sha256)
        meta["verified"] = True
    return dict(meta,status=result["status"],issues=result["issues"],revision=result["revision"],
                manifest_sha256=result["manifest_sha256"],model_sha256=result["model_sha256"],
                artifact=str(root/"result.json"),assembly=str(root/"assembly.svg"))

