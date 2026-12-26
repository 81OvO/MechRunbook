"""Deterministic, content-addressed drawing and mass ledger."""
from pathlib import Path
from .. import artifacts, __version__
from ..agent.cli import _digest, _json, _regular, _write
from ..solid.spec import require
from .design import design
from .sheet import sheet


def read(path):
    return artifacts.decode(artifacts._read(path,65536))


def render(request):
    report = design(request)
    csv = ["part,quantity,volume_each_mm3,subtotal_kg"]
    for name, row in report["parts"].items():
        csv.append(f'{name},{row["qty"]},{row["volume_mm3"]:.9f},{row["subtotal_kg"]:.9f}')
    files = {"input.json":_json(request), "result.json":_json(report),
             "bridge.json":_json(request["model"]), "section.svg":sheet(request,report),
             "bom.csv":("\n".join(csv)+"\n").encode()}
    files["manifest.json"] = _json(dict(schema=1,version=__version__,generator="bridge.v1",
                                        files={n:_digest(b) for n,b in files.items()}))
    report["manifest_sha256"] = _digest(files["manifest.json"])
    return report, files


def build(request, *, out=None):
    report, files = render(request)
    if out is not None:
        root=Path(out)
        require(not (root.exists() or root.is_symlink() or root.is_junction()), "choose a fresh directory")
        _write(root, files)
    return report


def verify(folder, *, expect_sha256):
    root = Path(folder)
    _regular(root,True)
    for name in ("manifest.json","input.json"):
        _regular(root/name)
    require(type(expect_sha256) is str and
            _digest(artifacts._read(root/"manifest.json",65536)) == expect_sha256.lower(),
            "wrong bridge manifest pin")
    report, files = render(read(root/"input.json"))
    require({p.name for p in root.iterdir()} == files.keys(), "unexpected inventory")
    for name, content in files.items():
        target = root/name
        _regular(target)
        require(target.stat().st_size==len(content) and target.read_bytes()==content,
                "rebuilt content does not match " + name)
    return dict(report, verified=True)
