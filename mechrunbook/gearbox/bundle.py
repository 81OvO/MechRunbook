"""Replay a bounded reducer assembly from a pinned manifest, never from an untrusted STEP."""
from copy import deepcopy
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from ..bridge.bundle import read
from ..solid.spec import require
from .exchange import exchange
from .model import layout

FILES = {"input.json", "result.json", "manifest.json", "assembly.json", "assembly.step", "bom.csv"}


def _render(request):
    report = layout(request)
    step, instances, geometry = exchange(report)
    if geometry["interference_mm3"]:
        report["issues"].append("STATIC_INTERFERENCE")
        report.update(status="FAIL", screening_status="FAIL")
    report.update(tool="gearbox build", geometry=geometry,
                  geometry_status="FAIL" if geometry["interference_mm3"] else "SCREENED")
    keys = ("schema","version","revision","status","detail","input_sha256","mount","centres_mm",
            "axis_x_mm","axes","units","angle_unit","teeth","helix_deg","dimensions","stages",
            "ratio","shaft_rpm","shaft_torque_nm","bearing_seats","covers","mounting_holes",
            "split_bolts_xz_mm","dowels_xz_mm","lubrication","native_status","engineering_status",
            "engineering_release","manufacturing_release","safety_release","issues","limits")
    assembly = dict(instances=instances, step_sha256=geometry["step_sha256"],
                    **{key:report[key] for key in keys})
    csv = ["id,kind,quantity,solids,volume_mm3,revision,detail,spec_sha256,input_sha256"]
    for row in instances:
        csv.append(f'{row["id"]},{row["kind"]},1,{row["solids"]},{row["volume_mm3"]:.7f},'
                   f'{report["revision"]},{report["detail"]},{row["spec_sha256"]},{report["input_sha256"]}')
    files = {"input.json":_json(request), "result.json":_json(report), "assembly.step":step,
             "assembly.json":_json(assembly), "bom.csv":("\n".join(csv)+"\n").encode("ascii")}
    files["manifest.json"] = _json(dict(schema=1, version=__version__, generator="gearbox.v1",
        status=report["status"], input_sha256=report["input_sha256"],
        files={name:_digest(data) for name,data in files.items()}))
    report["manifest_sha256"] = _digest(files["manifest.json"])
    return report, files


def build(request, *, out=None):
    """Synthesize all solids and read the assembly back even for an in-memory run."""
    if out is not None:
        root = Path(out)
        require(not (root.exists() or root.is_symlink() or root.is_junction()), "choose a fresh directory")
    report, files = _render(deepcopy(request))
    if out is not None:
        _write(root, files)
    return report


def verify(folder, *, expect_sha256):
    """Replay every measurement, including known design failures. Verification never promotes status."""
    root = Path(folder)
    _regular(root, True)
    require({p.name for p in root.iterdir()} == FILES, "unexpected gearbox inventory")
    for name in FILES:
        _regular(root/name)
    require(type(expect_sha256) is str and
            _digest(artifacts._read(root/"manifest.json",65536)) == expect_sha256.lower(),
            "wrong gearbox manifest pin")
    report, files = _render(read(root/"input.json"))
    for name,data in files.items():
        path = root/name
        require(path.stat().st_size == len(data) and path.read_bytes() == data,
                "rebuilt content does not match "+name)
    return dict(report, verified=True)
