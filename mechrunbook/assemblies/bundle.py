"""Content-pinned build and byte-exact offline replay."""

from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _read, _regular, _write
from ..solid.bundle import _kernel
from ..solid.spec import require
from . import _report
from .model import validate


def _render(request, *, full=False):
    source = _json(request)
    require(len(source) <= 1048576, "canonical input exceeds 1 MiB")
    validate(request)
    # The public API may receive dictionaries in any insertion order. Run
    # every phase (including failure collection) in the stored key order.
    request = artifacts.decode(source)
    k = _kernel()
    from .revision import run

    files, rounds, prior = {"input.json": source}, [], None
    for i, revision in enumerate(request["revisions"], 1):
        summary, items, prior = run(request, revision, i, prior, full)
        files.update(items)
        rounds.append(summary)
        require(sum(map(len, files.values())) <= 128 * 1024 * 1024, "assembly package exceeds 128 MiB")
    failed = [r["revision"] for r in rounds if r["status"] == "FAIL"]
    result = dict(_report("build"), status="FAIL" if failed else "OK", last_status=rounds[-1]["status"],
                  input_sha256=_digest(source), ocp=k.OCP.__version__, failed_revisions=failed,
                  rounds=rounds)
    files["result.json"] = _json(result)
    files["manifest.json"] = _json(dict(schema=1, version=__version__, generator="assemblies.v1",
                                        files={n: _digest(b) for n, b in files.items()}))
    return dict(result, manifest_sha256=_digest(files["manifest.json"])), files


def build(request, *, out=None):
    if out is not None:
        root = Path(out)
        require(not (root.exists() or root.is_symlink() or root.is_junction()), "choose a new directory")
    result, files = _render(request)
    if out is not None:
        _write(root, files)
    return result


def verify(root, *, expect_sha256):
    root = Path(root)
    _regular(root, True)
    for name in ("manifest.json", "input.json"):
        _regular(root / name)
    data = artifacts._read(root / "manifest.json", 65536)
    require(type(expect_sha256) is str and _digest(data) == expect_sha256.lower(), "wrong manifest pin")
    manifest = artifacts.decode(data)
    require(type(manifest) is dict and manifest.get("version") == __version__ and
            manifest.get("generator") == "assemblies.v1" and type(manifest.get("files")) is dict and
            manifest["files"].get("input.json") == _digest(artifacts._read(root / "input.json", 1048576)),
            "wrong assembly source or version")
    result, rebuilt = _render(_read(root / "input.json"), full=True)
    require({p.name for p in root.iterdir()} == rebuilt.keys(), "unexpected assembly file set")
    for name, blob in rebuilt.items():
        target = root / name
        _regular(target)
        require(target.stat().st_size == len(blob) and target.read_bytes() == blob,
                "recomputed output differs: " + name)
    return dict(result, tool="assemblies verify", verified=True, full_rebuild=True)
