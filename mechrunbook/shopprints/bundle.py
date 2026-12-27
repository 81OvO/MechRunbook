"""Pin both design intent and the actual imported STEP files for independent replay."""
import csv
from math import dist, isclose
from io import StringIO
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from ..assembly.engine import _stable
from ..solid.bundle import _kernel, shape
from ..solid.spec import require
from .audit import examine
from .intent import measure, validate
from .sheet import draw

LIMIT = 64*1024*1024


def header(op):
    return dict(schema=1, version=__version__, tool="shopprints "+op, units="mm", native_status="NOT_RUN",
                manufacturing_status="UNVERIFIED",
                engineering_release=False, manufacturing_release=False, safety_release=False)


def _data(source):
    if type(source) is bytes:
        require(0<len(source)<=LIMIT, "expected 1 byte to 64 MiB per file")
        return source
    _regular(Path(source))
    return artifacts._read(Path(source),LIMIT)


def survey(source):
    """Measure an arbitrary local STEP file before specifying any drawing features."""
    _kernel()
    from . import brep
    data = _data(source)
    from .slots import recognize
    obj,products = brep.load(data,named=True)
    faces=list(brep.surfaces(obj))
    stock = brep.stock(obj)
    for row,(name,_) in zip(stock["bodies"],products,strict=True):
        row["product"]=name
    return dict(header("survey"),status="MEASURED",sha256=_digest(data),**stock,
                surfaces=[r for r,_ in faces],slots=recognize(obj,faces,stock["bounds_mm"]),scope="Nominal STEP geometry only")


def _sources(request,base_dir,sources):
    root=Path(base_dir)
    provided=sources if sources is not None else {}
    parts={"exchange":request["exchange"]} if "exchange" in request else request["parts"]
    needed={key for key,obj in parts.items() if "step" in obj}
    require(type(provided) is dict and provided.keys()<=needed, "unexpected supplied STEP")
    inputs, total = {},0
    for key,spec in parts.items():
        if key not in needed:
            continue
        if key in provided:
            require(type(provided[key]) is bytes,"sources must provide raw STEP bytes")
            content=_data(provided[key])
        else:
            file=root/spec["step"]
            require(file.resolve().is_relative_to(root.resolve()), "STEP outside request directory")
            content=_data(file)
        require(_digest(content)==spec["sha256"], "STEP digest mismatch for "+key)
        total+=len(content)
        require(total<=128*1024*1024, "combined STEP exceeds 128 MiB")
        inputs[key]=content
    return inputs


def _part(i):
    return f"part-{i:03}.step"


def _exchange(req,blob):
    """Match named assembly occurrences in world space. Never assume STEP traversal order."""
    from . import brep
    _,items=brep.load(blob,named=True)
    products=dict(items)
    require(None not in products and len(products)==len(items), "missing or ambiguous product names")
    objects,stocks,bodies,fingerprints={},{},{},{}
    for item in req["instances"]:
        names=item["products"]
        require(all(name in products for name in names) and len(set(names))==len(names),
                "missing or already assigned product")
        body=brep.compound([products.pop(name) for name in names])
        m=brep.stock(body)
        for field in ("bounds_mm","centroid_mm"):
            if field in item:
                if field=="bounds_mm":
                    actual=m[field]
                else:
                    actual=[sum(b["volume_mm3"]*b[field][i] for b in m["bodies"])/m["volume_mm3"] for i in range(3)]
                require(dist(actual,item[field])<=2e-5,"STEP occurrence "+field+" mismatch")
        if "volume_mm3" in item:
            require(isclose(m["volume_mm3"], item["volume_mm3"],rel_tol=1e-7,abs_tol=1e-6),
                    "STEP occurrence volume mismatch")
        key=item["part"]
        areas=sorted(row["area_mm2"] for row,_ in brep.surfaces(body))
        if key in stocks:
            other=stocks[key]
            require(other["solids"]==m["solids"] and other["faces"]==m["faces"] and
                    isclose(other["volume_mm3"],m["volume_mm3"],rel_tol=1e-7) and
                    all(isclose(x,y,rel_tol=1e-7,abs_tol=1e-6) for x,y in zip(areas,fingerprints[key])),
                    "inconsistent BOM group")
        else:
            objects[key]=body
            fingerprints[key]=areas
            stocks[key]=dict(m,file="assembly.step",sha256=req["exchange"]["sha256"])
        bodies[item["id"]]=body
    require(not products,"unassigned STEP products")
    return objects,stocks,bodies


