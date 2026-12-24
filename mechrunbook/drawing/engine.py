"""Rebuild the model and its review sheet, including when verifying a bundle."""
from pathlib import Path
import re
import unicodedata

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _read, _regular, _write


def _label(value, label, limit, identifier=False):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError(f"drawing requires printable {label}")
    if identifier and not re.fullmatch(r"[A-Za-z0-9_./-]+", value):
        raise ValueError(f"invalid {label} identifier")
    if sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in value) > limit:
        raise ValueError(f"{label} exceeds {limit} columns")


def _validate(req):
    keys = {"schema", "number", "revision", "title", "solid"}
    if (type(req) is not dict or not keys <= req.keys() <= keys | {"notes"}
            or type(req["schema"]) is not int or req["schema"] != 1 or type(req["solid"]) is not dict):
        raise ValueError("expected drawing schema 1 with number, revision, title and solid")
    _label(req["number"], "number", 20, True)
    _label(req["revision"], "revision", 8, True)
    _label(req["title"], "title", 46)
    notes = req.get("notes", [])
    if type(notes) is not list or len(notes) > 5:
        raise ValueError("provide at most five notes")
    for item in notes:
        _label(item, "note", 46)


def _rebuild(req):
    _validate(req)
    data = _json(req)
    if len(data) > 1048576:
        raise ValueError("expanded drawing input too large")
    from .sheet import sheet
    try:
        from ..solid import shape
        from .projection import project
    except (ImportError, OSError) as exc:
        raise ValueError("drawing requires OCP. See examples/drawing/README.md") from exc
    model = shape(req["solid"])
    try:
        views, measured = project(model)
    except Exception as exc:
        raise ValueError(f"drawing projection failed: {exc}") from exc
    svg = sheet(req, views, measured)
    meta = dict(schema=1, version=__version__, engineering_release=False, units="mm",
                number=req["number"], revision=req["revision"], title=req["title"],
                supplied_notes=req.get("notes", []), measured=measured,
                projection="third-angle", paper_mm=[420, 297], purpose="review")
    files = {"input.json": data, "drawing.svg": svg.encode("utf-8"), "result.json": _json(meta)}
    files["manifest.json"] = _json(dict(schema=1, version=__version__, generator="drawing.v1",
                                        files={k: _digest(v) for k, v in files.items()}))
    return files, measured


def _summary(folder, files, measured, status):
    return dict(status=status, artifact=str(folder/"drawing.svg"),
                manifest_sha256=_digest(files["manifest.json"]), engineering_release=False,
                size_mm=measured["size_mm"], cylinder_faces=len(measured["cylinders"]))


def render(request, out):
    """Publish one fresh review drawing and its evidence."""
    folder = Path(out)
    if folder.exists() or folder.is_symlink() or folder.is_junction():
        raise FileExistsError("choose a new drawing directory")
    files, measured = _rebuild(request)
    _write(folder, files)
    return _summary(folder, files, measured, "RENDERED")


def verify(out, *, expect_sha256=None):
    """Verify the manifest pin, then regenerate and byte-compare every member."""
    folder = Path(out)
    names = {"input.json", "result.json", "manifest.json", "drawing.svg"}
    _regular(folder, True)
    if {p.name for p in folder.iterdir()} != names:
        raise ValueError("expected exactly four regular local drawing files")
    for name in names:
        _regular(folder/name)
    if expect_sha256 is not None and (type(expect_sha256) is not str
            or _digest(artifacts._read(folder/"manifest.json", 4096)) != expect_sha256.lower()):
        raise ValueError("drawing manifest digest mismatch")
    req = _read(folder/"input.json")
    files, measured = _rebuild(req)
    for name, data in files.items():
        if artifacts._read(folder/name, len(data)) != data:
            raise ValueError(f"drawing replay mismatch in {name}")
    return _summary(folder, files, measured, "VERIFIED")
