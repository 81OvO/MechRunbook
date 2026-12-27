"""One invocation, one JSON result. No tools are selected by the input file."""

import argparse
import csv
import json
import subprocess
from pathlib import Path
import sys

from . import api, artifacts, motion_cli, review_cli
from .turning import cli as turning_cli
from .catalog import cli as catalog_cli
from .impact import cli as impact_cli
from .cycle import cli as cycle_cli
from .exam import cli as exam_cli
from .blind import cli as blind_cli
from .system import cli as system_cli
from .diagnose import cli as diagnose_cli
from .concept import cli as concept_cli
from .delivery import cli as delivery_cli
from .dynamics import cli as dynamics_cli
from .synthesis import cli as synthesis_cli
from .sw import cli as sw_cli
from .adams import cli as adams_cli
from .sizing import cli as sizing_cli
from .fem3d import cli as fem3d_cli
from .fea import cli as fea_cli
from .manufacture import cli as manufacture_cli
from .agent import cli as agent_cli
from .verification import cli as verification_cli
from .machine import cli as machine_cli
from .assembly import cli as assembly_cli
from .design import cli as design_cli
from .solid import cli as solid_cli
from .sheets import cli as sheets_cli
from .process import cli as process_cli
from .bridge import cli as bridge_cli
from .pressline import cli as pressline_cli
from .transferline import cli as transferline_cli
from .connection import cli as connection_cli
from .featuretree import cli as featuretree_cli
from .sketchsolve import cli as sketchsolve_cli
from .shapeops import cli as shapeops_cli
from .driveparts import cli as driveparts_cli
from .gearbox import cli as gearbox_cli
from .fabrication import cli as fabrication_cli
from .remodel import cli as remodel_cli
from .assemblies import cli as assemblies_cli
from .shopprints import cli as shopprints_cli
from .modelcheck import cli as modelcheck_cli
from .seat import cli as seat_cli
from .bolster import cli as bolster_cli
from .cell import cli as cell_cli
from .drawing import cli as drawing_cli
from .knowledge import cli as knowledge_cli
from .optimize import cli as optimize_cli


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def parse():
    parser = Parser(prog="mechrunbook", allow_abbrev=False)
    commands = parser.add_subparsers(dest="tool", required=True)
    commands.add_parser("tools", help="list capabilities as JSON")
    commands.add_parser("compare", allow_abbrev=False).add_argument("source")
    for name in ("solve", "check", "report", "run"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("source", help="input JSON file, or - for stdin")
        command.add_argument("--out", required=True, help="new directory")
        if name == "check":
            command.add_argument("--limits", required=True, help="limits JSON file, or -")
    turning_cli.register(commands)
    catalog_cli.register(commands)
    impact_cli.register(commands)
    cycle_cli.register(commands)
    motion_cli.register(commands)
    review_cli.register(commands)
    exam_cli.register(commands)
    blind_cli.register(commands)
    system_cli.register(commands)
    diagnose_cli.register(commands)
    concept_cli.register(commands)
    delivery_cli.register(commands)
    dynamics_cli.register(commands)
    synthesis_cli.register(commands)
    sw_cli.register(commands)
    adams_cli.register(commands)
    sizing_cli.register(commands)
    fem3d_cli.register(commands)
    fea_cli.register(commands)
    manufacture_cli.register(commands)
    agent_cli.register(commands)
    verification_cli.register(commands)
    machine_cli.register(commands)
    assembly_cli.register(commands)
    design_cli.register(commands)
    solid_cli.register(commands)
    sheets_cli.register(commands)
    process_cli.register(commands)
    bridge_cli.register(commands)
    pressline_cli.register(commands)
    transferline_cli.register(commands)
    connection_cli.register(commands)
    featuretree_cli.register(commands)
    sketchsolve_cli.register(commands)
    shapeops_cli.register(commands)
    driveparts_cli.register(commands)
    gearbox_cli.register(commands)
    fabrication_cli.register(commands)
    remodel_cli.register(commands)
    assemblies_cli.register(commands)
    shopprints_cli.register(commands)
    modelcheck_cli.register(commands)
    seat_cli.register(commands)
    bolster_cli.register(commands)
    cell_cli.register(commands)
    drawing_cli.register(commands)
    knowledge_cli.register(commands)
    optimize_cli.register(commands)
    return parser.parse_args()


def dispatch(args):
    tool = args.tool
    if tool in motion_cli.GROUPS:
        return motion_cli.dispatch(args)
    if tool in review_cli.GROUPS:
        return review_cli.dispatch(args)
    if tool == "turning":
        return turning_cli.dispatch(args)
    if tool == "catalog":
        return catalog_cli.dispatch(args)
    if tool == "impact":
        return impact_cli.dispatch(args)
    if tool == "cycle":
        return cycle_cli.dispatch(args)
    if tool == "exam":
        return exam_cli.dispatch(args)
    if tool == "blind":
        return blind_cli.dispatch(args)
    if tool == "system":
        return system_cli.dispatch(args)
    if tool == "diagnose":
        return diagnose_cli.dispatch(args)
    if tool == "concept":
        return concept_cli.dispatch(args)
    if tool == "delivery":
        return delivery_cli.dispatch(args)
    if tool == "dynamics":
        return dynamics_cli.dispatch(args)
    if tool == "synthesis":
        return synthesis_cli.dispatch(args)
    if tool == "sw":
        return sw_cli.dispatch(args)
    if tool == "adams":
        return adams_cli.dispatch(args)
    if tool == "manufacture":
        return manufacture_cli.dispatch(args)
    if tool == "verification":
        return verification_cli.dispatch(args)
    if tool == "machine":
        return machine_cli.dispatch(args)
    if tool == "assembly":
        return assembly_cli.dispatch(args)
    if tool == "design":
        return design_cli.dispatch(args)
    if tool == "solid":
        return solid_cli.dispatch(args)
    if tool == "sheets":
        return sheets_cli.dispatch(args)
    if tool == "process":
        return process_cli.dispatch(args)
    if tool == "bridge":
        return bridge_cli.dispatch(args)
    if tool == "pressline":
        return pressline_cli.dispatch(args)
    if tool == "transferline":
        return transferline_cli.dispatch(args)
    if tool == "connection":
        return connection_cli.dispatch(args)
    if tool == "featuretree":
        return featuretree_cli.dispatch(args)
    if tool == "sketchsolve":
        return sketchsolve_cli.dispatch(args)
    if tool == "shapeops":
        return shapeops_cli.dispatch(args)
    if tool == "driveparts":
        return driveparts_cli.dispatch(args)
    if tool == "gearbox":
        return gearbox_cli.dispatch(args)
    if tool == "fabrication":
        return fabrication_cli.dispatch(args)
    if tool == "remodel":
        return remodel_cli.dispatch(args)
    if tool == "assemblies":
        return assemblies_cli.dispatch(args)
    if tool == "shopprints":
        return shopprints_cli.dispatch(args)
    if tool == "modelcheck":
        return modelcheck_cli.dispatch(args)
    if tool == "seat":
        return seat_cli.dispatch(args)
    if tool == "bolster":
        return bolster_cli.dispatch(args)
    if tool == "cell":
        return cell_cli.dispatch(args)
    if tool == "drawing":
        return drawing_cli.dispatch(args)
    if tool == "knowledge":
        return knowledge_cli.dispatch(args)
    if tool == "agent":
        return agent_cli.dispatch(args)
    if tool == "optimize":
        return optimize_cli.dispatch(args)
    if tool == "fem3d":
        return fem3d_cli.dispatch(args)
    if tool == "fea":
        return fea_cli.dispatch(args)
    if tool == "sizing":
        return sizing_cli.dispatch(args)
    if tool == "tools":
        return api.tools()
    if tool == "compare":
        return api.compare(artifacts.read_request(args.source, decimal=True))
    if Path(args.out).exists() or Path(args.out).is_symlink():
        raise FileExistsError(f"choose a new directory: {args.out}")
    if tool in ("solve", "run"):
        source = artifacts.read_request(args.source)
        bundle = (api.solve if tool == "solve" else api.run)(source)
    elif tool == "check":
        if args.source == args.limits == "-":
            raise ValueError("only one JSON input can come from stdin")
        solved = artifacts.load(args.source, "solved")
        source = artifacts.read_request(args.limits)
        bundle = api.check(solved, source)
        bundle.document["solved_sha256"] = solved.document["manifest_sha256"]
    else:
        bundle = artifacts.load(args.source, "checked")
        source = {"schema": 1, "cases": [
            {k: case[k] for k in ("id", "mechanism", "steps", "parameters")}
            for case in bundle.document["cases"]]}
        bundle.document["checked_sha256"] = bundle.document["manifest_sha256"]
        bundle.document["limits_sha256"] = bundle.document["input_sha256"]
    return artifacts.publish(tool, bundle, args.out, source)


def main():
    try:
        result = dispatch(parse())
    except (ValueError, OSError, ArithmeticError, LookupError, TypeError, csv.Error, RuntimeError,
            subprocess.SubprocessError) as exc:
        result = {"tool": sys.argv[1] if len(sys.argv) > 1 else None, "status": "ERROR",
                  "error": {"type": type(exc).__name__, "message": str(exc)}}
        if result["tool"] in ("sw","adams","sizing","fea","fem3d","manufacture","agent","verification","machine","knowledge","assembly","design","sheets","process","cell","bridge","pressline","bolster","featuretree","sketchsolve","shapeops","driveparts","gearbox","fabrication","remodel","assemblies","shopprints","modelcheck","seat","connection","transferline","solid","drawing","optimize","synthesis","dynamics","delivery","concept","diagnose","system","turning","catalog","impact","cycle","exam","blind",*review_cli.GROUPS,*motion_cli.GROUPS):
            op = sys.argv[2] if len(sys.argv) > 2 else None
            group = result["tool"]
            result.update(schema=1, tool=f"{group} {op}" if op else group, operation=op)
            if group == "sw":
                active = op in ("execute", "mate-execute", "live")
                result.update(mode="lab" if active else "offline",
                              native_status="UNVERIFIED" if active else "NOT_RUN")
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    return {"FAIL": 1, "INTERFERENCE": 1, "ERROR": 2, "UNVERIFIED": 3}.get(result["status"], 0)


if __name__ == "__main__":
    raise SystemExit(main())
