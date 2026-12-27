"""Offline STEP construction, measurement and byte-for-byte pinned replay."""
from pathlib import Path
import re

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from ..api import digest
from ..bridge.bundle import read
from ..seat.geometry import _export
from ..solid.bundle import _kernel
from ..solid.spec import fields, require
from .geometry import construct
from .inspect import readback
from .model import describe, number


def _render(request):
    fields(request, {"schema", "revision", "spec", "detail"}, {"minimum_rim_mm", "maximum_axial_mm"})
    require(type(request["schema"]) is int and request["schema"] == 1, "expected driveparts schema 1")
    revision = request["revision"]
    require(type(revision) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", revision),
            "invalid revision")
    result = describe(request["spec"], detail=request["detail"])
    d = result["dimensions"]
    checks = {}
    if "minimum_rim_mm" in request:
        require(result["kind"] == "gear", "minimum_rim_mm applies to gears")
        limit = number(request["minimum_rim_mm"], "minimum rim")
        checks["rim"] = dict(required_min_mm=limit, actual_mm=d["rim_mm"], margin_mm=d["rim_mm"]-limit)
    if "maximum_axial_mm" in request:
        limit = number(request["maximum_axial_mm"], "maximum axial length", hi=25000)
        lo, hi = result["datums"]["end_planes_z_mm"]
        checks["axial"] = dict(required_max_mm=limit, actual_mm=hi-lo, margin_mm=limit-(hi-lo))
    issues = [key for key, row in checks.items() if row["margin_mm"] < 0]
    source = _json(request)
    require(len(source) <= 65536, "canonical input exceeds 64 KiB")
    k = _kernel()
    body = construct(k, result)
    step = _export(k, body, result["kind"])
    measurements = readback(k, body, step, result)
    result.update(tool="driveparts build", status="FAIL" if issues else "PASS", revision=revision,
                  input_sha256=digest(request), ocp=k.OCP.__version__, step_sha256=_digest(step),
                  readback=measurements, checks=checks, issues=issues,
                  scope="Local nominal geometry and specified dimensional screens only. "
                        "No catalogue qualification, manufacturing, fit, strength or safety decision.")
    files = {"input.json": source, "part.step": step, "result.json": _json(result)}
    files["manifest.json"] = _json(dict(schema=1, version=__version__, generator="driveparts.v1",
                                        files={name: _digest(blob) for name, blob in files.items()}))
    result["manifest_sha256"] = _digest(files["manifest.json"])
    return result, files


def build(request, *, out=None):
    """Build and measure a STEP part. Optionally persist the exact exchange in a new directory."""
    if out is not None:
        root = Path(out)
        require(not (root.exists() or root.is_symlink() or root.is_junction()), "choose a fresh directory")
    report, files = _render(request)
    if out is not None:
        _write(root, files)
    return report


def verify(folder, *, expect_sha256):
    """Recompute using only the request and compare every byte against a retained manifest pin."""
    root = Path(folder)
    _regular(root, True)
    names = {"input.json", "part.step", "result.json", "manifest.json"}
    require({item.name for item in root.iterdir()} == names, "unexpected driveparts file set")
    for name in names:
        _regular(root/name)
    require(type(expect_sha256) is str and
            _digest(artifacts._read(root/"manifest.json", 65536)) == expect_sha256.lower(),
            "wrong driveparts manifest pin")
    report, files = _render(read(root/"input.json"))
    for name, expected in files.items():
        path = root/name
        require(path.stat().st_size == len(expected) and path.read_bytes() == expected,
                "changed driveparts artifact " + name)
    return dict(report, tool="driveparts verify", verified=True)
