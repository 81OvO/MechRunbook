"""Blind study record commands."""
from . import pin, review, verify
from .records import read


def register(commands):
    group = commands.add_parser("blind", allow_abbrev=False, help="audit an independent blind study")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    for op in ("pin", "review", "verify"):
        cmd = ops.add_parser(op, allow_abbrev=False)
        cmd.add_argument("source", help="JSON file or - for stdin")
        if op != "pin":
            cmd.add_argument("--expect-sha256", required=op=="verify", help="independently held draw digest")
        if op == "verify":
            cmd.add_argument("--root", required=True, help="local evidence root")


def dispatch(args):
    operation = args.operation
    info = dict(schema=1, tool="blind "+operation, native_status="NOT_RUN", engineering_release=False)
    if operation == "tools":
        return dict(info, status="OK", commands=["pin HEADER", "review INPUT [--expect-sha256 DRAW]",
                    "verify INPUT --expect-sha256 DRAW --root DIR"], api="mechrunbook.blind",
                    guide="examples/blind/README.md", dependency="OCP for verify only",
                    examples={"pin":"examples/blind/header.json","review":"examples/blind/record.json"},
                    exit_codes={"0":"tools or valid header","1":"discrepancy","2":"invalid input or draw pin",
                                "3":"consistent records, external review needed"})
    request = read(args.source)
    if operation == "pin":
        result = pin(request)
    elif operation == "review":
        result = review(request, expect_sha256=args.expect_sha256)
    else:
        result = verify(request, root=args.root, expect_sha256=args.expect_sha256)
    return {**info, **result}
