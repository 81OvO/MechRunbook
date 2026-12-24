"""Local engineering source inspection and replay."""
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _convert
from .engine import search, resolve, run, verify
from .library import KINDS, MAX_JSON, UNITS, parse


def register(commands):
    group = commands.add_parser("knowledge", allow_abbrev=False, help="local engineering sources and experience")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    for op in ("search", "resolve", "run", "verify", "experience"):
        job = ops.add_parser(op, allow_abbrev=False)
        job.add_argument("source")
        if op != "experience":
            job.add_argument("--library", required=True)
        if op == "verify":
            job.add_argument("--expect-sha256")
        if op == "run":
            job.add_argument("--out")


def dispatch(args):
    op = args.operation
    base = dict(schema=1, tool="knowledge "+op, version=__version__, engineering_release=False,
                native_status="NOT_RUN", online_checked=False)
    if op == "tools":
        return dict(base, status="OK", kinds=list(KINDS), units=sorted([*UNITS, "text"]),
                    commands=["search INPUT --library DIR", "resolve INPUT --library DIR",
                              "run INPUT --library DIR [--out NEW_DIR]", "experience INPUT",
                              "verify DIR --library DIR [--expect-sha256 HEX]"],
                    guide="examples/knowledge/README.md", api="mechrunbook.knowledge",
                    exit_codes={"0": "pass or tools", "1": "missing or failed", "2": "invalid input or evidence"})
    if op == "verify":
        result = verify(args.source, args.library, expect_sha256=args.expect_sha256)
        base.update(verified=True)
        folder = args.source
    else:
        req = parse(artifacts._read(args.source, MAX_JSON))
        if op == "experience":
            from .experience import experience
            return {**base, **experience(_convert(req), root=Path(args.source).parent)}
        if op != "run":
            return {**base, **{"resolve": resolve, "search": search}[op](req, args.library)}
        result = run(req, args.library, out=args.out)
        folder = args.out
    if folder is None:
        return {**base, **result}
    return dict(base, **{k: v for k, v in result.items() if k not in base and k != "machine"},
                artifact=str(Path(folder)/"result.json"))