def _prepare(req,base_dir,sources):
    validate(req)
    raw=_json(req)
    require(len(raw)<=1048576, "canonical input larger than 1 MiB")
    # The same feature labels, balloon numbers and OCCT import order on a sorted replay.
    req=artifacts.decode(raw)
    files={"input.json":raw}
    supplied=_sources(req,base_dir,sources)
    k=_kernel()
    from . import brep
    objects,stocks,bom={},{},[]
    if "exchange" in req:
        files["assembly.step"]=supplied["exchange"]
        objects,stocks,bodies=_exchange(req,files["assembly.step"])
    for i,(key,spec) in enumerate(req["parts"].items(),1):
        if "exchange" in req:
            continue
        if "solid" in spec:
            obj=shape(spec["solid"])
            blob=_stable(k.step_bytes(obj))
            k.round_trip(obj,blob)
        else:
            blob=supplied[key]
        model=objects[key]=brep.load(blob)
        files[_part(i)]=blob
        stocks[key]=dict(brep.stock(model), file=_part(i),sha256=_digest(blob))
    for i,(key,spec) in enumerate(req["parts"].items(),1):
        ids=[r["id"] for r in req.get("instances",[]) if r["part"]==key]
        bom.append(dict(item=i,part=key,quantity=len(ids) or 1,instances=ids,revision=req["revision"],
                        material=spec.get("material","-"),volume_each_mm3=stocks[key]["volume_mm3"],
                        sha256=stocks[key]["sha256"]))
    if "exchange" not in req:
        bodies=brep.compose(objects,req.get("instances"))
    compound=brep.compound(bodies.values())
    bounds=k.bounds(compound)
    placed={key:brep.stock(s) for key,s in bodies.items()}
    found,dims,issues,pending,coverage,inventory=measure(req,compound,bounds)
    if not req.get("instances") and next(iter(stocks.values()))["solids"]>1:
        pending.append(["MULTISOLID_WITHOUT_INSTANCE_MAP"])
    digest=_digest(raw)
    sheet,drawing,pages=draw(req,digest,bodies,bounds,found,dims,bom,issues,pending,inventory)
    files["sheet.svg"]=sheet.svg()
    require(len(files["sheet.svg"])<=LIMIT,"sheet exceeds review limit")
    checks=examine(files["sheet.svg"])
    issues.extend(checks["issues"])
    files["sheet.dxf"]=sheet.dxf()
    checks["details"]={}
    for tag,page in pages.items():
        files[tag+".svg"]=page.svg()
        files[tag+".dxf"]=page.dxf()
        details=examine(files[tag+".svg"])
        checks["details"][tag]=details
        issues.extend([tag,*item] for item in details["issues"])
    csvfile=StringIO(newline="")
    writer=csv.DictWriter(csvfile,fieldnames=list(bom[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(dict(row,instances=" | ".join(row["instances"])) for row in bom)
    files["bom.csv"]=csvfile.getvalue().encode("utf-8")
    result=dict(header("build"),status="FAIL" if issues else "UNVERIFIED" if pending else "SCREENED",
                revision=req["revision"], drawing=req["drawing"], input_sha256=digest, parts=stocks,
                instances=placed, bom=bom, bounds_mm=bounds, features=found, dimensions=dims,
                projection=drawing, paper=checks, coverage=coverage, issues=issues, pending=pending,
                limitations=["Only supplied dimensions and references are screened.",
                             "Surface and geometric tolerances are design notes, not inspection results.",
                             "Assembly quantities follow the occurrence list. No interference or fit approval.",
                             "Isolated item views identify concealed parts without validating installed visibility.",
                             "A plane section omits features behind the cut. Curves are flattened for plotting.",
                             "Text checks use reserved advances. Confirm fonts, callouts and plotting manually."])
    files["result.json"]=_json(result)
    files["manifest.json"]=_json(dict(schema=1,version=__version__,generator="shopprints.v1",
                                       files={name:_digest(data) for name,data in files.items()}))
    result["manifest_sha256"]=_digest(files["manifest.json"])
    return result,files


def build(request, *, out=None, base_dir=".", sources=None):
    if out is not None:
        require(not (Path(out).exists() or Path(out).is_symlink() or Path(out).is_junction()),"choose a fresh directory")
    result,files=_prepare(request,base_dir,sources)
    if out is not None:
        _write(Path(out),files)
    return result


def audit(request,drawing,*,base_dir=".",sources=None,out=None):
    """Compare actual candidate SVG against the rebuilt design. Retain failures on repair."""
    blob=_data(drawing)
    result,files=_prepare(request,base_dir,sources)
    observation=examine(blob,files["sheet.svg"])
    issues=result["issues"]+observation["issues"]
    report=dict(header("audit"),status="FAIL" if issues else result["status"],issues=issues,
                scope="Main sheet SVG only. Use pinned verify for the entire inventory including isolated views.",
                paper=observation,pending=result["pending"],drawing_sha256=_digest(blob),
                input_sha256=result["input_sha256"],expected_sha256=_digest(files["sheet.svg"]))
    if out is not None:
        _write(Path(out),files)
        report.update(rebuilt_status=result["status"],manifest_sha256=result["manifest_sha256"])
    return report


def verify(folder, *, expect_sha256):
    root=Path(folder)
    _regular(root,True)
    for name in ("manifest.json","input.json"):
        _regular(root/name)
    raw=artifacts._read(root/"manifest.json",1048576)
    require(type(expect_sha256) is str and _digest(raw)==expect_sha256.lower(), "wrong shopprints pin")
    manifest=artifacts.decode(raw)["files"]
    data=artifacts._read(root/"input.json",1048576)
    require(_digest(data)==manifest["input.json"],"changed input")
    req=artifacts.decode(data)
    validate(req)
    sources={}
    if "exchange" in req:
        sources["exchange"]=_data(root/"assembly.step")
        require(_digest(sources["exchange"])==manifest["assembly.step"],"changed assembly STEP")
    for i,(key,spec) in enumerate(sorted(req["parts"].items()),1):
        if "step" in spec:
            data=_data(root/_part(i))
            require(_digest(data)==manifest[_part(i)],"changed STEP evidence")
            sources[key]=data
    result,files=_prepare(req,root,sources)
    require({p.name for p in root.iterdir()}==files.keys(),"unexpected inventory")
    for name,data in files.items():
        path=root/name
        _regular(path)
        require(path.stat().st_size==len(data) and path.read_bytes()==data, "changed "+name)
    return dict(result,tool="shopprints verify",verified=True)

