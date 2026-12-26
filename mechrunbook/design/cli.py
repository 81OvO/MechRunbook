"""Combined design bundle commands."""
from pathlib import Path

from .. import __version__
from .engine import read, run, verify
from ..machine.reviews import GROUPS


def register(commands):
    group = commands.add_parser("design", allow_abbrev=False, help="integrated machine review")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    for name in ("run", "verify"):
        job = ops.add_parser(name, allow_abbrev=False)
        job.add_argument("source")
        job.add_argument("--expect-sha256")
        if name == "run":
            job.add_argument("--previous")
            job.add_argument("--out", required=True)


def dispatch(args):
    op = args.operation
    base = dict(schema=1, tool="design "+op, version=__version__, engineering_release=False,
                native_status="NOT_RUN", continuous_check=False)
    if op == "tools":
        return dict(base, status="OK", commands=["run INPUT --out NEW_DIR [--previous DIR [--expect-sha256 HEX]]",
                    "verify DIR [--expect-sha256 HEX]"], reviews=list(GROUPS),
                    continuous_reviews=["path", "domain", "install"], assembly_continuous_check=False,
                    integrated_guide="examples/machine/integrated.md",
                    integrated_example="examples/machine/integrated-design.json",
                    api="mechrunbook.design", dependency="OCP", guide="examples/design/README.md",
                    example="examples/design/review.json")
    if op == "verify":
        result = verify(args.source, expect_sha256=args.expect_sha256)
        folder = Path(args.source)
    else:
        result = run(read(args.source), out=args.out, previous=args.previous, expect_sha256=args.expect_sha256)
        folder = Path(args.out)
    return {**base, **result, "artifact": str(folder/"result.json")}
