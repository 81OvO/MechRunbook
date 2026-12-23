"""Generate synthetic offline evidence for the public geared indicator example."""

from copy import deepcopy
from hashlib import sha256
import json
from math import cos, sin
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0,str(HERE.parents[3]))

from mechrunbook.sw import mate_catalog, mate_prepare, mate_resolve


def write(path, value):
    with path.open("x",encoding="utf-8") as stream:
        json.dump(value,stream,indent=2,allow_nan=False)


def make(directory, spec=None, dof=1):
    """Use an empty destination. No created file contains a real CAD model."""
    if spec is None:
        spec = json.loads((HERE.parent/"gear.json").read_bytes())
    directory.mkdir()
    digest = mate_prepare(spec,directory/"job")["job_sha256"]
    common = dict(schema=1,job_sha256=digest)
    result = directory/"records"
    result.mkdir()
    catalog = mate_catalog(dict(spec,operation="discover",mates=[]))
    catalog.update(common)
    write(result/"catalog.json",catalog)
    states = [dict(Id=b["id"],File=b["file"],Name=f"Occurrence-{i+1}",Config="Default",
                   Fixed=b["id"]==spec["base"],Constraint=3 if b["id"]==spec["base"] else 2,
                   Origin=b["origin_mm"],Rotation=b["rotation"]) for i,b in enumerate(spec["instances"])]
    write(result/"inserted.json",dict(common,instances=states,mates=[]))
    records = []
    for step,ref in zip(spec["mates"],mate_resolve(spec,catalog)["bindings"],strict=True):
        kind = step["kind"]
        row = dict(Id=step["id"],Kind=kind,First=ref["a"]["instance"],Second=ref["b"]["instance"],
                   KeyA=ref["a"]["key"],KeyB=ref["b"]["key"],Locked=kind=="concentric_locked")
        if kind in ("gear","worm_gear"):
            row.update(Numerator=step["numerator"],Denominator=step["denominator"],Reverse=bool(step["reverse"]))
        elif kind=="rack_pinion":
            row.update(PitchDiameter=step["pitch_diameter_mm"],Reverse=bool(step["reverse"]))
        elif kind=="cam_follower":
            row.update(Alignment=2)
        else:
            row.update(Alignment=int(step["alignment"]=="opposed"))
            if "distance_mm" in step:
                row.update(Flip=bool(step["flip"]),Distance=step["distance_mm"])
            if "min_mm" in step:
                row.update(Min=step["min_mm"],Max=step["max_mm"])
        records.append(row)
    phases = ["assembled","saved","reopened","rebuilt"]
    for phase in phases:
        write(result/(phase+".json"),dict(common,instances=states,mates=records))
    write(result/"interference.json",dict(common,initial=0,relocated=0,full_travel_checked=False))
    assembly = spec["name"]+".SLDASM"
    hashes = {}
    for folder in (result/"package",result/"relocated"):
        folder.mkdir()
        for name in [assembly]+[p["file"] for p in spec["parts"]]:
            content = ("Synthetic byte inventory fixture only. "+name).encode()
            (folder/name).write_bytes(content)
            hashes[name] = sha256(content).hexdigest()
    write(result/"result.json",dict(common,status="COMPONENT_FINISHED",operation="assemble",
          assembly=assembly,files=hashes,instantaneous_dof=dof,open_warnings=dict.fromkeys(hashes,0),
          records=[k+".json" for k in ["inserted","catalog",*phases,"interference"]],
          relocated_reopen=True,documents_remaining=0,initial_interferences=0,
          client_drag_verified=False,engineering_release=False,exit="UNVERIFIED"))
    if any(r["Id"]=="Transmission" for r in records) and spec["name"]=="GearedIndicators":
        row = next(r for r in records if r["Id"]=="Transmission")
        raw = {k:v for k,v in row.items() if k!="Locked"}
        raw["Reverse"] = not raw["Reverse"]
        base = dict(common,assembly_sha256=hashes[assembly])
        samples = [dict(stage=p,binding_origin="observed",readback=raw) for p in phases]
        source = json.dumps(samples,sort_keys=True).encode()
        write(directory/"observations.json",dict(base,observations=samples,source_sha256=sha256(source).hexdigest()))
        frames = []
        for i,turn in enumerate((0,.08,.15,.06,-.05,.01)):
            poses = deepcopy(states)
            for item in poses:
                if item["Fixed"]:
                    continue
                angle = turn if item["Id"]=="Input" else -2*turn
                c,s = cos(angle),sin(angle)
                item["Rotation"] = [c,s,0,-s,c,0,0,0,1]
                # Keep the bearing fixed while the offset part origin moves.
                x,y,z = item["Origin"]
                item["Origin"] = [x+5-5*c+5*s,y+5-5*s-5*c,z]
            frames.append(dict(index=i,instances=poses))
        write(directory/"motion.json",dict(base,frames=frames))


if __name__ == "__main__":
    make(Path(sys.argv[1]))

