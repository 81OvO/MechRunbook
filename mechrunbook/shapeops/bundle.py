"""Bind the source, native-kernel measurements and all STEP exports to one pin."""
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from ..api import digest
from ..solid.bundle import _kernel
from ..solid.spec import require


def header(op):
    return dict(tool="shapeops " + op, schema=1, version=__version__, units="mm",
                angle_unit="deg", native_status="NOT_RUN", engineering_release=False,
                manufacturing_release=False, safety_release=False,
                scope="Offline OCCT solids and specified probes. Local samples do not certify "
                      "global thickness, curvature, continuous clearance or physical performance.")


def render(request):
    from .spec import resolve

    try:
        source = _json(request)
        require(len(source) <= 1048576, "canonical input exceeds 1 MiB")
        rows, checks = resolve(request)
    except RecursionError as exc:
        raise ValueError("excessive input nesting") from exc
    kernel = _kernel()
    from .geometry import construct, exchange
    from .inspection import inspect

    bodies, history = construct(rows)
    files = {"input.json": source}
    outputs = request["outputs"]
    try:
        restored, evidence = exchange(bodies, outputs, checks, files)
        measurements, pairs = inspect(restored, outputs, checks)
    except Exception as exc:
        raise ValueError(f"geometric inspection failed: {exc}") from exc
    issues = [c["id"] for c in measurements if c["status"] == "FAIL"]
    issues += [pair["a"] + "/" + pair["b"] for pair in pairs if pair["status"] == "FAIL"]
    pending = [c["id"] for c in measurements if c["status"] == "UNVERIFIED"]
    status = "FAIL" if issues else "UNVERIFIED" if pending else "SOLVED"
    report = dict(header("build"), status=status, revision=request["revision"],
                  input_sha256=digest(request), ocp=kernel.OCP.__version__, history=history,
                  outputs={name: evidence[name] for name in outputs},
                  witnesses={name: row for name, row in evidence.items() if name not in outputs},
                  model_step_sha256=_digest(files["model.step"]), checks=measurements, pairs=pairs,
                  issues=issues, pending=pending)
    files["result.json"] = _json(report)
    files["manifest.json"] = _json(dict(schema=1, generator="shapeops.v1", version=__version__,
                                        files={name: _digest(data) for name, data in files.items()}))
    report["manifest_sha256"] = _digest(files["manifest.json"])
    return report, files


def build(request, *, out=None):
    """Build, inspect and return a report. If requested, publish in a new directory."""
    if out is not None:
        root = Path(out)
        require(not (root.exists() or root.is_symlink() or root.is_junction()), "choose a fresh directory")
    report, files = render(request)
    if out is not None:
        _write(root, files)
    return report


def verify(folder, *, expect_sha256):
    """Match the trusted pin before rebuilding. Never let OCCT parse a supplied STEP."""
    root = Path(folder)
    _regular(root, True)
    for name in ("manifest.json", "input.json"):
        _regular(root / name)
    manifest = artifacts._read(root / "manifest.json", 65536)
    require(type(expect_sha256) is str and _digest(manifest) == expect_sha256.lower(),
            "wrong shapeops manifest pin")
    source = artifacts._read(root / "input.json", 1048576)
    try:
        ledger = artifacts.decode(manifest)
        require(ledger["generator"] == "shapeops.v1" and ledger["version"] == __version__
                and ledger["files"]["input.json"] == _digest(source), "stale version or changed input")
        request = artifacts.decode(source)
    except (RecursionError, TypeError, LookupError) as exc:
        raise ValueError("invalid shapeops inventory or input") from exc
    report, files = render(request)
    require({p.name for p in root.iterdir()} == files.keys(), "unexpected inventory")
    for name, content in files.items():
        target = root / name
        _regular(target)
        require(target.stat().st_size == len(content) and target.read_bytes() == content,
                "rebuilt content does not match " + name)
    return dict(report, tool="shapeops verify", verified=True)
