"""Deterministic report, routing history and work reservations."""
import csv
import io
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from ..machine.graph import encode
from ..solid.spec import require
from .engine import run


LIMIT=8*1024*1024


def read(source):
    return artifacts.decode(artifacts._read(source,LIMIT))


def _csv(fields,rows):
    stream=io.StringIO(newline="")
    writer=csv.writer(stream,lineterminator="\n")
    writer.writerow(fields)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def _render(spec):
    files={"input.json":encode(spec)}
    require(len(files["input.json"])<=LIMIT,"cell request exceeds 8 MiB")
    report=run(spec)
    files["result.json"]=_json(report)
    flow=report["flow"]
    stations=[row["id"] for row in spec["requirements"]["stations"]]
    files["pitches.csv"]=_csv(["batch","pitch","start_s","end_s","dispatched","halted",*stations],
        [[row["batch"],row["pitch"],row["start_s"],row["end_s"],row["dispatched"],row["halted"],
          *(row["stations"].get(name) for name in stations)] for row in flow["timeline"]])
    files["trace.csv"]=_csv(["serial","batch","recipe","state","decision","lane","exit_s","visited"],
        [[key,row["batch"],row["recipe"],row["state"],row["decision"],row["lane"],row.get("exit_s"),
          " ".join(item["station"] for item in row["history"])] for key,row in flow["serials"].items()])
    files["inspections.csv"]=_csv(["serial","channel","at_s","decision","reason","position_mm",
                                   "sample_peak_N","trapezoid_work_J","reading_mm"],
        [[key,job,r["absolute_s"],r["decision"],r["reason"],r.get("position_mm"),r.get("sample_peak_N"),
          r.get("trapezoid_work_J"),r.get("value_mm")]
         for key,item in flow["serials"].items() for job,r in item["readings"].items()])
    files["manifest.json"]=encode(dict(schema=1,version=__version__,generator="cell.v1",
                                       files={k:_digest(v) for k,v in files.items()}))
    report["manifest_sha256"]=_digest(files["manifest.json"])
    return report,files


def build(request,*,out=None):
    if out is not None:
        root=Path(out)
        if root.exists() or root.is_symlink() or root.is_junction():
            raise FileExistsError("choose a new cell directory")
    result,files=_render(request)
    if out is not None:
        _write(root,files)
    return result


def verify(folder,*,expect_sha256=None):
    root=Path(folder)
    _regular(root,True)
    _regular(root/"manifest.json")
    _regular(root/"input.json")
    if expect_sha256 is not None:
        require(type(expect_sha256) is str and _digest(artifacts._read(root/"manifest.json",1024*1024))
                ==expect_sha256.lower(),"cell manifest pin mismatch")
    report,files=_render(read(root/"input.json"))
    require({p.name for p in root.iterdir()}==files.keys(),"unexpected cell file set")
    for name,blob in files.items():
        path=root/name
        _regular(path)
        require(path.stat().st_size==len(blob) and path.read_bytes()==blob,"cell rebuild mismatch: "+name)
    return dict(report,verified=True)

