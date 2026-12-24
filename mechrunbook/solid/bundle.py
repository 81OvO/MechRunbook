"""Fresh solid bundles and pinned replay. No CAD installation is required."""
from pathlib import Path
import re

from .. import __version__
from ..agent.cli import _digest, _json, _read, _regular, _write
from .spec import require, resolve


def _kernel():
    try:
        from . import kernel
    except (ImportError, OSError) as exc:
        raise RuntimeError("solid needs optional cadquery-ocp-novtk 8 (see docs/solid.md)") from exc
    return kernel


def shape(spec):
    """Rebuild and return an OCCT TopoDS_Solid, without writing or importing a STEP file."""
    rows = resolve(spec)
    return _kernel().construct(rows)[0]


def _signature(step):
    # Time and the per-process writer serial vary. Check every other byte
    # before letting the native reader inspect a previously supplied model.
    step = re.sub(rb"(?<=FILE_NAME\('Open CASCADE Shape Model',')"
                  rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?=')", b"timestamp", step, count=1)
    return re.sub(rb"('Open CASCADE STEP translator [0-9.]+ )\d+'", rb"\1serial'", step, count=2)


def _bundle(spec, stored=None):
    rows = resolve(spec)
    source = _json(spec)
    require(len(source) <= 1048576, "canonical input exceeds 1 MiB")
    kernel = _kernel()
    body, history = kernel.construct(rows)
    step = kernel.step_bytes(body)
    if stored is not None:
        _regular(stored)
        require(abs(stored.stat().st_size - len(step)) < 64, "STEP size mismatch")
        prior = stored.read_bytes()
        require(_signature(prior) == _signature(step), "STEP differs from rebuilt geometry")
        step = prior
    try:
        restored = kernel.round_trip(body, step)
    except Exception as exc:
        raise ValueError(f"STEP readback for {spec['result']!r}: {exc}") from exc
    result = dict(schema=1, status="PASS", version=__version__, ocp=kernel.OCP.__version__,
                  units="mm", angle_unit="deg", engineering_release=False, native_status="NOT_RUN",
                  result=spec["result"], features=history, readback=restored, step_sha256=_digest(step),
                  **{k: v for k, v in history[-1].items() if k != "resolved"})
    files = {"input.json": source, "model.step": step, "result.json": _json(result)}
    files["manifest.json"] = _json(dict(schema=1, generator="solid.v1", version=__version__,
                                        files={k: _digest(v) for k, v in files.items()}))
    result["manifest_sha256"] = _digest(files["manifest.json"])
    return result, files


def build(spec, out):
    """Write a new directory only after STEP readback and volumetric comparison."""
    root = Path(out)
    if root.exists() or root.is_symlink() or root.is_junction():
        raise FileExistsError(f"choose a new directory: {root}")
    result, files = _bundle(spec)
    _write(root, files)
    return result


def verify(out, *, expect_sha256=None):
    """Rebuild the entire graph and compare the delivered STEP, result and manifest."""
    root = Path(out)
    _regular(root, True)
    _regular(root/"input.json")
    result, files = _bundle(_read(root/"input.json"), root/"model.step")
    if expect_sha256 is not None:
        require(type(expect_sha256) is str and expect_sha256.lower() == result["manifest_sha256"],
                "manifest differs from pinned SHA-256")
    require({f.name for f in root.iterdir()} == files.keys(), "unexpected file set")
    for name, content in files.items():
        path = root/name
        _regular(path)
        require(path.stat().st_size == len(content) and path.read_bytes() == content,
                "recomputed output differs: " + name)
    return dict(result, verified=True)
