"""Continuous planar tip-disk and moving link-capsule checks against fixed disks."""
from math import dist, sqrt

from ..synthesis.path import _progress
from ..verification.inputs import rational


def _time(fraction, t0, duration):
    """Invert the monotone quintic in the near half to preserve endpoint accuracy."""
    if fraction <= 0:
        return t0
    if fraction >= 1:
        return t0+duration
    if fraction > .5:
        return t0+duration-_time(1-fraction, 0., duration)
    lo, hi = 0., .5
    for _ in range(64):
        mid = (lo+hi)/2
        if _progress(mid) < fraction:
            lo = mid
        else:
            hi = mid
    return t0+duration*(lo+hi)/2


def _tip(strokes, obstacle, radius):
    # Exact decimal projection and squared-distance sign, including grazes and dwells.
    x,y = map(rational, obstacle["center_mm"])
    limit = rational(radius)+rational(obstacle["radius_mm"])
    contacts, t0, best = [], 0., None
    for j,stroke in enumerate(strokes):
        x0,y0 = map(rational, stroke.a)
        x1,y1 = map(rational, stroke.b)
        dx,dy = x1-x0,y1-y0
        u,v = x-x0,y-y0
        d2 = dx*dx+dy*dy
        projection = (u*dx+v*dy)/d2 if d2 else 0
        fraction = min(1,max(0,projection))
        radius2 = (u-dx*fraction)**2+(v-dy*fraction)**2
        if best is None or radius2 < best:
            best, at = radius2, _time(float(fraction),t0,stroke.duration)
        if radius2 <= limit**2:
            if d2:
                half = sqrt(float((limit**2*d2-(u*dy-v*dx)**2)/(d2*d2)))
                start = 0. if u*u+v*v <= limit**2 else float(projection)-half
                end = 1. if (u-dx)**2+(v-dy)**2 <= limit**2 else float(projection)+half
                if radius2 == limit**2:
                    start = end = float(fraction)
            else:
                start,end = 0.,1.
            contacts.append(dict(segment=j, start_s=_time(start,t0,stroke.duration),
                                 end_s=_time(end,t0,stroke.duration), tangent=radius2 == limit**2))
        t0 += stroke.duration
    gap = float(best-limit**2)/(sqrt(float(best))+float(limit))
    return dict(obstacle=obstacle["id"], body="tip", checks=len(strokes), contacts=contacts,
                status="FAIL" if contacts else "PASS", gap_mm=gap, lower_mm=gap, t_s=at, unresolved=[])


def _distance(center, a, b):
    dx,dy = b[0]-a[0],b[1]-a[1]
    u,v = center[0]-a[0],center[1]-a[1]
    p = min(1.,max(0.,(u*dx+v*dy)/(dx*dx+dy*dy)))
    return dist((u,v),(p*dx,p*dy))


def _capsule(strokes, obstacle, kind, axis, radius, depth):
    result = dict(obstacle=obstacle["id"], body=f"{kind}_{axis}", status="PASS", checks=0,
                  gap_mm=None, t_s=None, lower_mm=None, unresolved=[])
    limit = radius+obstacle["radius_mm"]
    lower, t0 = float("inf"), 0.
    for j,stroke in enumerate(strokes):
        base = (stroke.origins[axis],0)
        # Any point fixed at a fraction of a segment moves no faster than
        # the faster of its endpoints. Parameter here is progress, not time.
        speed = stroke.length/stroke.serial[axis]
        guard = 1e-9*max(1.,stroke.r,stroke.l,abs(base[0]),limit)

        def sample(s):
            p,_,elbows,*_ = stroke.inverse(s)
            a = p if kind == "rod" else base
            gap = _distance(obstacle["center_mm"],a,elbows[axis])-limit
            result["checks"] += 1
            if result["gap_mm"] is None or gap < result["gap_mm"]:
                result.update(gap_mm=gap,t_s=_time(s,t0,stroke.duration))
            return gap

        if min(sample(0.),sample(1.)) <= 0:
            return dict(result,status="FAIL")
        pending = [(0.,1.,0)]
        while pending:
            a,b,d = pending.pop()
            mid = (a+b)/2
            gap = sample(mid)
            if gap <= 0:
                return dict(result,status="FAIL")
            bound = gap-speed*(b-a)/2-guard
            if bound > 0:
                lower = min(lower,bound)
            elif d >= depth or result["checks"] >= 4096:
                result["unresolved"].append(dict(segment=j, start_s=_time(a,t0,stroke.duration),
                                                  end_s=_time(b,t0,stroke.duration), lower_mm=bound))
            else:
                pending.extend([(mid,b,d+1),(a,mid,d+1)])
        t0 += stroke.duration
    if result["unresolved"]:
        return dict(result,status="UNVERIFIED")
    return dict(result,lower_mm=lower)


def check(strokes, spec):
    pairs = []
    for obs in spec["obstacles"]:
        pairs.append(_tip(strokes,obs,spec["tip_mm"]))
        for kind in ("crank","rod"):
            for i in (0,1):
                pairs.append(_capsule(strokes,obs,kind,i,spec[kind+"_mm"],spec["depth"]))
    statuses = {p["status"] for p in pairs}
    return dict(status="FAIL" if "FAIL" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else "PASS"),
                pairs=pairs)
