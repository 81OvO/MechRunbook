"""Replay exactly the cases that generated the exported schedules and force table."""
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from ..cell.bundle import _csv
from ..machine.graph import encode
from ..solid.spec import require
from .engine import run


def read(source):
    return artifacts.decode(artifacts._read(source, 1024 * 1024))


def render(request):
    report = run(request)
    files = {"input.json": encode(request), "result.json": _json(report)}
    require(len(files["input.json"]) <= 1024 * 1024, "pressline input exceeds 1 MiB")
    files["timing.csv"] = _csv(["phase", "axis", "start_s", "end_s", "peak_mm_s", "x_mm", "y_mm",
                               "z_mm", "ring_x_mm", "ring_y_mm", "opening_mm", "force_N"],
                              [[leg["name"], leg["axis"], leg["start_s"], leg["end_s"],
                                (leg["motion"] or {}).get("peak_mm_s"),
                                *(leg["end"][k] for k in ("x", "y", "z", "ring_x", "ring_y", "opening", "force"))]
                               for leg in report["cycle"]["legs"]])
    files["clearance.csv"] = _csv(["branch", "phase", "pairs", "pair_a", "pair_b", "gap_mm",
                                  "spatial_fraction", "violations"],
                                 [[row["branch"], row["phase"], row["pairs"], *row["closest"]["pair"],
                                   row["closest"]["gap_mm"], row["closest"]["spatial_fraction"],
                                   len(row["violations"])] for row in report["sweep"]["segments"]])
    files["forces.csv"] = _csv(["case", "force_N", "left_N", "right_N", "guide_Nmm", "peak_top_MPa",
                               "peak_base_MPa", "reaction_residual_N"],
                              [[name, path["force_N"], path["left_N"], path["right_N"], path["guide_Nmm"],
                                *((path[k]["pressure_MPa"] or [None])[-1] for k in ("top", "base")),
                                path["reaction_residual_N"]]
                               for name, path in (("service_load", report["load_path"]),
                                                  ("trip", report["faults"]["force_trip"]["load_path"]))])
    files["manifest.json"] = encode(dict(schema=1, version=__version__, generator="pressline.v1",
                                        files={name: _digest(data) for name, data in files.items()}))
    report["manifest_sha256"] = _digest(files["manifest.json"])
    return report, files


def build(request, *, out=None):
    if out is not None:
        root = Path(out)
        if root.exists() or root.is_symlink() or root.is_junction():
            raise FileExistsError("choose a new pressline directory")
    report, files = render(request)
    if out is not None:
        _write(root, files)
    return report


def verify(folder, *, expect_sha256=None):
    root = Path(folder)
    _regular(root, True)
    _regular(root / "manifest.json")
    _regular(root / "input.json")
    if expect_sha256 is not None:
        require(type(expect_sha256) is str and
                _digest(artifacts._read(root / "manifest.json", 1024 * 1024)) == expect_sha256.lower(),
                "pressline manifest pin mismatch")
    report, files = render(read(root / "input.json"))
    require({p.name for p in root.iterdir()} == files.keys(), "unexpected pressline file set")
    for name, blob in files.items():
        path = root / name
        _regular(path)
        require(path.stat().st_size == len(blob) and path.read_bytes() == blob,
                "pressline rebuild mismatch: " + name)
    return dict(report, verified=True)
