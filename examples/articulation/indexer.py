"""Generate synthetic two-axis turntable readbacks on stdout, using forward kinematics."""
from argparse import ArgumentParser
from copy import deepcopy
import json
from math import cos, dist, radians, sin


LINKS = ["Bed", "Yoke", "Nest"]
TYPES = ["concentric", "coincident", "limit_distance"]


def subtract(a, b):
    return [x-y for x, y in zip(a, b)]


def turn(p, joint, angle):
    """Active rotation about a line fixed in the home assembly."""
    center = joint["center_mm"]
    a, b, c = axis = joint["axis"]
    x, y, z = d = subtract(p, center)
    along = sum(u*v for u, v in zip(axis, d))
    normal = [b*z-c*y, c*x-a*z, a*y-b*x]
    t = radians(angle)
    return [o+cos(t)*v+sin(t)*w+(1-cos(t))*along*u
            for o, v, w, u in zip(center, d, normal, axis)]


def transforms(joints, angles):
    result = {}
    for i, name in enumerate(LINKS):
        def apply(p):
            for j in reversed(range(i)):
                p = turn(p, joints[j], angles[j]-joints[j]["home_deg"])
            return p
        origin = apply([0, 0, 0])
        axes = [x for p in [[1, 0, 0], [0, 1, 0], [0, 0, 1]] for x in subtract(apply(p), origin)]
        result[name] = [round(x, 11) for x in axes+origin]
    return result


def distance(joint, angle):
    a, b = joint["stop"]["pins_mm"]
    return dist(a, turn(b, joint, angle-joint["home_deg"]))


def joint(name, center, axis, radial, q, low, high):
    j = dict(id=name, center_mm=center, axis=axis, radial=radial, home_deg=q,
             hard_deg=[low-1.5, high+1.5], work_deg=[low, high])

    def corner(radius, theta, depth):
        v = [c+radius*u-depth*n for c, u, n in zip(center, radial, axis)]
        return [round(x, 10) for x in turn(v, j, theta)]

    def walls(angles, r0, r1, depth):
        return [corner(r, a, h) for a in angles for r in (r0, r1) for h in (0, depth)]

    slot, key = [low-7.5, high+7.5], [-6, 6]
    a = corner(22, (low+high)/2-174, .6)
    moving = walls([q-6, q+6], 11, 17, 2.3)
    j["stop"] = dict(slot_mm=[10, 18, 3], key_mm=[11, 17, 2.3], slot_deg=slot, key_deg=key,
                     pins_mm=[a, moving[-1]], vertices_mm=[walls(slot, 10, 18, 3)+[a], moving],
                     sections=[])
    for d, work in [(-1, low), (1, high)]:
        for over, gap, contact in [(0, 11*sin(radians(1.5)), 0), (1.5, 0, 13.8), (2, None, None)]:
            angle = work+d*over
            v = (17**2-11**2)/2*2.3*radians(max(0, over-1.5))
            j["stop"]["sections"].append(dict(angle_deg=angle, chord_mm=distance(j, angle),
                                               overlap_mm3=v, gap_mm=gap, contact_mm2=contact))
    return j


def read_limit(j, angle):
    lo, hi = j["work_deg"]
    return dict(id=j["id"]+"_limit_distance", advanced=True, min_mm=distance(j, lo),
                max_mm=distance(j, (lo+hi)/2)+.3, distance_mm=distance(j, angle))


def build(fault="none"):
    joints = [joint("Pan", [25, -15, 42], [0, 0, 1], [1, 0, 0], -72, -130, 110),
              joint("Tip", [145, 20, 105], [.6, .8, 0], [0, 0, 1], 175, 130, 220)]
    home = [j["home_deg"] for j in joints]
    limits = [read_limit(j, q) for j, q in zip(joints, home)]
    mates = [dict(id=j["id"]+"_"+kind, kind=kind, refs=LINKS[i:i+2], locked=False, healthy=True)
             for i, j in enumerate(joints) for kind in TYPES]
    stages = [dict(phase=phase, fixed=dict(Bed=True, Yoke=False, Nest=False), poses=transforms(joints, home),
                   mates=deepcopy(mates), limits=deepcopy(limits)) for phase in ("built", "reopened", "final")]
    trials = []
    for i, j in enumerate(joints):
        for d, work in zip((-1, 1), j["work_deg"]):
            samples = []
            delta = work-home[i]
            commands = [home[i], home[i]+delta/3, home[i]+2*delta/3, work, work+d*.5, work+d*2.5]
            for step, request in enumerate(commands):
                q = home.copy()
                q[i] = request if step <= 3 or fault == "overshoot" else work
                if i == 0:
                    q[1] += (q[0]-home[0])/18  # A free downstream joint may move as well.
                if fault == "phantom":
                    q = home.copy()
                samples.append(dict(phase="held" if step else "start", step=step, command_deg=request,
                                    poses=transforms(joints, q)))
            for phase in ("release", "rebuild"):
                samples.append(dict(deepcopy(samples[-1]), phase=phase))
            trials.append(dict(joint=j["id"], direction=d, begin=True, end=True,
                               replies=[True]*3+[i == 0]*2, samples=samples, limit=read_limit(j, work)))
    if fault == "locked":
        stages[-1]["mates"][0]["locked"] = True
    if fault == "one-sided":
        trials.pop()
    return dict(schema=1, basis="synthetic", links=LINKS, joints=joints, stages=stages,
                added_limits=limits, trials=trials, host=None)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("fault", nargs="?", default="none",
                        choices=["none", "locked", "one-sided", "phantom", "overshoot"])
    print(json.dumps(build(parser.parse_args().fault), allow_nan=False, indent=2))
