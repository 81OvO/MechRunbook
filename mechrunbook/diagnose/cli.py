"""Offline counterfactual diagnosis and optional geometry replay."""
from . import rebuild, search, verify
from .inputs import read


def register(commands):
    group = commands.add_parser("diagnose", allow_abbrev=False, help="diagnose, revise and recheck a machine")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    for name in ("search", "rebuild", "verify"):
        cmd = ops.add_parser(name, allow_abbrev=False)
        cmd.add_argument("source", help="study JSON file, - for stdin, or directory for verify")
        if name != "search":
            cmd.add_argument("--expect-sha256", required=True)
        if name == "rebuild":
            cmd.add_argument("--out", required=True)


def dispatch(args):
    base = dict(schema=1, tool="diagnose "+args.operation, native_status="NOT_RUN", engineering_release=False)
    if args.operation == "tools":
        return dict(base, status="OK", commands=["search INPUT", "rebuild INPUT --expect-sha256 SEARCH --out DIR",
                    "verify DIR --expect-sha256 MANIFEST"], api="mechrunbook.diagnose",
                    guide="examples/diagnose/README.md", example="examples/diagnose/study.json",
                    dependency="OCP for rebuild and verify only",
                    exit_codes={"0":"tools or baseline passes", "1":"unresolved", "2":"invalid",
                                "3":"conditional model repair"})
    if args.operation == "verify":
        return dict(base, **verify(args.source, expect_sha256=args.expect_sha256))
    request = read(args.source)
    if args.operation == "rebuild":
        return dict(base, **rebuild(request, expect_sha256=args.expect_sha256, out=args.out))
    return dict(base, **search(request))
