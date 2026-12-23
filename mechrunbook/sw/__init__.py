"""Offline geometry and staging. Separate native CLI integration is in native.py."""

from hashlib import sha256
import json
from pathlib import Path

from .. import __version__
from . import live as live_tools
from .live import live
from . import mates, mate_host, mate_edit as edit_tools
from .mate_edit import mate_edit, mate_patch
from . import mate_diagnose as diagnose_tools
from .mate_diagnose import mate_diagnose
from . import mate_pick as pick_tools
from .mate_pick import mate_pick
from . import mate_cycle as cycle_tools
from .mate_cycle import mate_cam_cycle
from . import mate_train as train_tools
from .mate_train import mate_train_cycle
from . import mate_compose as compose_tools
from .mate_compose import mate_catalog, mate_compose
from .mates import mate_add, mate_list, mate_prepare, mate_resolve, mate_insert
from . import mate_joints as joint_tools
from .mate_joints import mate_scan, mate_build, mate_repair, mate_from_receipt
from . import mate_planner as planner_tools
from .mate_planner import mate_plan, mate_autofix
from . import mate_readback as readback_tools
from .mate_readback import mate_readback
from .mate_host import mate_validate, mate_execute, mate_audit
from .motion import motion_plan, motion_pair, drag_check
from .linkage_tools import linkage_plan, linkage_pose, linkage_view, linkage_check
from .environment import inspect_install
from .live_compare import compare_live, COMMANDS as COMPARE_TOOLS
from .package import package_index, package_check
from .files import copy_set, read_set, validate_assembly
from .geometry import dxf, overlap, plate
from .validation import fields, new_output, require


JOBS = ("part", "inspect", "drive", "rebuild", "interference")


def _result(operation, status="OK", **kw):
    return dict(schema=1, version=__version__, tool=f"sw {operation}", operation=operation,
                status=status, native_status="NOT_RUN", mode="offline", **kw)


def _schema(request):
    require(type(request) is dict and type(request.get("schema")) is int and request["schema"] == 1,
            "expected schema 1")


