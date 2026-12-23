"""Build a crossed-axis drive and indexed radial cams. Standard library only."""

from argparse import ArgumentParser
from math import cos, pi, radians, sin
import json
from pathlib import Path

X, Y, Z = [1, 0, 0], [0, 1, 0], [0, 0, 1]
XY, YZ = X + Y + Z, Y + Z + X
LEFT, FRONT, LOW = [-1, 0, 0], [0, -1, 0], [0, 0, -1]


class Design:
    """Use assembly-space selections. All supports and transmissions remain explicit."""

    def __init__(self):
        self.parts, self.instances, self.entities, self.steps = [], [], {}, []
        self.inputs, self.followers, self.pairs = [], [], []

    def plate(self, name, w, h, t, holes=(), **fields):
        stock = dict(width_mm=w, height_mm=h, thickness_mm=t,
                     holes=[dict(x_mm=x, y_mm=y, diameter_mm=d) for x, y, d in holes], **fields)
        self.parts.append(dict(file=name + ".SLDPRT", plate=stock))

    def disk(self, name, r, t, bore=0):
        self.plate(name, 2*r, 2*r, t, [(r, r, bore)] if bore else [], profile="disk")

    def place(self, name, origin, rotation=XY, part=None):
        self.instances.append(dict(id=name, file=(part or name) + ".SLDPRT",
                                   origin_mm=origin, rotation=rotation))

    def select(self, name, field, surface, direction, **params):
        key = name + field
        query = dict(instance=name, surface=surface, direction=direction, **params)
        if self.entities.setdefault(key, query) != query:
            raise ValueError("Conflicting selector " + key)
        return key

    def face(self, name, normal=LOW):
        side = dict(zip(map(tuple, [LOW, FRONT, LEFT, X, Y, Z]),
                        ("Bottom", "Front", "Left", "Right", "Back", "Top")))
        return self.select(name, side[tuple(normal)], "plane", normal)

    def cyl(self, name, r, direction=Z, field="Axis", **params):
        return self.select(name, field, "cylinder", direction, radius_mm=r, **params)

    def mate(self, name, kind, a, b, **args):
        self.steps.append(dict(id=name, kind=kind, a=a, b=b, **args))

    def offset(self, name, a, b, amount):
        if amount:
            self.mate(name, "distance", a, b, distance_mm=amount, flip=0)
        else:
            self.mate(name, "coincident", a, b)

    def spin(self, name, point, gain, axis=Z):
        entry = dict(instance=name, kind="rotation", axis=axis, point_mm=point)
        if gain is None:
            self.inputs.append(entry)
        else:
            self.followers.append(dict(entry, gains=[gain]))

    def slide(self, name, gain, axis=X):
        self.followers.append(dict(instance=name, kind="translation", axis=axis, gains=[gain]))

    def bearing(self, support, name, center, radius, gain, axis, seat):
        self.mate(name+"Bearing", "revolute",
                  self.cyl(support, radius, axis, name+"Hole", through_mm=center),
                  self.cyl(name, radius, axis), seat_a=self.face(support, seat), seat_b=self.face(name, seat))
        self.spin(name, center, gain, axis)

    def hub(self, shaft, name, radius, height, center, gain, axis=Z):
        seat = LOW if axis == Z else LEFT
        self.mate(name+"Lock", "concentric_locked", shaft+"Axis", self.cyl(name, radius, axis))
        self.offset(name+"Level", self.face("Bed", seat), self.face(name, seat), height)
        self.pairs.append([shaft, name])
        self.spin(name, center, gain, axis)

    def support(self, width, depth, height, center, radius, journals):
        self.plate("Bed", width, depth, 6, [(*center[:2], 2*radius)])
        self.plate("Wall", depth, height, 6, [(y, z-6, 2*r) for y, z, r in journals])
        self.place("Bed", [0, 0, 0])
        self.place("Wall", [0, 0, 6], YZ)
        for side in (LEFT, FRONT):
            self.mate("Seat"+self.face("Wall", side), "coincident",
                      self.face("Bed", side), self.face("Wall", side))
        self.mate("SeatWallBase", "coincident", self.face("Bed", Z), self.face("Wall"))
        self.slide("Wall", 0)
        self.pairs.append(["Bed", "Wall"])

    def station(self, index, part, center, bore, half, pitch, phase, gain, level,
                guide=X, cam_t=8, roll_t=8, radius=5, pin_r=2.5, free=False):
        """Phase in degrees clockwise from local +Y to the roller at assembly."""
        k = str(index)
        cam, slide, pin, roller = (n+k for n in ("Cam", "Slide", "Pin", "Roller"))
        x, y = center[:2]
        gx, gy = guide[:2]
        phi = radians(phase)
        # World local-Y vector must be the guide rotated by +phase.
        c, s = gy*cos(phi) + gx*sin(phi), gy*sin(phi) - gx*cos(phi)
        self.place(cam, [x-half*(c-s), y-half*(s+c), level], [c,s,0,-s,c,0,0,0,1], part)
        self.hub("Output", cam, bore, level, center, gain)
        n = len(pitch)
        j = round(phase*n/360) % n
        if abs(phase*n/360-round(phase*n/360)) > 1e-9:
            raise ValueError("Use a phase on a pitch station")
        r = pitch[j]
        slope = (pitch[(j+1)%n]-pitch[j-1])*n/(4*pi)
        u, v = x + gx*r, y + gy*r
        bottom = level + (cam_t-roll_t)/2
        self.place(slide, [u-7, v-7, bottom+roll_t+1], part="Carrier")
        self.place(pin, [u-pin_r, v-pin_r, bottom], part="Post")
        self.place(roller, [u-radius, v-radius, bottom], part="Sleeve")
        self.offset("Height"+k, self.face("Bed"), self.face(slide), bottom+roll_t+1)
        side, gap = (FRONT, v-7) if gx else (LEFT, u-7)
        self.offset("Track"+k, self.face("Bed", side), self.face(slide, side), gap)
        self.mate("Post"+k, "shaft_hub", self.cyl(slide, pin_r), self.cyl(pin, pin_r),
                  seat_a=self.face(slide, Z), seat_b=self.face(pin, Z))
        self.mate("Sleeve"+k, "revolute" if free else "shaft_hub",
                  pin+"Axis", self.cyl(roller, pin_r), seat_a=self.face(pin), seat_b=self.face(roller))
        self.mate("Follower"+k, "cam_follower", self.select(cam, "Rim", "cam_path", Z),
                  self.cyl(roller, radius, field="Rim"))
        self.pairs.append([slide, pin])
        if not free:
            self.pairs.append([pin, roller])
        for name in (slide, pin, roller):
            self.slide(name, slope*gain, guide)

    def documents(self, free=False):
        stock = dict(schema=1, operation="discover", name="RadialTrain", base="Bed",
                     parts=self.parts, instances=self.instances, mates=[])
        plan = dict(schema=1, entities=self.entities, mates=self.steps)
        # A free roller has an additional independent spin, so the single
        # input requirement would be invalid. Validate mobility separately.
        intent = None if free else dict(schema=1, base="Bed", inputs=self.inputs,
                                        followers=self.followers, rigid_pairs=self.pairs)
        return stock, plan, intent


