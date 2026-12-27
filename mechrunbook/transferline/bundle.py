"""Replay the exact geometry, trajectories, loads and trace from a pinned request."""
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from ..cell.bundle import _csv
from ..machine.graph import encode
from ..pressline.bundle import read
from ..solid.spec import require
from .engine import run


def render(request):
    report = run(request)
    files = {"input.json": encode(request), "result.json": _json(report)}
    require(len(files["input.json"]) <= 1024 * 1024, "transferline input exceeds 1 MiB")
    files["moves.csv"] = _csv(["move", "axis", "start_s", "end_s", "distance_mm", "peak_mm_s",
                               "rise_s", "cruise_s"],
                              [[m["name"], m["axis"], m["start_s"], m["end_s"],
                                *(m["motion"][k] for k in ("distance_mm", "peak_mm_s", "rise_s", "cruise_s"))]
                               for m in report["cycle"]["moves"]])
    files["clearance.csv"] = _csv(["type", "route", "event", "body_a", "body_b", "time_s",
                                   "path_mm", "gap_mm", "contact_allowed"],
                                  [[key, row["route"], row["event"], *row["pair"], row.get("time_s"),
                                    row.get("path_mm"), row["gap_mm"], row["contact_allowed"]]
                                   for key in ("minima", "violations") for row in report["sweep"][key]])
    keys = ["speed_mm_s", "peak_mm_s", "delay_mm", "brake_mm", "distance_mm", "margin_mm", "stop_s"]
    files["stops.csv"] = _csv(["trigger", "trigger_s", "move", "axis", *keys],
                              [[origin, branch["trigger_s"], motion, row["axis"], *(row[k] for k in keys)]
                               for origin, branch in report["stops"].items()
                               for motion, row in branch["active"].items()])
    keys = ["count", "peak_Nm", "trip_Nm", "rms_Nm", "rpm", "cap_rpm", "brake_Nm", "hold_brake_Nm",
            "brake_J", "shaft_W", "response_Nm", "response_shaft_W", "copper_J", "supply_bound_J"]
    files["drives.csv"] = _csv(["axis", *keys],
                               [[axis, *(row[k] for k in keys)] for axis, row in report["drives"].items()])
    keys = ["start_s", "end_s", "supply_W", "air_NL_min", "response_W"]
    files["power.csv"] = _csv(keys, [[row[k] for k in keys] for row in report["power"]["intervals"]])
    keys = ["id", "decision", "state", "entry_s", "takeover_s", "release_s", "scanned_s",
            "discharge_pitch", "confirmed_s"]
    files["flow.csv"] = _csv(keys, [[row[k] for k in keys] for row in report["flow"]["records"]])
    files["manifest.json"] = encode(dict(schema=1, version=__version__, generator="transferline.v1",
                                        files={k: _digest(v) for k, v in files.items()}))
    return dict(report, manifest_sha256=_digest(files["manifest.json"])), files


def build(request, *, out=None):
    if out is not None:
        root = Path(out)
        if root.exists() or root.is_symlink() or root.is_junction():
            raise FileExistsError("choose a new transferline directory")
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
                "transferline manifest pin mismatch")
    report, files = render(read(root / "input.json"))
    require({p.name for p in root.iterdir()} == files.keys(), "unexpected transferline file set")
    for name, blob in files.items():
        path = root / name
        _regular(path)
        require(path.stat().st_size == len(blob) and path.read_bytes() == blob,
                "transferline rebuild mismatch: " + name)
    return dict(report, verified=True)