def tools():
    """Return the command catalog without touching any installation."""
    return _result("tools", tools={
        **COMPARE_TOOLS,
        **live_tools.COMMANDS,
        **mates.COMMANDS, **mate_host.COMMANDS, **edit_tools.COMMANDS, **diagnose_tools.COMMANDS, **pick_tools.COMMANDS,
        **planner_tools.COMMANDS, **readback_tools.COMMANDS,
        **compose_tools.COMMANDS, **joint_tools.COMMANDS, **cycle_tools.COMMANDS, **train_tools.COMMANDS,
        "linkage-plan": "sw linkage-plan REQUEST [--out NEW_DIR] : full-turn slider crank or upper four-bar",
        "linkage-pose": "sw linkage-pose REQUEST --phase DEG : solve one planar pose",
        "linkage-view": "sw linkage-view REQUEST --out NEW_DIR : interactive offline preview",
        "linkage-check": "sw linkage-check REQUEST --trace TRACE : joint closure, full turns, retention and relocation",
        "motion-plan": "sw motion-plan REQUEST [--out NEW_DIR] : movable by default, no CAD",
        "motion-pair": "sw motion-pair REQUEST --frames PAIR : diagnose two transform sets only",
        "drag-check": "sw drag-check REQUEST --trace TRACE : bidirectional hand-drag evidence and relocation",
        "probe": "sw probe [--home DIR | --app SLDWORKS.exe] : inspect file versions, no CAD access",
        "package-index": "sw package-index GRAPH --folder DIR --out NEW.json",
        "package-check": "sw package-check INDEX --folder DIR",
        "manifest": "sw manifest DIR --entry NAME.SLDASM --part NAME.SLDPRT [--part ...]",
        "screen": "sw screen REQUEST : discrete AABB overlap only, no native check",
        "validate": "sw validate JOB --validator SwJob.exe : offline compiled validator",
        "isolation-test": "sw isolation-test --lab SwLab.exe --out NEW_DIR : disposable helper only, no CAD",
        "audit": "sw audit JOB --results LAB_DIRECTORY [--review REVIEW_JSON]",
        "execute": "sw execute JOB --lab SwLab.exe (--isolated-vm | --controlled-local) --sha256 REVIEWED_DIGEST --app SLDWORKS.exe --out NEW_DIR [--template FILE] : explicit approval, no existing CAD and independent monitoring required",
        **{op: f"sw {op} REQUEST --out NEW_DIR" for op in JOBS}},
        requests={
            "part": {"schema": 1, "part": {"name":"Plate", "width_mm":80, "height_mm":50,
                                           "thickness_mm":6, "holes":[{"x_mm":15,"y_mm":10,"diameter_mm":5}]}},
            "assembly": {"schema":1, "source_dir":"models",
                         "assembly":{"entry":"Demo.SLDASM", "files":[
                             {"name":"Demo.SLDASM", "sha256":"<lowercase SHA-256>"},
                             {"name":"Slider.SLDPRT", "sha256":"<lowercase SHA-256>"}]}},
            "driver": {"name":"Phase_deg","unit":"deg","values":[0,45,0]},
            "screen": {"schema":1, "fixed":{"min_mm":[0,0,0], "max_mm":[1,1,1]},
                       "moving":{"min_mm":[2,0,0],"max_mm":[3,1,1]}, "offsets_mm":[[0,0,0],[-1,0,0]]}},
        constraints={
            "request":"UTF-8 JSON file or '-' for stdin, <= 1 MiB",
            "driver":"top-level key, required on drive, optional on interference, otherwise null or omitted",
            "screen":"Decimal coordinates <= 64 significant digits, abs <= 1e9 mm, 1..4096 offsets",
            "driver_units":["deg","mm","scalar"], "positions":[1,512], "driver_range":[-1e6,1e6],
            "dimensions_mm":[0.01,10000], "holes":[0,256], "clearance_mm_exclusive":1e-8,
            "identifier":"[A-Za-z][A-Za-z0-9_]{0,47}, no reserved file names",
            "package":"declared graph only, <=1024 CAD files and 1 GiB, see examples/sw/package/README.md",
            "assemblies":"one local flat assembly, 1..1023 parts, <= 1 GiB, no external references",
            "source_dir":"relative to request file or to cwd for stdin",
            "output":"fresh local directory outside source_dir, job.json written last"},
        motion={"default":"movable","design_dof":1,"normal_client_drag_required":True,
                "snapshot":"explicit mode=snapshot and distinct _snapshot name only",
                "acceptance":"input and all followers, limits, release, rebuild, relocation, reverse and return",
                "insufficient":["drive","zero interference","drag operator return","macro playback","pair alone"],
                "templates":["examples/sw/motion/rotary.json","examples/sw/motion/rack.json","examples/sw/motion/screw.json"],
                "guide":"examples/sw/motion/README.md","verified":False},
        linkage={"templates":["examples/sw/linkage/slider.json","examples/sw/linkage/rocker.json"],
                 "guide":"examples/sw/linkage/README.md","native_verified":False,
                 "axis":"Z","phase":"unwrapped degrees","mode":"movable"},
        mates={"kinds":list(mates.KINDS), "templates":["examples/sw/mates/rocker.json","examples/sw/mates/discover.json","examples/sw/mates/gear.json","examples/sw/mates/guide.json","examples/sw/mates/laminated.json","examples/sw/mates/extra/hub.json","examples/sw/mates/extra/gear_pair.json"],
               "planning":"examples/sw/mates/planner/README.md",
               "readback":"examples/sw/mates/readback/README.md",
               "joint_search":"examples/sw/mates/joints/README.md",
               "joint_kinds":["revolute","shaft_hub","prismatic",*mates.KINDS],
               "composition":"examples/sw/mates/transmission/README.md",
               "cam_train":"examples/sw/mates/cam_train/README.md",
               "radial_train":"examples/sw/mates/radial_train/README.md",
               "max_instances":192, "max_mates":512,
               "guide":"examples/sw/mates/README.md", "native":"native/mates/README.md",
               "scope":"new flat assemblies and managed copies, plane, cylinder, straight edge and generated cam path references, explicit rotation locks",
               "worm_gear":"orthogonal skew axes, numerator = starts, denominator = wheel teeth",
               "radial_cam":"72..1440 pitch radii clockwise from local +Y, no repeated endpoint, centered translating roller",
               "native_verified":False, "client_drag_verified":False},
        drag_api="API-only evidence is UNVERIFIED. Inspect record_status and issues separately.",
        native="PREPARED only prepares input. No native generation, inspection, drive or interference result.",
        documentation={"examples":"examples/sw/README.md","native":"native/README.md",
                       "live":"examples/sw/live/README.md"},
        offline_validator={"usage":"SwJob.exe --validate PATH_TO_JOB.JSON",
                           "build":"native/Build.ps1 -ValidatorOnly -Out NEW_DIR",
                           "scope":"contract and file bytes only, no COM"},
        lab={"live_ready":False, "verified":False,
             "requires":"separate authorization and an exclusive session. Prefer a disposable VM. For separately approved local risks use examples/sw/controlled.py with event and settings monitoring."},
        exit_codes={"0":"completed within stated scope", "1":"FAIL or INTERFERENCE", "2":"ERROR", "3":"UNVERIFIED"})


def probe(home=None):
    """Query the environment without starting an application."""
    return _result("probe", **inspect_install(home))


def manifest(folder, entry, parts):
    """Generate an editable request from names explicitly supplied by a trusted caller."""
    spec, size = read_set(folder, entry, parts)
    return _result("manifest", request=dict(schema=1, source_dir=str(Path(folder).absolute()),
                                            assembly=spec), bytes=size)


def screen(request):
    """Evaluate discrete box positions without CAD data."""
    _schema(request)
    return _result("screen", **overlap(request))


def prepare(operation, request, out, *, base="."):
    """Validate and stage one native request. An error can leave an incomplete new directory."""
    _schema(request)
    require(operation in JOBS, "unsupported SolidWorks operation")
    target = new_output(out)
    if operation == "part":
        fields(request, "schema", "part")
        part, stats = plate(request["part"])
        job = dict(schema=1, operation=operation, part=part)
        drawing = dxf(part)
        details = dict(geometry=stats, dxf=str(target/"profile.dxf"),
                       dxf_sha256=sha256(drawing).hexdigest())
    else:
        source, job, size = validate_assembly(operation, request, base, target)
        details = dict(motion_verified=False, client_drag_required=True, file_count=len(job["assembly"]["files"]), bytes=size,
                       positions=len(job["driver"]["values"]) if job["driver"] else 1,
                       references_verified=False)
    encoded = (json.dumps(job, indent=2, allow_nan=False)+"\n").encode("utf-8")
    target.mkdir(parents=True, exist_ok=False)
    if operation == "part":
        with (target/"profile.dxf").open("xb") as f:
            f.write(drawing)
    else:
        copy_set(source, target/"model", job["assembly"])
    artifact = target/"job.json"
    with artifact.open("xb") as f:
        f.write(encoded)
    return _result(operation, "PREPARED", artifact=str(artifact),
                   job_sha256=sha256(encoded).hexdigest(), **details)
