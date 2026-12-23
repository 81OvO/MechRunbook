"""Command registration for standalone Adams tools."""
from ..artifacts import read_request
from ..sw.validation import local
from . import build, check, controls_check, probe, read, run, tools


def register(commands):
    group = commands.add_parser("adams", allow_abbrev=False, help="Adams kinematic tools",
                                description="Only run launches Adams Solver. See adams tools for JSON examples.")
    sub = group.add_subparsers(dest="operation", required=True)
    sub.add_parser("tools", help="show available actions and example inputs")
    sub.add_parser("probe", help="look for a supported local launcher, without starting Adams")
    for name, help_text in (("build", "generate a model for offline inspection"),
                            ("run", "generate and solve a new model with licensed Adams Solver")):
        parser = sub.add_parser(name, allow_abbrev=False, help=help_text, description=help_text)
        parser.add_argument("source", metavar="CASE", help="case JSON file or - for stdin")
        parser.add_argument("--out", required=True, metavar="NEW_DIR")
    reader = sub.add_parser("read", allow_abbrev=False, help="verify evidence of one completed run")
    reader.add_argument("folder", metavar="RUN_DIR")
    compare = sub.add_parser("check", allow_abbrev=False, help="check a saved Adams run against Python")
    compare.add_argument("folder", metavar="RUN_DIR")
    compare.add_argument("--tolerance", nargs=2, required=True, metavar=("VALUE","UNIT"))
    compare.add_argument("--out", help="optional new directory for pointwise differences")
    ports = sub.add_parser("controls-check", allow_abbrev=False, help="check AEI port mapping and optional MSG offline")
    ports.add_argument("model")
    ports.add_argument("config")
    ports.add_argument("--msg")
    return sub


def dispatch(args):
    if args.operation == "controls-check":
        return controls_check(args.model, args.config, msg=args.msg)
    if args.operation == "tools":
        return tools()
    if args.operation == "probe":
        return probe()
    if args.operation == "read":
        return read(args.folder)
    if args.operation == "check":
        return check(args.folder, args.tolerance, out=args.out)
    path = "-" if args.source == "-" else local(args.source)
    return {"build": build, "run": run}[args.operation](read_request(path), args.out)
