"""Open only the expected local inputs and replay checks from the original request."""
import csv
import io
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from ..machine.graph import encode
from ..solid.spec import require
from .review import review


LIMIT=8*1024*1024


def read(path):
    data=artifacts.decode(artifacts._read(path,LIMIT))
    require(type(data) is dict,"expected process request")
    return data


def _csv(header,rows):
    out=io.StringIO(newline="")
    writer=csv.writer(out,lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8-sig")


def _render(request):
    result=review(request)
    files={"input.json":encode(request),"result.json":_json(result)}
    require(len(files["input.json"])<=LIMIT,"process request exceeds 8 MiB")
    files["route.csv"]=_csv(
        ["id","kind","target","setup","obstacles","after","local_status","status","issues","choice"],
        [[name,r["kind"],r["target"],r["setup"]," ".join(r["obstacles"])," ".join(r["after"]),
          r["local_status"],r["status"]," ".join(x["reason"] for x in r["issues"]),
          encode(r["choice"]).decode("ascii").strip()] for name,r in result["operations"].items()])
    files["inspection.csv"]=_csv(
        ["dimension","target","feature","model_mm","nominal_mm","low_mm","high_mm","max_resolution_mm",
         "ra_um","status","issues"],
        [[name,r["target"],r["feature"],r["measured"]["mm"],r["nominal_mm"],r["low_mm"],r["high_mm"],
          r["max_resolution_mm"],r["ra_um"],r["status"]," ".join(x["reason"] for x in r["issues"])]
         for name,r in result["dimensions"].items()])
    files["stacks.csv"]=_csv(
        ["chain","min_mm","max_mm","worst_min_mm","worst_max_mm","lower_margin_mm","upper_margin_mm","status"],
        [[name,r["min_mm"],r["max_mm"],r["worst_min_mm"],r["worst_max_mm"],r["lower_margin_mm"],
          r["upper_margin_mm"],r["status"]] for name,r in result["chains"].items()])
    files["manifest.json"]=encode(dict(schema=1,generator="process.v1",version=__version__,
                                       files={k:_digest(v) for k,v in files.items()}))
    result["manifest_sha256"]=_digest(files["manifest.json"])
    return result,files


def build(request, *, out=None):
    if out is not None:
        folder=Path(out)
        if folder.exists() or folder.is_symlink() or folder.is_junction():
            raise FileExistsError("choose a new process folder")
    result,files=_render(request)
    if out is not None:
        _write(folder,files)
    return result


def verify(folder, *, expect_sha256=None):
    root=Path(folder)
    _regular(root,True)
    _regular(root/"input.json")
    _regular(root/"manifest.json")
    if expect_sha256 is not None:
        require(type(expect_sha256) is str and
                _digest(artifacts._read(root/"manifest.json",1024*1024))==expect_sha256.lower(),
                "process manifest pin mismatch")
    result,files=_render(read(root/"input.json"))
    require({f.name for f in root.iterdir()}==files.keys(),"unexpected process folder contents")
    for key,value in files.items():
        path=root/key
        _regular(path)
        require(path.stat().st_size==len(value) and path.read_bytes()==value,
                "process rebuild mismatch: "+key)
    return dict(result,verified=True)

