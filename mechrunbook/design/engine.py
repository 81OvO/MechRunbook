"""One design request, with a common set of dimensions across delivered files."""
from pathlib import Path
import json
import re

from .. import __version__, artifacts
from ..agent.cli import _convert, _digest, _json, _regular, _write
from ..assembly.engine import _compile, _stable
from ..drawing.engine import _rebuild
from ..machine.bundle import _files, normalize, PRICING
from ..machine.expressions import resolve, paths, keys
from ..optimize.cli import _Integer, _Real
from ..solid.bundle import _bundle
from ..solid.spec import fields, identifier, require


LIMIT = 4194304


def _normalize(request):
    fields(request, {"schema", "calculation", "assembly", "sheets"})
    require(type(request["calculation"]) is dict, "expected calculation graph")
    graph = normalize(request["calculation"])
    result = _convert(dict(request, calculation=graph))
    require(type(result["schema"]) is int and result["schema"] == 1, "expected design schema 1")
    require(type(result["assembly"]) is dict and type(result["sheets"]) is dict,
            "expected assembly and sheets")
    if graph.get("mode") == "course":
        for path in paths(result["assembly"]):
            require(not any(PRICING.search(k) for k in keys(path)),
                    "commercial references are excluded in course mode")
    require(len(_json(result)) <= LIMIT, "expanded design exceeds 4 MiB")
    return result


def read(path):
    try:
        raw = artifacts._read(path, LIMIT)
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs,
                         parse_float=_Real, parse_int=_Integer, parse_constant=artifacts._float)
        return _normalize(obj)
    except RecursionError as exc:
        raise ValueError("excessive design nesting") from exc


def _part(recipe):
    # Keep downstream 'solid verify' valid while making separate runs byte-identical.
    result, files = _bundle(recipe)
    files["model.step"] = _stable(files["model.step"])
    result.pop("manifest_sha256")
    result["step_sha256"] = _digest(files["model.step"])
    files["result.json"] = _json(result)
    manifest = json.loads(files["manifest.json"])
    manifest["files"] = {k: _digest(files[k]) for k in manifest["files"]}
    files["manifest.json"] = _json(manifest)
    return files, result


def _produce(request):
    spec = _normalize(request)
    graph = spec["calculation"]
    parts = spec["assembly"].get("parts")
    sheets = spec["sheets"]
    require(type(parts) is dict and parts.keys() == sheets.keys() and 1 <= len(parts) <= 64,
            "each assembly part requires exactly one sheet")
    require(len(set(k.lower() for k in parts)) == len(parts), "part IDs must differ ignoring case")
    for key, sheet in sheets.items():
        identifier(key)
        require(not re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", key),
                "reserved directory name: "+key)
        fields(sheet, {"number", "revision", "title"}, {"notes"})
        require(type(sheet["number"]) is str, "expected a drawing number")
    require(len({s["number"].lower() for s in sheets.values()}) == len(parts), "duplicate drawing number")

    files = {"input.json": _json(spec)}

    def add(folder, rows):
        files.update({folder+"/"+k: v for k, v in rows.items()})

    calculation, math_files = _files(graph, [], None)
    add("calculation", math_files)
    env = dict(calculation["nodes"], requirements=graph["requirements"], inputs=graph["inputs"])
    assy = resolve(spec["assembly"], env)
    assembly, assembly_files = _compile(assy)
    add("assembly", assembly_files)
    index = {}
    for key, definition in sorted(assy["parts"].items()):
        recipe = definition["solid"]
        try:
            objects, solid = _part(recipe)
            drawing, measured = _rebuild(dict(sheets[key], schema=1, solid=recipe))
        except Exception as exc:
            raise ValueError(f"part {key}: {exc}") from exc
        item = assembly["parts"][key]
        require(item["volume_mm3"] == solid["volume_mm3"], "assembly volume changed: "+key)
        require(all(abs((hi-lo)-size) < 1e-5 for lo, hi, size in
                    zip(item["bounds_mm"], item["bounds_mm"][3:], measured["size_mm"])),
                "sheet dimensions changed: "+key)
        add("parts/"+key, objects)
        add("drawings/"+key, drawing)
        index[key] = dict(number=sheets[key]["number"], revision=sheets[key]["revision"],
                          quantity=item["quantity"], instances=item["instances"],
                          volume_mm3=item["volume_mm3"], size_mm=measured["size_mm"],
                          solid_input_sha256=_digest(objects["input.json"]))
    issues = [dict(stage=stage, detail=issue) for stage, r in
              (("calculation", calculation), ("assembly", assembly)) for issue in r["issues"]]
    passed = calculation["status"] == assembly["status"] == "PASS"
    result = dict(schema=1, version=__version__, status="PASS" if passed else "FAIL", mode=graph["mode"],
                  issues=issues, engineering_release=False, continuous_check=False, native_status="NOT_RUN",
                  calculation_status=calculation["status"], assembly_status=assembly["status"],
                  requirements_sha256=_digest(_json(graph["requirements"])),
                  references=sorted(set(paths(spec["assembly"]))), sheets=index,
                  part_count=len(parts), instance_count=len(assy["nodes"]),
                  mass_kg=assembly["mass_kg"], dof=assembly["motion"]["dof"],
                  samples=len(assembly["motion"]["frames"]), order=assembly["collision"]["order"])
    files["result.json"] = _json(result)
    files["manifest.json"] = _json(dict(schema=1, generator="design.v1", version=__version__,
                                        files={k: _digest(v) for k, v in files.items()}))
    result["manifest_sha256"] = _digest(files["manifest.json"])
    return result, files


def run(request, *, out=None):
    """Build every component in memory before opening a fresh output directory."""
    if out is not None:
        root = Path(out)
        if root.exists() or root.is_symlink() or root.is_junction():
            raise FileExistsError(f"choose a new directory: {root}")
    result, files = _produce(request)
    if out is not None:
        _write(root, files)
    return result


def verify(out, *, expect_sha256=None):
    """Rebuild from the root input only, including all nested manifests and drawings."""
    root = Path(out)
    _regular(root, True)
    _regular(root/"input.json")
    _regular(root/"manifest.json")
    if expect_sha256 is not None:
        require(type(expect_sha256) is str and
                _digest(artifacts._read(root/"manifest.json", 1024*1024)) == expect_sha256.lower(),
                "design manifest digest mismatch")
    result, files = _produce(read(root/"input.json"))
    contents = {}
    for name in files:
        for pos, item in enumerate(name.split("/")):
            contents.setdefault("/".join(name.split("/")[:pos]), set()).add(item)
    for folder, expected in sorted(contents.items()):
        path = root/folder
        _regular(path, True)
        require({p.name for p in path.iterdir()} == expected, "unexpected entries in "+str(path))
    for name, blob in files.items():
        path = root/name
        _regular(path)
        require(path.stat().st_size == len(blob) and path.read_bytes() == blob, "rebuild mismatch: "+name)
    return dict(result, verified=True)
