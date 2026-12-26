"""Strict JSON transport and replay of a study from its original inputs."""

from hashlib import sha256
import json
import math
from pathlib import Path
import sys

from .. import __version__
from ..review_cli import _number, _unique
from .study import BACKEND, LIMITATIONS, UNITS, digest, encoded, solve


def register(commands):
    group = commands.add_parser("fem3d", allow_abbrev=False, help="mesh and solve solid TET4 studies")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    run = ops.add_parser("solve", allow_abbrev=False)
    run.add_argument("source", help="JSON file, or - for stdin")
    run.add_argument("--step", help="explicit local STEP file with pinned bytes")
    run.add_argument("--out", help="new directory for the original input and complete fields")
    run.add_argument("--expect-sha256", help="digest of the original JSON bytes")
    check = ops.add_parser("verify", allow_abbrev=False)
    check.add_argument("folder")
    check.add_argument("--expect-sha256", required=True, help="independent digest of original JSON bytes")
    check.add_argument("--expect-manifest-sha256", help="digest of the original manifest bytes")
    diff = ops.add_parser("compare", allow_abbrev=False)
    diff.add_argument("old")
    diff.add_argument("new")
    diff.add_argument("--old-sha256", required=True)
    diff.add_argument("--new-sha256", required=True)


def tools():
    return dict(tool="fem3d tools", schema=1, version=__version__, status="OK",
                api="mechrunbook.fem3d.solve(request, *, step_bytes=None)", solver=BACKEND,
                guide="examples/fem3d/README.md", example="examples/fem3d/axial.json",
                commands=["solve INPUT [--step FILE] [--expect-sha256 HEX] [--out NEW]",
                          "verify DIR --expect-sha256 HEX [--expect-manifest-sha256 HEX]",
                          "compare OLD NEW --old-sha256 HEX --new-sha256 HEX"],
                dependencies=["NumPy", "SciPy", "Gmsh for holed_box and step"],
                geometry=["box", "holed_box", "step", "tet4"], units=UNITS.copy(), frame="world",
                limits=dict(nodes=12000, elements=60000, element_frames=300000, modes=12),
                exit_codes={"0": "tools or scoped solution", "1": "failed criterion",
                            "2": "input, replay or execution error", "3": "unverified"},
                native_status="NOT_RUN", engineering_release=False, safety_release=False,
                limitations=LIMITATIONS.copy())


def _read(path, *, stdin=False):
    limit = 64*1024**2
    if stdin:
        raw = sys.stdin.buffer.read(limit+1)
    else:
        with Path(path).open("rb") as f:
            raw = f.read(limit+1)
    if not raw or len(raw) > limit:
        raise ValueError("expected nonempty input of at most 64 MiB")
    return raw


def _request(raw, pin):
    if pin is not None and sha256(raw).hexdigest() != pin.lower():
        raise ValueError("request digest mismatch")
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique,
                          parse_float=_number, parse_constant=_number)
    except RecursionError as exc:
        raise ValueError("excessive JSON nesting") from exc


def _compute(raw, pin, step, *, export):
    request = _request(raw, pin)
    result = solve(request, step_bytes=step)
    fields = result.pop("fields")
    result.update(tool="fem3d solve", request_sha256=sha256(raw).hexdigest())
    files = {}
    if export:
        files = {"input.json": raw, "summary.json": encoded(result), "fields.json": encoded(fields)}
        if step is not None:
            files["model.step"] = step
        manifest = dict(schema=1, solver=BACKEND, version=__version__, revision=request["revision"],
                        files={k: sha256(v).hexdigest() for k, v in files.items()})
        files["manifest.json"] = encoded(manifest)
        result["manifest_sha256"] = sha256(files["manifest.json"]).hexdigest()
    return request, result, files


def _verify(folder, pin, manifest_pin=None):
    base = Path(folder)
    if base.is_symlink() or base.is_junction() or not base.is_dir():
        raise ValueError("expected a regular study directory")
    for path in base.iterdir():
        if path.is_symlink() or path.is_junction() or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("expected unique regular files in study directory")
    step = _read(base/"model.step") if (base/"model.step").exists() else None
    request, result, files = _compute(_read(base/"input.json"), pin, step, export=True)
    if manifest_pin is not None and result["manifest_sha256"] != manifest_pin.lower():
        raise ValueError("manifest digest mismatch")
    if {p.name for p in base.iterdir()} != set(files):
        raise ValueError("unexpected or missing study files")
    for name, data in files.items():
        path = base/name
        if path.stat().st_size != len(data) or path.read_bytes() != data:
            raise ValueError(f"stale or changed study file on recomputation: {name}")
    return request, dict(result, tool="fem3d verify", replay="MATCH")


def _geometry_changes(a, b):
    """Detect a physical change without relying on numbering, tessellation or STEP metadata.

    Matching integral properties cannot prove shape equality. In that case the
    comparison is inconclusive and needs independently checked geometry.
    """
    def flatten(properties):
        return [v for row in properties["inertia_mm5"] for v in row]

    va, vb = a["volume_mm3"], b["volume_mm3"]
    ia, ib = flatten(a), flatten(b)
    size = max(1., math.sqrt(max(math.hypot(*ia)/va, math.hypot(*ib)/vb)))
    changes = dict(volume=abs(va-vb)/max(va, vb),
                   centroid=math.dist(a["centroid_mm"], b["centroid_mm"])/size,
                   inertia=math.dist(ia, ib)/max(math.hypot(*ia), math.hypot(*ib)))
    if max(changes.values()) <= 1e-9:
        raise ValueError("cannot confirm a geometry change from volume, centroid and inertia")
    return changes


def _compare(args):
    old_spec, old = _verify(args.old, args.old_sha256)
    new_spec, new = _verify(args.new, args.new_sha256)
    def frozen(spec):
        return {k: v for k, v in spec.items() if k not in ("revision", "geometry", "meshes")}
    if digest(frozen(old_spec)) != digest(frozen(new_spec)):
        raise ValueError("comparison changed loads, boundary conditions, material or requirements")
    if old["revision"] == new["revision"] or old_spec["geometry"] == new_spec["geometry"]:
        raise ValueError("comparison requires a new geometry and revision")
    change = _geometry_changes(old["geometry_properties"], new["geometry_properties"])
    before, after = old["levels"][-1], new["levels"][-1]
    delta = {k: after["values"][k]-v for k, v in before["values"].items()
             if v is not None and after["values"][k] is not None}
    return dict(tool="fem3d compare", schema=1, version=__version__, status=new["status"],
                previous=old, current=new, frozen_sha256=digest(frozen(old_spec)),
                normalized_geometry_changes=change,
                change_in_finest_values=delta, mass_change_kg=after["mass_kg"]-before["mass_kg"],
                native_status="NOT_RUN", engineering_release=False, safety_release=False)


def dispatch(args):
    if args.operation == "tools":
        return tools()
    if args.operation == "verify":
        return _verify(args.folder, args.expect_sha256, args.expect_manifest_sha256)[1]
    if args.operation == "compare":
        return _compare(args)
    base = Path(args.out) if args.out is not None else None
    if base is not None and (base.exists() or base.is_symlink()):
        raise ValueError("choose a new output directory")
    raw = _read(args.source, stdin=args.source == "-")
    step = _read(args.step) if args.step is not None else None
    _, result, files = _compute(raw, args.expect_sha256, step, export=base is not None)
    if base is not None:
        base.mkdir(parents=True, exist_ok=False)
        for name, data in files.items():
            with (base/name).open("xb") as f:
                f.write(data)
    return result
