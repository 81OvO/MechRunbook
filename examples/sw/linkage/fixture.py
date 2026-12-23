"""Generate synthetic test vectors only. These are not observed CAD poses."""
import argparse
import json
import math
from pathlib import Path
import sys

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from mechrunbook.artifacts import read_request
from mechrunbook.sw.linkage import plan, sample
from mechrunbook.sw.validation import local, new_output


def generate(request):
    spec = plan(request)
    arm = 3*spec["length_tol_mm"]+spec["dimensions_mm"]["crank"]/3

    def frame(q):
        poses,markers = {},{}
        for k,(x,y,t) in sample(spec,q)["bodies"].items():
            c,s = math.cos(math.radians(t)),math.sin(math.radians(t))
            poses[k] = [c,s,0,-s,c,0,0,0,1,x/1000,y/1000,0,1,0,0,0]
            markers[k] = [x+arm*c,y+arm*s,0]
        return dict(poses=poses,witness_mm=markers,fixed=["Base"],dof=1,
                    mate_errors=[],free_components=[])

    def session(folder,q,commands):
        steps = [dict(command_deg=t,end_ok=True,rebuild_ok=True,
                      held=frame(t),released=frame(t),rebuilt=frame(t)) for t in commands]
        return dict(path="C:/"+folder+"/"+spec["name"]+".SLDASM",configuration="Default",
                    bundle_sha256="a"*64,local_references=True,initial=frame(q),steps=steps)

    return dict(schema=1,plan_sha256=spec["plan_sha256"],source="synthetic",
                original=session("First",0,[60,120,180,240,300,360,300,240,180,120,60]),
                saved=frame(60),save_ok=True,closed=True,macro_driven=False,corrections=False,
                relocated=session("Relocated",60,[0,-60,-120,-180,-240,-300,-240,-180,-120,-60,0]))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("request")
    p.add_argument("output")
    args = p.parse_args()
    data = generate(read_request(local(args.request)))
    with new_output(args.output).open("x",encoding="utf-8",newline="\n") as f:
        json.dump(data,f,allow_nan=False,separators=(",",":"))
        f.write("\n")
    print("Synthetic motion only. No CAD observation.")
