"""Stage a flat, explicitly listed model set, with a digest checked on both copies."""

from hashlib import sha256
from pathlib import Path
import re

from .validation import fields, identifier, local, model_name, number, require


MAX_BYTES = 1 << 30


def _stream(src, budget, target=None):
    h = sha256()
    size = 0
    with src.open("rb") as source:
        while chunk := source.read(1024*1024):
            size += len(chunk)
            require(size <= budget, "model set exceeds 1 GiB")
            h.update(chunk)
            if target is not None:
                target.write(chunk)
    require(size > 0, f"empty model {src.name}")
    return h.hexdigest(), size


def read_set(folder, entry, parts):
    source = local(folder)
    require(source.is_dir(), "missing local model directory")
    require(isinstance(parts, (list, tuple)) and 1 <= len(parts) <= 1023,
            "expected 1 to 1023 explicitly listed parts")
    names = [model_name(entry, assembly=True), *(model_name(p) for p in parts)]
    require(len(set(n.lower() for n in names)) == len(names), "duplicate model name")
    files, total = [], 0
    for name in names:
        file = local(source/name)
        require(file.parent == source and file.is_file(), f"missing local file {name}")
        require(file.stat().st_size <= MAX_BYTES-total, "model set exceeds 1 GiB")
        digest, length = _stream(file, MAX_BYTES-total)
        total += length
        files.append(dict(name=name, sha256=digest))
    return dict(entry=entry, files=files), total


def _driver(op, obj):
    if obj is None:
        require(op != "drive", "drive needs a global variable and ordered values")
        return None
    require(op in ("drive", "interference"), f"{op} does not accept a driver")
    fields(obj, "name", "unit", "values")
    unit = obj["unit"]
    require(unit in ("deg", "mm", "scalar"), "expected deg, mm or scalar")
    values = obj["values"]
    require(type(values) is list and 1 <= len(values) <= 512, "expected 1 to 512 positions")
    return dict(name=identifier(obj["name"]), unit=unit,
                values=[number(v, "driver value", -1e6, 1e6) for v in values])


def validate_assembly(op, request, base, out):
    fields({"driver": None, **request}, "schema", "source_dir", "assembly", "driver")
    driver = _driver(op, request.get("driver"))
    doc = request["assembly"]
    fields(doc, "entry", "files")
    entry = model_name(doc["entry"], assembly=True)
    files = doc["files"]
    require(type(files) is list and 2 <= len(files) <= 1024, "expected 2 to 1024 files")
    parts, expected = [], {}
    for f in files:
        fields(f, "name", "sha256")
        name = model_name(f["name"], assembly=f["name"] == entry)
        require(name not in expected, "duplicate model name")
        digest = f["sha256"]
        require(type(digest) is str and re.fullmatch("[0-9a-f]{64}", digest),
                "expected lowercase SHA-256")
        expected[name] = digest
        if name != entry:
            parts.append(name)
    require(entry in expected, "entry not in the file set")
    raw_dir = request["source_dir"]
    require(type(raw_dir) is str and raw_dir.strip(), "source_dir is required")
    source = local(Path(base)/raw_dir)
    require(not out.is_relative_to(source), "keep the job outside the source directory")
    assembly, size = read_set(source, entry, parts)
    for f in assembly["files"]:
        require(expected[f["name"]] == f["sha256"], f"digest mismatch for {f['name']}")
    return source, dict(schema=1, operation=op, assembly=assembly, driver=driver), size


def copy_set(source, folder, assembly):
    folder.mkdir()
    left = MAX_BYTES
    for f in assembly["files"]:
        name = f["name"]
        path = local(source/name)
        require(path.parent == source and path.is_file(), "source changed")
        target = folder/name
        with target.open("xb") as stream:
            digest, length = _stream(path, left, stream)
        require(digest == f["sha256"], f"source changed while copying {name}")
        require(_stream(target, left) == (digest, length), f"could not verify {name}")
        left -= length
