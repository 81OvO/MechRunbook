"""Build and replay a portable drawing set without trusting its manifest."""
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

from .. import artifacts
from .engine import build, normalize

COMMON = ("input.json", "results.json", "bom.csv", "inspection.csv", "welds.csv", "base.svg", "manifest.json")
WELDED = COMMON + ("rib.svg", "assembly.svg")


def read(path):
    try:
        return artifacts.decode(artifacts._read(path, 65536), decimal=True)
    except RecursionError as exc:
        raise ValueError("excessive input nesting") from exc


def _json(data):
    return (json.dumps(data, sort_keys=True, allow_nan=False, indent=2)+"\n").encode("ascii")


def _csv(keys, rows):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=keys)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def package(request):
    from .drawing import render

    spec = normalize(request)
    result = build(spec)
    sheets = render(spec, result)
    if set(sheets) != set(result["sheets"]):
        raise ValueError("missing or unexpected drawing")
    welds = [dict(assembly=result["assembly"], revision=result["revision"], **row) for row in result["welds"]]
    files = {
        "input.json": _json(spec),
        "results.json": _json(result),
        "bom.csv": _csv(list(result["bom"][0]), result["bom"]),
        "inspection.csv": _csv(list(result["inspection"][0]), result["inspection"]),
        "welds.csv": _csv(("assembly", "revision", "id", "rib", "side", "x_mm", "z_mm", "leg_mm", "length_mm"), welds),
        **{name: sheet.encode("utf-8") for name, sheet in sheets.items()},
    }
    files["manifest.json"] = _json(dict(schema=1, generator="manufacture.plate.v1",
                                        drawing=result["drawing"], revision=result["revision"],
                                        files={k:sha256(v).hexdigest() for k,v in files.items()}))
    return result, files


def export(request: dict) -> dict[str, bytes]:
    """Render the complete package in memory. The manifest is last in insertion order."""
    return package(request)[1]


def replay(folder):
    folder = Path(folder)
    if folder.is_symlink() or folder.is_junction() or not folder.is_dir():
        raise ValueError("expected a local manufacture directory")
    if {p.name for p in folder.iterdir()} not in (set(COMMON), set(WELDED)):
        raise ValueError("wrong file set for manufacture")
    for path in folder.iterdir():
        if path.is_symlink() or path.is_junction() or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError(f"expected a unique regular file: {path.name}")
    result, files = package(read(folder/"input.json"))
    if set(files) != {p.name for p in folder.iterdir()}:
        raise ValueError("wrong file set for this design")
    for name, expected in files.items():
        path = folder/name
        if path.stat().st_size != len(expected) or path.read_bytes() != expected:
            raise ValueError(f"recomputed output differs: {name}")
    return result, files


def verify(folder) -> dict:
    """Rebuild all files for the enclosed input and return the matching design."""
    return replay(folder)[0]
