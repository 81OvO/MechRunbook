"""Normal command-line entry for assembly planning and verification."""
from pathlib import Path

from .. import __version__
from ..agent.cli import _read
from .engine import run, verify


def register(commands):
    group = commands.add_parser("assembly", allow_abbrev=False, help="solve and check multi-level assemblies")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    for name in ("run", "verify"):
        job = ops.add_parser(name, allow_abbrev=False)
        job.add_argument("source")
        if name == "verify":
            job.add_argument("--expect-sha256")
        else:
            job.add_argument("--out", required=True)


def dispatch(args):
    op = args.operation
    base = dict(schema=1, tool="assembly "+op, version=__version__, engineering_release=False,
                native_status="NOT_RUN", continuous_check=False)
    if op == "tools":
        return dict(base, status="OK", commands=["run INPUT --out DIR", "verify DIR [--expect-sha256 HEX]"],
                    api="mechrunbook.assembly", dependency="OCP", guide="examples/assembly/README.md",
                    example="examples/assembly/drive.json", units=["mm", "deg", "kg", "kg/m3"])
    if op == "verify":
        result = verify(args.source, expect_sha256=args.expect_sha256)
        base["verified"] = True
        folder = Path(args.source)
    else:
        result = run(_read(args.source), out=args.out)
        folder = Path(args.out)
    return dict(base, status=result["status"], issues=result["issues"], dof=result["motion"]["dof"],
                samples=len(result["motion"]["frames"]), order=result["collision"]["order"],
                mass_kg=result["mass_kg"], manifest_sha256=result["manifest_sha256"],
                artifact=str(folder/"result.json"))
