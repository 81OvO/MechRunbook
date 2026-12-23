"""Rebuild the portable assembly requests and a strictly synthetic test catalog."""

from hashlib import sha256
import json
from math import hypot, pi, sqrt
from pathlib import Path
import sys


def guide():
    # Contact on Z, aligned Y datums and a bounded translation along X.
    def blank(file, w, h, t):
        return dict(file=file, plate=dict(width_mm=w, height_mm=h, thickness_mm=t, holes=[]))

    def item(name, origin):
        return dict(id=name, file=name+".SLDPRT", origin_mm=origin, rotation=[1,0,0,0,1,0,0,0,1])

    def face(name, axis, position=0):
        n, p = [0,0,0], [0,0,0]
        n[axis], p[axis] = (1 if position else -1), position
        return dict(instance=name, surface="plane", direction=n, point_mm=p)

    return dict(schema=1, operation="assemble", name="SlideTable", base="Bed",
                parts=[blank("Bed.SLDPRT",120,40,5), blank("Shoe.SLDPRT",24,20,8)],
                instances=[item("Bed",[0,0,0]), item("Shoe",[20,0,5])],
                mates=[dict(id="Seat", kind="coincident", alignment="opposed",
                            a=face("Bed",2,5), b=face("Shoe",2)),
                       dict(id="Side", kind="coincident", alignment="aligned",
                            a=face("Bed",1), b=face("Shoe",1)),
                       dict(id="Travel", kind="limit_distance", alignment="aligned",
                            a=face("Bed",0), b=face("Shoe",0), distance_mm=20,
                            flip=0, min_mm=5, max_mm=90)])


def make(angle_pair=(0, 1)):
    # O and D on the base. OA is the crank. A and D locate the upper
    # intersection B of equal 80 mm circles, away from the collinear branch.
    c, s = angle_pair
    o, d, a = (5, 5), (85, 5), (5+20*c, 5+20*s)
    dx, dy = d[0]-a[0], d[1]-a[1]
    h = sqrt((80/hypot(dx, dy))**2 - .25)
    b = ((a[0]+d[0])/2-dy*h, (a[1]+d[1])/2+dx*h)
    bars = {"LongBar.SLDPRT": 80, "ShortBar.SLDPRT": 20}
    parts = [dict(file=file, plate=dict(width_mm=length+10, height_mm=10, thickness_mm=5,
                                        holes=[dict(x_mm=x, y_mm=5, diameter_mm=4)
                                               for x in (5, length+5)]))
             for file, length in bars.items()]

    def instance(name, start, end, z):
        file = "ShortBar.SLDPRT" if name in ("Crank","Input","Output") else "LongBar.SLDPRT"
        x, y = [(q-p)/bars[file] for p, q in zip(start, end)]
        return dict(id=name, file=file, origin_mm=[start[0]-5*x+5*y, start[1]-5*y-5*x, z],
                    rotation=[x,y,0,-y,x,0,0,0,1])

    bodies = [instance("Base", o, d, 0), instance("Crank", o, a, 5),
              instance("Rocker", d, b, 5), instance("Coupler", a, b, 10)]

    def bore(name, x):
        return dict(instance=name, surface="cylinder", point_mm=[x,5,0],
                    direction=[0,0,1], radius_mm=2)

    def seat(name, top):
        return dict(instance=name, surface="plane", point_mm=[0,0,5 if top else 0],
                    direction=[0,0,1 if top else -1])

    mates = []
    for joint, low, lx, high, hx in (("O","Base",5,"Crank",5), ("D","Base",85,"Rocker",5),
                                      ("A","Crank",25,"Coupler",5), ("B","Rocker",85,"Coupler",85)):
        mates.append(dict(id=joint+"_axis", kind="concentric", a=bore(low,lx), b=bore(high,hx),
                          alignment="aligned"))
        if joint != "B":
            mates.append(dict(id=joint+"_seat", kind="coincident", a=seat(low,True), b=seat(high,False),
                              alignment="opposed"))
    request = dict(schema=1, operation="assemble", name="RockerDrive", base="Base",
                   parts=parts, instances=bodies, mates=mates)
    discover = dict(request, operation="discover", mates=[])
    digest = sha256(json.dumps(discover, sort_keys=True, separators=(",",":")).encode()).hexdigest()
    faces = []
    for body in bodies:
        name, file = body["id"], body["file"]
        width = bars[file]+10
        for key, sign in (("min",-1), ("max",1)):
            for i, size, area in ((0,width,50), (1,10,width*5), (2,5,width*10-8*pi)):
                point, direction = [0,0,0], [0,0,0]
                point[i], direction[i] = size if sign == 1 else 0, sign
                faces.append(dict(instance=name, file=file, key="synthetic-"+key+"xyz"[i],
                                  surface="plane", direction=direction, point_mm=point, area_mm2=area))
        for idx, x in enumerate((5,width-5)):
            faces.append(dict(bore(name,x), file=file, key=f"synthetic-hole{idx}", area_mm2=20*pi))
    # Kinematic transmission demo: the visible short bars are angle indicators.
    indicators = [instance("Input",o,(25,5),5), instance("Output",d,(105,5),5)]
    bearings = []
    for shaft, x in (("Input",5), ("Output",85)):
        bearings.extend([
            dict(id=shaft+"_axis", kind="concentric", alignment="aligned",
                 a=bore("Base",x), b=bore(shaft,5)),
            dict(id=shaft+"_seat", kind="coincident", alignment="opposed",
                 a=seat("Base",True), b=seat(shaft,False))])
    bearings.append(dict(id="Transmission", kind="gear", a=bore("Input",5), b=bore("Output",5),
                         numerator=2, denominator=1, reverse=0))
    gear = dict(request, name="GearedIndicators", instances=[bodies[0]]+indicators, mates=bearings)
    # A second plate on the input needs an angular datum as well as the bearing.
    side = dict(surface="plane", point_mm=[0,0,0], direction=[0,-1,0])
    stack = [bodies[0], indicators[0], dict(indicators[0], id="Doubler", origin_mm=[0,0,10])]
    pair = bearings[:2]+[
        dict(id="Doubler_axis", kind="concentric", alignment="aligned",
             a=bore("Input",5), b=bore("Doubler",5)),
        dict(id="Doubler_seat", kind="coincident", alignment="opposed",
             a=seat("Input",True), b=seat("Doubler",False)),
        dict(id="Index", kind="parallel", alignment="aligned",
             a=dict(side,instance="Input"), b=dict(side,instance="Doubler"))]
    lever = dict(request, name="LaminatedLever", instances=stack, mates=pair)
    return {"laminated": lever, "gear": gear, "guide": guide(), "rocker": request, "discover": discover, "first": mates[0],
            "catalog": dict(schema=1, job_sha256=digest, faces=faces)}


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    dest.mkdir()
    for stem, obj in make().items():
        with (dest/(stem+".json")).open("x", encoding="utf-8", newline="\n") as fp:
            json.dump(obj, fp, indent=2)
            fp.write("\n")