def pitch_curve():
    """A smooth 6 mm rise, long upper dwell, return and lower dwell."""
    def step(t):
        u = min(1., max(0., t/90))
        return u**3 * (10-15*u+6*u*u)
    return [round(27 + 6*(step(i/2)-step(i/2-180)), 10) for i in range(720)]


def build(stations=2, reverse=0, free=False):
    if not 1 <= stations <= 12 or reverse not in (0, 1):
        raise ValueError("Use 1..12 stations and reverse 0 or 1")
    d = Design()
    center, journal = [72, 75, 0], [0, 35, 26]
    ratio = (1 if reverse else -1)/30
    d.support(165, 134, 52, center, 4, [(35, 26, 4)])
    d.disk("CrossShaft", 4, 98)
    d.disk("MainShaft", 4, 50 + 20*(stations-1))
    d.place("Input", [0, 31, 22], YZ, "CrossShaft")
    d.place("Output", [68, 71, 0], part="MainShaft")
    d.bearing("Wall", "Input", journal, 4, None, X, LEFT)
    d.bearing("Bed", "Output", center, 4, ratio, Z, LOW)
    # Smooth clearance envelopes. Transmission comes from the native gear mate.
    d.disk("Worm", 10, 36, 8)
    d.disk("Wheel", 29.5, 12, 8)
    d.place("Worm", [54, 25, 16], YZ)
    d.place("Wheel", [42.5, 45.5, 20])
    d.hub("Input", "Worm", 4, 54, journal, 1, X)
    d.hub("Output", "Wheel", 4, 20, center, ratio)
    d.mate("CrossDrive", "worm_gear", d.cyl("Worm", 10, X, "Rim"),
           d.cyl("Wheel", 29.5, Z, "Rim"), numerator=1, denominator=30, reverse=reverse)
    pitch = pitch_curve()
    d.plate("Lobe", 72, 72, 8, [(36, 36, 8)], profile="radial_cam", pitch_mm=pitch, roller_radius_mm=5)
    d.plate("Carrier", 32, 14, 6, [(7, 7, 5)])
    d.disk("Post", 2.5, 15)
    d.disk("Sleeve", 5, 8, 5)
    for i in range(stations):
        d.station(i+1, "Lobe", center, 4, 36, pitch, (45+90*i)%360, ratio, 42+20*i, free=free)
    return d.documents(free)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--stations", type=int, choices=range(1, 13), default=2)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--free-rollers", action="store_true")
    args = parser.parse_args()
    docs = build(args.stations, int(args.reverse), args.free_rollers)
    args.out.mkdir(parents=True, exist_ok=False)
    for name, doc in zip(("discover", "plan", "intent"), docs):
        if doc is not None:
            (args.out/(name+".json")).write_text(json.dumps(doc, indent=2)+"\n", encoding="utf-8", newline="\n")

