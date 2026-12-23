"""Generate a scalable, single-input train using ordinary instance and mate selectors."""

import argparse
import json
from pathlib import Path


def train(count=71):
    if type(count) is not int or not 2 <= count <= 95:
        raise ValueError("choose 2..95 stations")
    xs = [24+30*i for i in range(count)]
    pieces = [{"file":"Bed.SLDPRT", "plate":dict(width_mm=xs[-1]+24,height_mm=50,thickness_mm=6,
               holes=[dict(x_mm=x,y_mm=25,diameter_mm=8) for x in xs])}]
    for name,d,t in (("Axle",8,11),("Small",19,5),("Large",39,5)):
        bore = [] if name=="Axle" else [dict(x_mm=d/2,y_mm=d/2,diameter_mm=8)]
        pieces.append(dict(file=name+".SLDPRT",plate=dict(profile="disk",width_mm=d,
                            height_mm=d,thickness_mm=t,holes=bore)))
    instances, selectors, joints, followers, pairs = [], {}, [], [], []
    z = [0,0,1]

    def place(name,part,x,y,h):
        instances.append(dict(id=name,file=part+".SLDPRT",origin_mm=[x,y,h],rotation=[1,0,0,0,1,0,0,0,1]))

    def face(name,suffix,n):
        selectors[name+suffix] = dict(instance=name, surface="plane", direction=[0,0,n])
        return name+suffix

    def axis(name,label,x,r):
        selectors[label] = dict(instance=name,surface="cylinder",direction=z,through_mm=[x,25,0],radius_mm=r)
        return label

    place("Bed","Bed",0,0,0)
    for i,x in enumerate(xs):
        key = str(i)
        shaft, wheel = "S"+key, "W"+key
        large = bool(i%2)
        radius = 19.5 if large else 9.5
        place(shaft,"Axle",x-4,21,0)
        place(wheel,"Large" if large else "Small",x-radius,25-radius,6)
        bore = axis("Bed","Bearing"+key,x,4)
        pin = axis(shaft,shaft+"Axis",x,4)
        hole = axis(wheel,wheel+"Bore",x,4)
        axis(wheel,wheel+"Rim",x,radius)
        joints.append(dict(id="Pivot"+key,kind="revolute",a=bore,b=pin,
                           seat_a=face("Bed","Bottom",-1),seat_b=face(shaft,"Bottom",-1)))
        joints.append(dict(id="Hub"+key,kind="shaft_hub",a=pin,b=hole,
                           seat_a=face(shaft,"Top",1),seat_b=face(wheel,"Top",1)))
        pairs.append([shaft,wheel])
        for body in (shaft,wheel):
            m = dict(instance=body,kind="rotation",axis=z,point_mm=[x,25,0])
            if i==0 and body==shaft:
                drive = m
            else:
                followers.append(dict(m,gains=[-.5 if large else 1]))
    for i in range(1,count):
        joints.append(dict(id="Mesh"+str(i),kind="gear",a=f"W{i-1}Rim",b=f"W{i}Rim",
                           numerator=20 if i%2 else 40,denominator=40 if i%2 else 20,reverse=0))
    discover = dict(schema=1,operation="discover",name="GearBank",base="Bed",parts=pieces,
                    instances=instances,mates=[])
    plan = dict(schema=1,entities=selectors,mates=joints)
    intent = dict(schema=1,base="Bed",inputs=[drive],followers=followers,rigid_pairs=pairs)
    return discover, plan, intent


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stations",type=int,default=71)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    docs = train(args.stations)
    args.out.mkdir(parents=True,exist_ok=False)
    for name,doc in zip(("discover","plan","intent"),docs):
        with (args.out/(name+".json")).open("x",encoding="utf-8") as stream:
            json.dump(doc,stream,indent=2)
            stream.write("\n")
