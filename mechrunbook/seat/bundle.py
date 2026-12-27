"""Pin drawings, model definitions, imported solids and inspection results together."""
from pathlib import Path
from xml.etree.ElementTree import fromstring

from .. import artifacts, __version__
from ..agent.cli import _digest, _json, _regular, _write
from ..bridge.bundle import read
from ..solid.spec import require
from .model import layout
from .sheets import drawings
from .geometry import exchange
from .audit import compare


def audit(request, sheet):
    reference,_ = drawings(request)
    return compare(reference,sheet)


def render(request):
    r = layout(request)
    records,files = drawings(request)
    # Inspect the serialized, generated SVG text as well as the feature ledger.
    observed = []
    for name in ("plate.svg","assembly.svg"):
        for item in fromstring(files[name]).iter():
            if "data-ref" in item.attrib:
                observed.append(dict(key=item.get("id"), feature=item.get("data-ref"), text=item.text))
    review = compare(records,dict(records,annotations=observed))
    r["drawing"] = review
    geometry = exchange(request["model"],r,files)
    if review["issues"]:
        r["issues"].append("DRAWING")
    if geometry["interference_mm3"]:
        r["issues"].append("STATIC_OVERLAP")
    if r["issues"]:
        r.update(status="FAIL",screening_status="FAIL")
    r["geometry"] = geometry
    csv = ["id,quantity,each_mm3,total_kg,revision,source_sha256"]
    for k,v in r["parts"].items():
        csv.append(f'{k},{v["qty"]},{v["volume_mm3"]:.8f},{v["subtotal_kg"]:.9f},{r["revision"]},{r["input_sha256"]}')
    files.update({"input.json":_json(request), "result.json":_json(r), "bridge.json":_json(request["model"]),
                  "drawing.json":_json(records), "bom.csv":("\n".join(csv)+"\n").encode()})
    files["manifest.json"] = _json(dict(schema=1,version=__version__,generator="seat.v1",
                                        files={n:_digest(b) for n,b in files.items()}))
    r["manifest_sha256"] = _digest(files["manifest.json"])
    return r,files


def build(request, *, out=None):
    r,files = render(request)
    if out is not None:
        root = Path(out)
        require(not (root.exists() or root.is_symlink() or root.is_junction()), "choose a fresh directory")
        _write(root,files)
    return r


def verify(folder, *, expect_sha256):
    root = Path(folder)
    _regular(root,True)
    for name in ("manifest.json","input.json"):
        _regular(root/name)
    require(type(expect_sha256) is str and
            _digest(artifacts._read(root/"manifest.json",65536)) == expect_sha256.lower(),"wrong seat manifest")
    r,files = render(read(root/"input.json"))
    require({p.name for p in root.iterdir()} == files.keys(), "unexpected inventory")
    for name,content in files.items():
        target = root/name
        _regular(target)
        require(target.stat().st_size==len(content) and target.read_bytes()==content,"changed "+name)
    return dict(r,verified=True)
