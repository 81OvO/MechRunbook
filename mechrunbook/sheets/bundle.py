"""Issue reproducible review drawings and verify by full reconstruction."""
import csv
import io
from pathlib import Path

from .. import __version__, artifacts, solid
from ..agent.cli import _digest, _json, _regular, _write
from ..assembly.engine import _stable
from ..machine.graph import digest, encode
from ..solid.spec import require
from . import geometry, plot
from .spec import Audit, assembly_check, part_check, validate

LIMIT = 8*1024*1024


def read(source):
    data = artifacts.decode(artifacts._read(source,LIMIT))
    require(type(data) is dict, "expected JSON object")
    return data


def _csv(fields, rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out,lineterminator="\n")
    writer.writerow(fields)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8-sig")


def _render(spec):
    require(type(spec) is dict and type(spec.get("model")) is dict,"expected drawing set with model")
    raw,ledger = geometry.extract(spec["model"])
    validate(spec,ledger)
    top = Audit("assembly")
    catalog = assembly_check(spec,ledger,top)
    files = {"input.json":encode(spec)}
    require(len(files["input.json"])<=LIMIT,"drawing request exceeds 8 MiB")
    from ..solid import kernel as k
    shapes, results = {}, {}
    for key,item in sorted(raw["parts"].items()):
        sheet, audit = spec["parts"][key], Audit(key)
        body = shapes[key] = solid.shape(item["solid"])
        measured = geometry.measure(body)
        step = _stable(k.step_bytes(body))
        readback = k.round_trip(body,step)
        part_check(sheet,item,ledger["revision"],measured,audit)
        views,section = geometry.views(body,measured,sheet["views"])
        mass = measured["volume_mm3"]*item["density_kg_m3"]*1e-9
        drawing,layout = plot.part(sheet,measured,views,section,mass,audit)
        files["part_"+key+".svg"] = drawing
        files["part_"+key+".step"] = step
        results[key] = dict(status=audit.status(),issues=audit.issues,measured=measured,readback=readback,
                            layout=layout,geometry_sha256=digest(item["solid"]),step_sha256=_digest(step),
                            number=sheet["number"],revision=sheet["revision"],mass_kg=mass)
    measured, views, step = geometry.assembly(ledger,shapes)
    files["assembly.step"] = step
    files["assembly.svg"],layout = plot.assembly(spec["assembly"],measured,views,ledger,spec["parts"],catalog,top)
    files["bill.csv"] = _csv(["item","part","drawing","revision","quantity","mass_kg","instances"],
                            [[item["item"],name,spec["parts"][name]["number"],spec["parts"][name]["revision"],
                              item["quantity"],item["mass_kg"]," ".join(item["instances"])]
                             for name,item in catalog.items()])
    assembly = dict(status=top.status(),issues=top.issues,layout=layout,measured=measured,
                    instances=ledger["instances"],bill=catalog,step_sha256=_digest(step))
    issues = [dict(sheet=name,**issue) for name,row in [("assembly",assembly),*results.items()]
              for issue in row["issues"]]
    failed = any(issue["status"]=="FAIL" for issue in issues)
    result = dict(schema=1,version=__version__,status="FAIL" if failed else "UNVERIFIED" if issues else "PASS",
                  revision=ledger["revision"],model_sha256=ledger["model_sha256"],ocp=k.OCP.__version__,
                  units=ledger["units"],frame=ledger["frame"],world_pose=ledger["world_pose"],
                  parts=results,assembly=assembly,issues=issues,manufacturing_release=False,
                  engineering_release=False,native_status="NOT_RUN",measurements="NOMINAL_GEOMETRY_ONLY",
                  manual_layout_review="REQUIRED",scope="Zero-position sheets. Process and motion require separate checks.")
    files["result.json"] = _json(result)
    files["manifest.json"] = encode(dict(schema=1,generator="sheets.v1",version=__version__,
                                         files={k:_digest(v) for k,v in files.items()}))
    result["manifest_sha256"] = _digest(files["manifest.json"])
    return result, files


def build(request, *, out=None):
    """Build every sheet before opening a fresh output directory. Keep failed checks."""
    if out is not None:
        folder = Path(out)
        if folder.exists() or folder.is_symlink() or folder.is_junction():
            raise FileExistsError("choose a new sheet directory")
    result,files = _render(request)
    if out is not None:
        _write(folder,files)
    return result


def verify(folder, *, expect_sha256=None):
    """Check a trusted pin and reproduce the exact STEP, SVG, BOM and measurement bytes."""
    root = Path(folder)
    _regular(root,True)
    _regular(root/"input.json")
    _regular(root/"manifest.json")
    if expect_sha256 is not None:
        require(type(expect_sha256) is str and
                _digest(artifacts._read(root/"manifest.json",1024*1024)) == expect_sha256.lower(),
                "sheet manifest pin mismatch")
    result, files = _render(read(root/"input.json"))
    require({f.name for f in root.iterdir()} == files.keys(),"unexpected drawing file set")
    for key,value in files.items():
        path = root/key
        _regular(path)
        require(path.stat().st_size == len(value) and path.read_bytes() == value,
                "sheet rebuild mismatch: "+key)
    return dict(result,verified=True)

