"""Synthetic instrument records for the included Z axis / X slide examples only."""
from pathlib import Path
import argparse
import json
import math
import sys

if __name__ == "__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from mechrunbook.sw.motion_plan import plan
from mechrunbook.sw.validation import local, new_output, require
from mechrunbook.artifacts import read_request


def generate(request):
    spec = plan(request)
    rack = spec["name"] == "RackDrive"
    require(spec["mode"]=="movable" and spec["name"] in ("Gearbox","RackDrive"),
            "fixture only for rotary.json and rack.json")
    require(spec["rates"]==({"Shaft":1,"Wheel":-2,"Rack":-1/9} if rack else {"Shaft":1,"Wheel":-2}),
            "expected example transmission")
    def frame(q):
        poses,witness = {},{}
        def body(k,t,x,y,z):
            c,s = math.cos(math.radians(t)),math.sin(math.radians(t))
            poses[k] = [c,s,0,-s,c,0,0,0,1,x/1000,y/1000,z/1000,1,0,0,0]
            witness[k] = [x+12*c,y+12*s,z]
        body("Base",0,0,0,0)
        body("Shaft",q,0,0,10)
        body("Wheel",-2*q,60,0,10)
        body("Cam",q+30,5*math.cos(math.radians(q)),5*math.sin(math.radians(q)),25)
        if rack:
            body("Rack",0,60-q/9,-20,10)
        return dict(poses=poses,witness_mm=witness,fixed=["Base"],dof=1,
                    mate_errors=[],free_components=[])

    def session(folder,initial,commands):
        records = []
        for command in commands:
            q = max(-40,min(40,command))
            records.append(dict(command_deg=command,end_ok=True,rebuild_ok=True,
                                held=frame(q),released=frame(q),rebuilt=frame(q)))
        return dict(path="C:/"+folder+"/"+spec["name"]+".SLDASM",configuration="Default",
                    bundle_sha256="a"*64,local_references=True,initial=frame(initial),steps=records)

    return dict(schema=1,source="synthetic",plan_sha256=spec["plan_sha256"],
                pivots_mm={"Shaft":[0,0,0],"Wheel":[60,0,0]},
                original=session("First",0,[20,45,0,-45,-28]),save_ok=True,saved=frame(-28),
                closed=True,relocated=session("Relocated",-28,[-45,10,45,0]),
                corrections=False,macro_driven=False)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("request")
    p.add_argument("output")
    args=p.parse_args()
    case=read_request(local(args.request))
    expected=read_request(Path(__file__).with_name("rack.json" if case.get("name")=="RackDrive" else "rotary.json"))
    require(case==expected,"use an unmodified example request")
    data=generate(case)
    with new_output(args.output).open("x",encoding="utf-8",newline="\n") as f:
        json.dump(data,f,allow_nan=False,separators=(",",":"))
        f.write("\n")
    print("Synthetic traces only. No CAD application started.")
