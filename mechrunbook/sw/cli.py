"""CLI registration kept apart from the importable offline API."""

from pathlib import Path

from ..artifacts import _read, decode
from . import motion_plan, motion_pair, drag_check, JOBS, manifest, prepare, probe, screen, tools
from .package import INDEX_LIMIT, package_check, package_index
from .validation import local, require
from .environment import APP_HELP
from . import live_compare as compare_runs
from . import planner_tools, readback_tools, live_tools
from . import joint_tools, train_tools, cycle_tools, compose_tools, pick_tools, diagnose_tools, edit_tools, mates, mate_host, native, linkage_plan, linkage_pose, linkage_view, linkage_check


def register(commands):
    group = commands.add_parser("sw", allow_abbrev=False,
        help="SolidWorks preparation, checks and controlled execution with approval",
        description="Only execute and mate-execute can start CAD. Both require explicit approval and an exclusive controlled session. Live can contact an opted-in session.")
    sub = group.add_subparsers(dest="operation", required=True)
    live_tools.register(sub)
    native.register(sub)
    compare_runs.register(sub)
    mates.register(sub)
    mate_host.register(sub)
    edit_tools.register(sub)
    diagnose_tools.register(sub)
    pick_tools.register(sub)
    compose_tools.register(sub)
    joint_tools.register(sub)
    planner_tools.register(sub)
    readback_tools.register(sub)
    train_tools.register(sub)
    cycle_tools.register(sub)
    for key,help_text in (
            ("linkage-plan","Plan a movable full-turn slider crank or upper four-bar"),
            ("linkage-pose","Solve body poses and joint positions at one crank phase"),
            ("linkage-view","Export an independent offline interactive kinematic preview"),
            ("linkage-check","Review bidirectional full-turn poses, joint closure and relocated reopen")):
        mp = sub.add_parser(key,allow_abbrev=False,help=help_text,description=help_text+". See examples/sw/linkage.")
        mp.add_argument("source",help="mechanism request JSON file or '-'")
        if key=="linkage-check":
            mp.add_argument("--trace",required=True,help="two-session pose evidence file")
        elif key=="linkage-pose":
            mp.add_argument("--phase",required=True,type=float,help="crank angle in degrees")
        else:
            mp.add_argument("--out",required=key=="linkage-view",help="new local directory")
    for key,help_text,flag in (
            ("motion-plan","Generate movable joint and travel specifications without CAD",None),
            ("motion-pair","Compare two raw pose sets against the linkage, no hand-drag claim","--frames"),
            ("drag-check","Check release, rebuild, bidirectional motion and relocated reopen","--trace")):
        mp = sub.add_parser(key,allow_abbrev=False,help=help_text,description=help_text+". See examples/sw/motion.")
        mp.add_argument("source",help="original design request JSON or '-'")
        if flag:
            mp.add_argument(flag,required=True,help="recorded evidence JSON path (local)")
        else:
            mp.add_argument("--out",help="fresh directory for a standalone plan")
    sub.add_parser("tools", help="show operations and input examples as JSON")
    env = sub.add_parser("probe", allow_abbrev=False, help="read file version metadata only")
    source = env.add_mutually_exclusive_group()
    source.add_argument("--home", help="inspect only this installation directory")
    source.add_argument("--app", help=APP_HELP)
    for name in ("package-index", "package-check"):
        parser = sub.add_parser(name, allow_abbrev=False,
                                help="check declared nested assembly and drawing files offline")
        parser.add_argument("source", help="graph JSON for indexing, index JSON for checking, or '-'")
        parser.add_argument("--folder", required=True, help="trusted local CAD package directory")
        if name == "package-index":
            parser.add_argument("--out", required=True, help="new index JSON file")
    files = sub.add_parser("manifest", allow_abbrev=False, help="hash a named set and print a sample request")
    files.add_argument("folder", help="local folder containing all named files")
    files.add_argument("--entry", required=True, help="top-level .SLDASM file name")
    files.add_argument("--part", required=True, action="append", help="one .SLDPRT name, repeat for each part")
    for name in (*JOBS, "screen"):
        help_text = {
            "part": "calculate a drilled plate and export a DXF profile",
            "inspect": "prepare an assembly copy for inventory",
            "drive": "prepare ordered values of a numeric global variable",
            "rebuild": "prepare a copy for a forced rebuild",
            "interference": "prepare a static or multi-position interference check",
            "screen": "test axis-aligned boxes only, treating contact as permitted",
        }[name]
        parser = sub.add_parser(name, allow_abbrev=False, help=help_text,
                                description=help_text + ". Offline only. See sw tools for JSON formats.")
        parser.add_argument("source", help="request JSON file or '-' for stdin")
        if name != "screen":
            parser.add_argument("--out", required=True, help="fresh directory for job.json and inputs")


def dispatch(args):
    op = args.operation
    if op in live_tools.COMMANDS:
        return live_tools.dispatch(args)
    if op == "live-compare":
        return compare_runs.compare_live(args.pair)
    if op in planner_tools.COMMANDS:
        return planner_tools.dispatch(args)
    if op in readback_tools.COMMANDS:
        return readback_tools.dispatch(args)
    if op in joint_tools.COMMANDS:
        return joint_tools.dispatch(args)
    if op in train_tools.COMMANDS:
        return train_tools.dispatch(args)
    if op in cycle_tools.COMMANDS:
        return cycle_tools.dispatch(args)
    if op in compose_tools.COMMANDS:
        return compose_tools.dispatch(args)
    if op in pick_tools.COMMANDS:
        return pick_tools.dispatch(args)
    if op in diagnose_tools.COMMANDS:
        return diagnose_tools.dispatch(args)
    if op in edit_tools.COMMANDS:
        return edit_tools.dispatch(args)
    if op in mates.COMMANDS:
        return mates.dispatch(args)
    if op in mate_host.COMMANDS:
        return mate_host.dispatch(args)
    if op in ("validate", "execute", "audit", "isolation-test"):
        return native.dispatch(args)
    if op == "tools":
        return tools()
    if op == "probe":
        if args.app is not None:
            require(Path(args.app).name.casefold()=="sldworks.exe", "expected path to SLDWORKS.exe")
            return probe(args.app)
        return probe(args.home)
    if op == "manifest":
        return manifest(args.folder, args.entry, args.part)
    base = Path.cwd()
    if args.source != "-":
        path = local(args.source)
        require(path.is_file(), "expected a regular JSON file")
        base = path.parent
    limit = INDEX_LIMIT if op == "package-check" else 1048576
    raw = _read(str(path) if args.source != "-" else "-", limit)
    request = decode(raw, decimal=op == "screen")
    if op == "package-index":
        return package_index(request, args.folder, args.out)
    if op == "package-check":
        return package_check(request, args.folder)
    if op == "motion-plan":
        return motion_plan(request,args.out)
    if op=="linkage-plan":
        return linkage_plan(request,args.out)
    if op=="linkage-pose":
        return linkage_pose(request,args.phase)
    if op=="linkage-view":
        return linkage_view(request,args.out)
    if op in ("drag-check","motion-pair","linkage-check"):
        evidence = local(args.frames if op=="motion-pair" else args.trace)
        require(evidence.is_file(), "expected evidence file")
        data = decode(_read(evidence,32*1024*1024))
        return {"motion-pair":motion_pair,"linkage-check":linkage_check,"drag-check":drag_check}[op](request,data)
    if op == "screen":
        return screen(request)
    return prepare(op, request, args.out, base=base)
