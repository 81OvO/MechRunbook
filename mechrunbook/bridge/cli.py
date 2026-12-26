"""Offline review only. No CAD automation is imported here."""
from .. import __version__
from .bundle import build, read, verify


def register(commands):
    group = commands.add_parser("bridge", allow_abbrev=False, help="check a guided ram, plate edit and annular seat")
    options = group.add_subparsers(dest="operation",required=True)
    options.add_parser("tools",allow_abbrev=False)
    for name in ("build","verify","inspect","transfer"):
        cmd = options.add_parser(name,allow_abbrev=False)
        cmd.add_argument("source")
        if name=="transfer":
            cmd.add_argument("--station",required=True)
            cmd.add_argument("--settings",required=True)
            cmd.add_argument("--condition",choices=("nominal","trip"),default="nominal")
        elif name=="build":
            cmd.add_argument("--out")
        else:
            cmd.add_argument("--expect-sha256",required=True)
        if name=="inspect":
            cmd.add_argument("--record",required=True)


def dispatch(args):
    op = args.operation
    info = dict(tool="bridge "+op, schema=1, version=__version__, native_status="NOT_RUN",
                manual_drag_verified=False, safety_release=False)
    if op=="tools":
        return dict(info, status="OK", api="mechrunbook.bridge", guide="examples/bridge/README.md",
                    commands=["build INPUT [--out DIR]", "verify DIR --expect-sha256 MANIFEST_HASH",
                              "inspect INPUT --record RESULTS --expect-sha256 RECORD_HASH",
                              "transfer INPUT --station LINE --settings SETTINGS [--condition nominal|trip]"],
                    example="examples/bridge/fixture.json", counterexample="examples/bridge/short.json")
    if op=="build":
        result=build(read(args.source),out=args.out)
    elif op=="transfer":
        from .transfer import transfer
        result=transfer(read(args.source),read(args.station),read(args.settings),condition=args.condition)
    elif op=="verify":
        result=verify(args.source,expect_sha256=args.expect_sha256)
    else:
        from .observations import inspect
        result=inspect(read(args.source),args.record,expect_sha256=args.expect_sha256)
    return dict(info,**result)
