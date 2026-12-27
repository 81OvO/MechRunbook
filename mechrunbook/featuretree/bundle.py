"""Editable request, measured native operations, deterministic STEP and exact replay."""
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _read, _regular, _write
from ..solid.spec import require
from . import native
from .plan import OPERATIONS, compile_tree


FILES = ("request.json", "model.step", "FeatureTree.cs", "result.json", "manifest.json")


def _report(operation, status):
    return dict(tool="featuretree "+operation, schema=1, version=__version__, status=status,
                units="mm", native_status="NOT_RUN", engineering_release=False,
                manufacturing_release=False, safety_release=False,
                limits=["One connected solid. Sketch planes parallel to XY, XZ or YZ.",
                        "Patterns, shoulders, ribs and face stops expand to numeric sketches and depths.",
                        "SOLIDWORKS execution, edit, save and reopen require separate host evidence."])


def tools():
    return dict(_report("tools", "OK"), api="mechrunbook.featuretree",
                commands=["build INPUT --out NEW", "verify DIR --expect-sha256 MANIFEST_HASH"],
                request_schema="featuretree/1", operations=list(OPERATIONS),
                patterns=["linear", "circular", "mirror"], files=list(FILES),
                guide="examples/featuretree/README.md", example="examples/featuretree/housing.json",
                counterexample="examples/featuretree/invalid.json", kernel="optional cadquery-ocp-novtk 8")


def _construct(request):
    plan = compile_tree(request)
    data = _json(request)
    require(len(data) <= 1048576, "canonical input exceeds 1 MiB")
    try:
        from . import geometry
    except (ImportError, OSError) as exc:
        raise RuntimeError("featuretree requires cadquery-ocp-novtk 8, see docs/solid.md") from exc
    return data, plan, geometry.construct(plan)


def shape(request):
    """Build a TopoDS_Solid in memory without a host or STEP translation."""
    return _construct(request)[2][0]


def _render(request, stored_step=None):
    from ..seat.geometry import _export
    from ..solid.bundle import _kernel

    data, plan, (body, metrics, operations, history) = _construct(request)
    kernel = _kernel()
    try:
        step = _export(kernel, body, request["id"])
        if stored_step is not None:
            require(stored_step.stat().st_size == len(step) and stored_step.read_bytes() == step,
                    "model.step differs from regenerated geometry")
        readback = kernel.round_trip(body, step)
        readback["center_mm"] = readback.pop("centroid_mm")
    except Exception as exc:
        raise ValueError(f"STEP exchange failed: {exc}") from exc
    source = native.render(operations).encode("utf-8")
    result = dict(_report("build", "BUILT"), id=request["id"], ocp=kernel.OCP.__version__,
                  input_sha256=_digest(data), step_sha256=_digest(step), native_sha256=_digest(source),
                  parameters=plan["parameters"], dependencies=plan["dependencies"],
                  features=plan["features"], operations=operations, history=history,
                  geometry=metrics, readback=readback)
    files = {"request.json": data, "model.step": step, "FeatureTree.cs": source,
             "result.json": _json(result)}
    files["manifest.json"] = _json(dict(schema=1, generator="featuretree.v1", version=__version__,
                                        files={name: _digest(blob) for name, blob in files.items()}))
    result["manifest_sha256"] = _digest(files["manifest.json"])
    return result, files


def render(request):
    """Return the same report and exact file bytes as build, without writing them."""
    return _render(request)


def build(request, *, out):
    root = Path(out)
    if root.exists() or root.is_symlink() or root.is_junction():
        raise FileExistsError(f"choose a new directory: {root}")
    report, files = render(request)
    _write(root, files)
    return report


def verify(directory, *, expect_sha256):
    """Pin the package, rebuild the design and compare every byte, including the native worker."""
    root = Path(directory)
    _regular(root, True)
    require({p.name for p in root.iterdir()} == set(FILES), "unexpected inventory")
    for name in FILES:
        _regular(root/name)
    require(type(expect_sha256) is str and
            _digest(artifacts._read(root/"manifest.json", 65536)) == expect_sha256.lower(),
            "wrong featuretree manifest SHA-256")
    report, files = _render(_read(root/"request.json"), root/"model.step")
    for name, blob in files.items():
        path = root/name
        require(path.stat().st_size == len(blob) and path.read_bytes() == blob, "changed " + name)
    return dict(report, tool="featuretree verify", status="OK", verified=True)
