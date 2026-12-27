"""Materialize accepted revisions and verify the complete design from its original input."""
from pathlib import Path

from .. import __version__, artifacts, featuretree
from ..agent.cli import _json, _digest, _read, _regular, _write
from ..solid.spec import require
from .constraints import DIMENSIONS, SIGNATURES
from .design import analyze, header


def tools():
    return dict(header("tools", "OK"), api="mechrunbook.sketchsolve", request_schema="sketchsolve/1",
                commands=["solve INPUT", "build INPUT --out NEW",
                          "verify DIR --expect-sha256 MANIFEST_HASH"],
                constraints=SIGNATURES, dimensions=sorted(DIMENSIONS),
                dependencies={"solve": ["NumPy"], "model": ["NumPy", "cadquery-ocp-novtk 8"]},
                files=["input.json", "result.json", "manifest.json", "rNN/"],
                guide="examples/sketchsolve/README.md", example="examples/sketchsolve/flange.json",
                counterexample="examples/sketchsolve/conflict.json")


def _render(request):
    require(type(request) is dict and "tree" in request, "build requires a feature tree template")
    report, trees = analyze(request)
    report["tool"] = "sketchsolve build"
    if report["status"] == "SOLVED":
        report["status"] = "BUILT"
    files = {"input.json": _json(request)}
    report["models"] = {}
    for index, row in enumerate(report["revisions"]):
        key = row["id"]
        if key not in trees:
            continue
        measured, contents = featuretree.render(trees[key])
        require(measured["status"] == "BUILT" and
                measured["input_sha256"] == row["tree_input_sha256"],
                "unexpected featuretree calculation")
        directory = f"r{index:02d}"
        files.update({directory + "/" + name: data for name, data in contents.items()})
        report["models"][key] = dict(directory=directory, **{field: measured[field] for field in
            ("geometry", "readback", "input_sha256", "manifest_sha256", "native_status",
             "native_sha256", "step_sha256")})
    files["result.json"] = _json(report)
    files["manifest.json"] = _json(dict(schema=1, generator="sketchsolve.v1", version=__version__,
                                        files={name: _digest(blob) for name, blob in files.items()}))
    report["manifest_sha256"] = _digest(files["manifest.json"])
    return report, files


def build(request, *, out):
    """Write a new design. Failed revisions retain diagnostics but cannot emit a model."""
    root = Path(out)
    if root.exists() or root.is_symlink() or root.is_junction():
        raise FileExistsError("choose a new sketchsolve directory")
    report, files = _render(request)
    _write(root, files)
    return report


def verify(directory, *, expect_sha256):
    """Re-solve and re-export every revision. A faithful replay preserves any failure."""
    root = Path(directory)
    _regular(root, True)
    for name in ("input.json", "manifest.json"):
        _regular(root/name)
    require(type(expect_sha256) is str and
            _digest(artifacts._read(root/"manifest.json", 65536)) == expect_sha256.lower(),
            "wrong sketchsolve manifest SHA-256")
    report, files = _render(_read(root/"input.json"))
    # Derive the inventory from a fresh computation, not a manifest on disk.
    folders = sorted({Path(name).parent for name in files})
    for folder in folders:
        _regular(root/folder, True)
        expected = {Path(name).name for name in files if Path(name).parent == folder}
        if folder == Path("."):
            expected.update(p.name for p in folders if p != folder)
        require({p.name for p in (root/folder).iterdir()} == expected, "unexpected sketchsolve inventory")
    for name, data in files.items():
        path = root/name
        _regular(path)
        require(path.stat().st_size == len(data) and path.read_bytes() == data, "changed " + name)
    return dict(report, tool="sketchsolve verify", verified=True,
                status="OK" if report["status"] == "BUILT" else report["status"])
