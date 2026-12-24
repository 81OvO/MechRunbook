"""Reconstruct an assembly, including failed design attempts, from one local request."""
import csv
import io
import math
from pathlib import Path
import re

from .. import __version__, solid
from ..agent.cli import _digest, _json, _read, _regular, _write
from ..machine.expressions import number
from ..solid.spec import identifier, fields, require


def _stable(data):
    # Stabilize OCCT's process-global serials before publication. Keep each
    # product suffix and each instance distinct. Leave all entity references intact.
    data = re.sub(rb"(?<=FILE_NAME\('Open CASCADE Shape Model',')"
                  rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?=')", b"2000-01-01T00:00:00", data, count=1)
    data = re.sub(rb"('Open CASCADE STEP translator [0-9.]+ )\d+((?:\.\d+)*')",
                  rb"\g<1>1\g<2>", data)
    serial = iter(range(1, 65))
    return re.sub(rb"(NEXT_ASSEMBLY_USAGE_OCCURRENCE\(')\d+'",
                  lambda m: m[1]+str(next(serial)).encode("ascii")+b"'", data)


def _export(bodies, poses, stored):
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    from ..solid import kernel as k
    from .collision import place

    product = TopoDS_Compound()
    maker = BRep_Builder()
    maker.MakeCompound(product)
    targets = []
    for name in sorted(bodies):
        obj = place(bodies[name], poses[name])
        maker.Add(product, obj)
        targets.append(k.metrics(obj))
    data = _stable(k.step_bytes(product))
    if stored is not None:
        _regular(stored)
        require(abs(stored.stat().st_size-len(data)) < 8192, "STEP size mismatch")
        saved = stored.read_bytes()
        require(saved == data, "assembly STEP differs from reconstruction")
        data = saved
    reader = k.STEPControl_Reader()
    require(reader.ReadStream("assembly.step", io.BytesIO(data)) == k.IFSelect_RetDone
            and reader.TransferRoots() == 1, "assembly STEP transfer failed")
    shapes = list(k.subshapes(reader.OneShape(), k.TopAbs_SOLID))
    require(len(shapes) == len(targets), "assembly STEP count mismatch")
    for obj in shapes:
        metrics = k.metrics(k.one_solid(obj))
        matches = [i for i, t in enumerate(targets)
                   if math.isclose(metrics["volume_mm3"], t["volume_mm3"], rel_tol=1e-7)
                   and math.dist(metrics["bounds_mm"], t["bounds_mm"]) <= 1e-5
                   and math.dist(metrics["centroid_mm"], t["centroid_mm"]) <= 1e-5]
        require(matches, "unexpected solid in assembly STEP")
        targets.pop(matches[0])
    return data


def _compile(req, stored=None):
    from .motion import solve
    fields(req, {"schema", "parts", "nodes", "relations", "drives", "expected_dof",
                 "sequence", "contacts", "clearance_mm"})
    require(type(req["schema"]) is int and req["schema"] == 1, "expected schema 1")
    nodes, parts = req["nodes"], req["parts"]
    require(type(nodes) is list and 1 <= len(nodes) <= 64, "use 1 to 64 assemblies or parts")
    require(type(parts) is dict and 1 <= len(parts) <= len(nodes), "expected part definitions")
    instances = {}
    for node in nodes:
        require(type(node) is dict, "expected instance")
        key = identifier(node.get("id"))
        require(key not in instances, "duplicate instance "+key)
        instances[key] = identifier(node.get("part"))
    require(set(instances.values()) == parts.keys(), "parts and referenced part IDs must match")
    motion = solve(nodes, req["relations"], req["drives"], req["expected_dof"])
    frames = motion["frames"]
    require(len(frames) <= 128, "limit assembly runs to 128 samples")
    canonical = _json(req)
    require(len(canonical) <= 1048576, "expanded input exceeds 1 MiB")
    try:
        from . import collision
        from ..solid import kernel
    except (ImportError, OSError) as exc:
        raise ValueError("assembly requires the optional OCP geometry dependency") from exc
    args = req["sequence"], req["contacts"], req["clearance_mm"]
    collision.validate(list(instances), *args)
    catalog, models = {}, {}
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["part", "quantity", "volume_mm3_each", "density_kg_m3", "mass_kg_each",
                     "mass_kg_total", "instances"])
    for key, definition in sorted(parts.items()):
        fields(definition, {"solid", "density_kg_m3"})
        rho = number(definition["density_kg_m3"])
        require(0 < rho <= 1e7, "positive density required for "+key)
        try:
            models[key] = solid.shape(definition["solid"])
            metrics = kernel.metrics(models[key])
        except Exception as exc:
            raise ValueError(f"part {key}: {exc}") from exc
        names = sorted(i for i, p in instances.items() if p == key)
        mass = metrics["volume_mm3"]*rho*1e-9
        catalog[key] = dict(**metrics, instances=names, density_kg_m3=rho, quantity=len(names),
                            mass_kg=mass, total_mass_kg=mass*len(names))
        writer.writerow([key, len(names), metrics["volume_mm3"], rho, mass, mass*len(names), " ".join(names)])
    bodies = {i: models[p] for i, p in instances.items()}
    files = {"input.json": canonical, "bom.csv": buffer.getvalue().encode("ascii")}
    checks = dict(order=[], issues=[], pairs=[], evaluated=False)
    if frames:
        checks = collision.check(bodies, frames, *args)
        checks["evaluated"] = True
        try:
            files["assembly.step"] = _export(bodies, frames[0]["poses"],
                                             stored/"assembly.step" if stored else None)
        except Exception as exc:
            raise ValueError(f"assembly snapshot: {exc}") from exc
    issues = motion["issues"] + checks["issues"]
    result = dict(schema=1, version=__version__, status="FAIL" if issues or not frames else "PASS",
                  engineering_release=False, native_status="NOT_RUN", continuous_check=False,
                  ocp=kernel.OCP.__version__, snapshot_frame=0 if frames else None,
                  mass_kg=math.fsum(item["total_mass_kg"] for item in catalog.values()),
                  parts=catalog, motion=motion, collision=checks, issues=issues)
    files["result.json"] = _json(result)
    files["manifest.json"] = _json(dict(schema=1, generator="assembly.v1", version=__version__,
                                        files={k: _digest(v) for k, v in files.items()}))
    result["manifest_sha256"] = _digest(files["manifest.json"])
    return result, files


def run(request, *, out=None):
    """Solve in memory or preserve the complete diagnostic package in a new folder."""
    if out is not None:
        folder = Path(out)
        if folder.exists() or folder.is_symlink() or folder.is_junction():
            raise FileExistsError(f"choose a new folder: {out}")
    result, files = _compile(request)
    if out is not None:
        _write(folder, files)
    return result


def verify(out, *, expect_sha256=None):
    """Repeat motion, collision, sequence and export checks, preserving a failed verdict."""
    root = Path(out)
    _regular(root, True)
    _regular(root/"input.json")
    _regular(root/"manifest.json")
    if expect_sha256 is not None:
        require(type(expect_sha256) is str and (root/"manifest.json").stat().st_size <= 4096
                and _digest((root/"manifest.json").read_bytes()) == expect_sha256.lower(),
                "manifest differs from pinned SHA-256")
    result, files = _compile(_read(root/"input.json"), root)
    require({p.name for p in root.iterdir()} == files.keys(), "unexpected file set")
    for name, blob in files.items():
        p = root/name
        _regular(p)
        require(p.stat().st_size == len(blob) and p.read_bytes() == blob, "rebuild mismatch: "+name)
    return dict(result, verified=True)
