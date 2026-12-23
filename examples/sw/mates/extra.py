"""Create independent application examples for editing, keyed hubs and a 2:1 gear pair."""
from pathlib import Path
import json
import sys
from math import hypot


def make():
    def stock(name, w,h,t,holes, disk=False):
        desc=dict(width_mm=w,height_mm=h,thickness_mm=t,
                  holes=[dict(x_mm=x,y_mm=y,diameter_mm=d) for x,y,d in holes])
        if disk:
            desc["profile"]="disk"
        return dict(file=name+".SLDPRT",plate=desc)

    def instance(name,x,y,z,c=1,s=0):
        return dict(id=name,file=name+".SLDPRT",origin_mm=[x,y,z],rotation=[c,s,0,-s,c,0,0,0,1])

    def bore(part,x,y,r):
        return dict(instance=part,surface="cylinder",direction=[0,0,1],point_mm=[x,y,0],radius_mm=r)

    def axis(name,a,b):
        return dict(id=name,kind="concentric",alignment="aligned",a=a,b=b)

    def plane(part,z):
        return dict(instance=part,surface="plane",direction=[0,0,1 if z else -1],point_mm=[0,0,z])

    def seat(name,a,b):
        return dict(id=name,kind="coincident",alignment="aligned" if a["direction"]==b["direction"] else "opposed",a=a,b=b)

    # The asymmetric two-hole drive plate fixes relative phase. Both dowels
    # use ideal concentric axes. The shaft and the wheel remain free as a unit.
    span=hypot(5,15)
    c,s=-5/span,15/span
    shaft=dict(schema=1,operation="assemble",name="PinnedHub",base="Stand",
        parts=[stock("Stand",50,50,8,[(25,25,16.2)]),
               stock("Shaft",16,16,20,[(13,8,3)],True),
               stock("Wheel",44,44,12,[(22,22,16.2),(22,37,3),(22,7,4)],True),
               stock("Bridge",span+6,6,4,[(3,3,3),(span+3,3,3)])],
        instances=[instance("Stand",0,0,0),instance("Shaft",17,17,0),instance("Wheel",3,3,8),
                   instance("Bridge",30-3*c+3*s,25-3*s-3*c,20,c,s)],
        mates=[axis("Bearing",bore("Stand",25,25,8.1),bore("Shaft",8,8,8)),
               seat("BearingStop",plane("Stand",0),plane("Shaft",0)),
               axis("Hub",bore("Shaft",8,8,8),bore("Wheel",22,22,8.1)),
               seat("HubStop",plane("Shaft",20),plane("Wheel",12)),
               axis("DrivePin",bore("Shaft",13,8,1.5),bore("Bridge",3,3,1.5)),
               seat("DriveFace",plane("Shaft",20),plane("Bridge",0)),
               axis("IndexPin",bore("Wheel",22,37,1.5),bore("Bridge",span+3,3,1.5))])
    def rotation(part,point):
        return dict(instance=part,kind="rotation",axis=[0,0,1],point_mm=point)
    intent=dict(schema=1,base="Stand",inputs=[rotation("Wheel",[25,25,8])],
                followers=[dict(rotation(p,[25,25,8]),gains=[1]) for p in ("Shaft","Bridge")],
                rigid_pairs=[["Shaft","Wheel"],["Wheel","Bridge"]])
    gear=dict(schema=1,operation="assemble",name="GearPair",base="Base",
              parts=[stock("Base",90,10,5,[(5,5,4),(85,5,4)])],
              instances=[instance("Base",0,0,0)],mates=[])
    for name,x,r in (("Input",5,53),("Output",85,26.5)):
        gear["parts"].append(stock(name,2*r,2*r,5,[(r,r,4),(r,r*.30,5)],True))
        gear["instances"].append(instance(name,x-r,5-r,5))
        gear["mates"].extend([axis(name+"_axis",bore("Base",x,5,2),bore(name,r,r,2)),
                              seat(name+"_seat",plane("Base",5),plane(name,0))])
    gear["mates"].append(dict(id="Transmission",kind="gear",a=bore("Input",53,53,2),
                              b=bore("Output",26.5,26.5,2),numerator=2,denominator=1,reverse=0))
    return {"hub":shaft,"hub-intent":intent,"gear_pair":gear,
            "rocker-names":{"Base":"LongBar-1","Crank":"ShortBar-1","Rocker":"LongBar-2","Coupler":"LongBar-3"},
            "rocker-change":dict(schema=1,remove=["A_seat"],replace=[],
                                add=[seat("B_seat",plane("Rocker",5),plane("Coupler",0))])}


if __name__=="__main__":
    dest=Path(sys.argv[1])
    dest.mkdir()
    for stem,data in make().items():
        (dest/(stem+".json")).write_text(json.dumps(data,indent=2)+"\n",encoding="utf8",newline="\n")
