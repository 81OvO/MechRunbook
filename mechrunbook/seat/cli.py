"""Host-free design of a bolted seat."""
from .. import __version__
from ..bridge.bundle import read
from . import audit, build, inspect, link, verify


def register(commands):
    group = commands.add_parser("seat", allow_abbrev=False, help="design and audit a bolted support assembly")
    ops = group.add_subparsers(dest="operation",required=True)
    ops.add_parser("tools",allow_abbrev=False)
    for op in ("build","verify","audit","inspect","link"):
        cmd = ops.add_parser(op,allow_abbrev=False)
        cmd.add_argument("source")
        if op=="build":
            cmd.add_argument("--out")
        if op=="verify":
            cmd.add_argument("--expect-sha256",required=True)
        if op=="audit":
            cmd.add_argument("--drawing",required=True)
        if op=="link":
            cmd.add_argument("--line",required=True)
            cmd.add_argument("--settings",required=True)
            cmd.add_argument("--condition",choices=("rated","trip"),default="rated")


def dispatch(args):
    op = args.operation
    report = dict(tool="seat "+op, schema=1, version=__version__, native_status="NOT_RUN",
                  engineering_release=False, safety_release=False)
    if op=="tools":
        return dict(report,status="OK",api="mechrunbook.seat",guide="examples/seat/README.md",
                    commands=["build INPUT [--out NEW]", "verify DIR --expect-sha256 MANIFEST_HASH",
                              "audit INPUT --drawing RECORD","inspect PAPER",
                              "link INPUT --line LINE --settings SETTINGS [--condition rated|trip]"],
                    example="examples/seat/plate.json",counterexample="examples/seat/shallow.json")
    if op=="verify":
        result=verify(args.source,expect_sha256=args.expect_sha256)
    else:
        request = read(args.source)
        if op=="build":
            result=build(request,out=args.out)
        elif op=="audit":
            result=audit(request,read(args.drawing))
        elif op=="inspect":
            result=inspect(request)
        elif op=="link":
            result=link(request,read(args.line),read(args.settings),condition=args.condition)
    report.update(result)
    return report
