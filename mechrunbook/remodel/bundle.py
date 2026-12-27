"""Bounded file ingestion, pinned sources, complete inventory and replay."""
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from . import _header
from .spec import MAX_JSON, MAX_STEP, digest, require, validate


def _step(path):
    _regular(path)
    return artifacts._read(path, MAX_STEP)


def scan(source):
    from .job import k, occurrences
    data = _step(Path(source))
    items = occurrences(data)
    return dict(_header("scan"), status="OK", source_sha256=_digest(data), ocp=k.OCP.__version__,
                occurrences=len(items), bodies=[b.row() for b in items],
                limitations=["World-space solids. Native names, assembly hierarchy and mates are unavailable.",
                             "Analytic candidates only. An edit also requires local stock and readback checks."])


def _load(request, base, archived=False):
    _regular(base, True)
    data, names, total = {}, set(), 0
    for item in validate(request):
        pin, name = item["sha256"], item["file"]
        path = base/(pin + ".step" if archived else name)
        if path in names:
            require(pin in data and _digest(_step(path)) == pin, "inconsistent source pin")
            continue
        names.add(path)
        blob = _step(path)
        require(_digest(blob) == pin, "wrong source STEP digest")
        total += len(blob)
        require(total <= 64*1024*1024, "combined STEP input exceeds 64 MiB")
        data[pin] = blob
    return data


def _render(request, assets):
    from .job import run
    canonical = _json(request)
    report, step = run(request, assets)
    report.update(_header("build"), input_sha256=_digest(canonical), source_sha256=request["source"]["sha256"],
                  result_sha256=_digest(step) if step is not None else None)
    files = {"request.json": canonical, "report.json": _json(report)}
    files.update({"sources/"+pin+".step": blob for pin, blob in assets.items()})
    if step is not None:
        files["model.step"] = step
    files["manifest.json"] = _json(dict(schema=1, generator="remodel.v1", version=__version__,
                                        status=report["status"], ocp=report["ocp"],
                                        files={key: _digest(blob) for key, blob in files.items()}))
    return dict(report, manifest_sha256=_digest(files["manifest.json"])), files


def build(request, *, out, base_dir):
    root = Path(out)
    require(not (root.exists() or root.is_symlink() or root.is_junction()), "choose a new output directory")
    data = _load(request, Path(base_dir))
    report, files = _render(request, data)
    _write(root, files)
    return report


def verify(root, *, expect_sha256):
    base = Path(root)
    _regular(base, True)
    _regular(base/"manifest.json")
    digest(expect_sha256)
    pin = artifacts._read(base/"manifest.json", MAX_JSON)
    require(_digest(pin) == expect_sha256, "wrong remodel manifest pin")
    manifest = artifacts.decode(pin)
    require(type(manifest) is dict and manifest.get("generator") == "remodel.v1"
            and manifest.get("version") == __version__ and manifest.get("schema") == 1,
            "stale or unsupported remodel bundle")
    _regular(base/"request.json")
    _regular(base/"sources", True)
    request = artifacts.decode(artifacts._read(base/"request.json", MAX_JSON))
    assets = _load(request, base/"sources", archived=True)
    require({p.name for p in (base/"sources").iterdir()} == {d+".step" for d in assets},
            "unexpected STEP sources")
    report, files = _render(request, assets)
    require({p.name for p in base.iterdir()} == {name.split("/")[0] for name in files},
            "unexpected remodel file set")
    for name, blob in files.items():
        path = base/name
        _regular(path)
        require(path.stat().st_size == len(blob) and path.read_bytes() == blob,
                "recomputed content differs: " + name)
    return dict(report, tool="remodel verify", verified=True)
