"""Offline graph execution, input-only revisions and independent replay."""
from pathlib import Path

from .. import __version__
from .bundle import read, run, verify
from .operations import OPERATIONS
from .reviews import GROUPS


def register(commands):
    group = commands.add_parser("machine", allow_abbrev=False, help="execute and replay engineering graphs")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    job = ops.add_parser("run", allow_abbrev=False)
    job.add_argument("source")
    job.add_argument("--previous")
    job.add_argument("--out")
    check = ops.add_parser("verify", allow_abbrev=False)
    check.add_argument("folder")
    for command in (job, check):
        command.add_argument("--expect-sha256")


def dispatch(args):
    op = args.operation
    base = dict(tool="machine "+op, schema=1, version=__version__, native_status="NOT_RUN", engineering_release=False)
    if op == "tools":
        return dict(base, status="OK", commands=["run INPUT [--out NEW_DIR] [--previous DIR [--expect-sha256 HEX]]",
                    "verify DIR [--expect-sha256 HEX]"], operations=sorted(OPERATIONS),
                    api=["mechrunbook.machine.run", "mechrunbook.machine.verify",
                         "mechrunbook.machine.model", "mechrunbook.machine.review_binding"],
                    guide="examples/machine/graph.md", example="examples/machine/graph.json",
                    integrated_guide="examples/machine/integrated.md",
                    integrated_example="examples/machine/integrated.json",
                    reviews=list(GROUPS), model_dependency="OCP",
                    sweep="legacy planar discs", sweep_review="continuous serial boxes or installation",
                    exit_codes={"0": "scoped pass or tools", "1": "failed or legacy incomplete",
                                "2": "invalid input, evidence or host error", "3": "unverified review"})
    if op == "verify":
        result = verify(args.folder, expect_sha256=args.expect_sha256)
        base["verified"] = True
        folder = args.folder
    else:
        result = run(read(args.source), previous=args.previous, out=args.out, expect_sha256=args.expect_sha256)
        folder = args.out
        if folder is None:
            return {**base, **result}
    fields = ("mode", "status", "issues", "checks", "recomputed", "reused", "manifest_sha256")
    summary = {k: result[k] for k in fields}
    if "reviews" in result:
        summary.update({k: result[k] for k in ("integration", "reviews", "continuous_reviews",
                                              "host_status", "safety_release") if k in result})
    return dict(base, **summary, artifact=str(Path(folder)/"results.json"))
