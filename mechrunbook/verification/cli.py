"""Stateless offline CLI. Inputs never select a program or output path."""
from . import bearings, clearance, solve, span, sweep
from ..agent.cli import _read


def _commands(ops):
    ops.add_parser("tools", allow_abbrev=False, help="describe offline checks")
    for name, desc in (("bearings", "screen a radial bearing pair against shaft reactions"),
                       ("span", "trace rotating shaft reactions to compression posts"),
                       ("run", "screen smooth round shafts"), ("sweep", "check all moving disk pairs"),
                       ("clearance", "check both axial stops with independent gap budgets")):
        command = ops.add_parser(name, allow_abbrev=False, help=desc)
        command.add_argument("source", help="input JSON file or - for stdin")


def register(commands):
    group = commands.add_parser("verification", allow_abbrev=False, help="shaft, disk and axial stop checks")
    _commands(group.add_subparsers(dest="operation", required=True))


def dispatch(args):
    op = args.operation
    info = dict(schema=1, tool="verification "+op, native_status="NOT_RUN", engineering_release=False)
    if op == "tools":
        return dict(info, status="OK", commands=["bearings INPUT", "span INPUT", "run INPUT", "sweep INPUT", "clearance INPUT"],
                    api=["mechrunbook.verification."+name for name in ("bearings", "span", "solve", "sweep", "clearance")],
                    scope="Radial bearing pairs, rotating span and posts, smooth round shaft with counted load blocks, linear planar disk paths and axial stops",
                    guide="examples/verification/README.md",
                    span_guide="examples/verification/span.md",
                    bearings_guide="examples/verification/bearings.md",
                    clearance_guide="examples/verification/clearance.md",
                    examples={k:f"examples/verification/{k}.json" for k in
                              ("bearings", "span", "engineering", "course", "impossible", "crossing", "clearance", "clearance-missing")},
                    exit_codes={"0":"pass or tools", "1":"rejected or incomplete check", "2":"invalid input",
                                "3":"assumed basis or unsupported domain"})
    result = {"bearings":bearings, "span":span, "run":solve, "sweep":sweep, "clearance":clearance}[op](_read(args.source))
    return {**info, **result}
