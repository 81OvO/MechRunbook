"""Discrete, fixed-direction cyclic screening of one material point at a time."""

from math import acos, cos, fsum, hypot, log, sqrt

from .numerics import dot, require, vector


def deviator(s):
    x, y, z, xy, yz, zx = s
    r = sqrt(3)
    return (r*(x-y)/2, (x+y-2*z)/2, r*xy, r*yz, r*zx)


def _principal(s):
    """Largest eigenvalue of a real symmetric tensor."""
    x, y, z, a, b, c = s
    q = (x+y+z)/3
    x, y, z = x-q, y-q, z-q
    p = sqrt((x*x+y*y+z*z+2*(a*a+b*b+c*c))/6)
    if p < 1e-95:
        return q
    det = x*y*z + 2*a*b*c - x*b*b - y*c*c - z*a*a
    angle = acos(max(-1, min(1, det/(2*p**3))))/3
    return q + 2*p*cos(angle)


def _closed_pairs(values):
    """Full cycles on a periodic record without the duplicate final sample."""
    # Collapse flat steps before testing the two neighbours at each reversal.
    idx = [i for i, x in enumerate(values) if x != values[i-1]]
    if not idx:
        return
    rev = [i for j, i in enumerate(idx)
           if (values[idx[j-1]] < values[i]) == (values[idx[(j+1) % len(idx)]] < values[i])]
    start = max(range(len(rev)), key=lambda j: values[rev[j]])
    stack = []
    for i in rev[start:] + rev[:start+1]:
        stack.append(i)
        while len(stack) >= 3:
            a, b, c = stack[-3:]
            if abs(values[c]-values[b]) < abs(values[b]-values[a]):
                break
            yield a, b
            del stack[-3:-1]
    require(len(stack) == 1, "unresolved cyclic reversals")


def _interval(amp, curve):
    if amp is None or amp > curve[0][1]:
        return 0., None
    if amp < curve[-1][1]:
        return 0., 1/curve[-1][0]
    for (n, a), (m, b) in zip(curve, curve[1:]):
        if amp >= b:
            cycles = n*(m/n)**(log(amp/a)/log(b/a))
            return 1/cycles, 1/cycles
    raise ValueError("invalid S-N curve")


def directions(extra):
    """Three normal axes, six diagonal normals and five signed J2 axes."""
    require(type(extra) is list and len(extra) <= 512, "invalid extra projections")
    axes = [[1 if i == j else 0 for i in range(3)] for j in range(3)]
    faces = [[x+sign*y for x, y in zip(axes[i], axes[i-1])]
             for i in range(3) for sign in (-1, 1)]
    basis = [[1 if i == j else 0 for i in range(5)] for j in range(5)]
    for v in axes + faces + basis + extra:
        require(type(v) is list and len(v) in (3, 5), "directions must have 3 or 5 components")
        length = hypot(*vector(v, len(v), "direction"))
        require(length > 1e-15, "zero direction")
        yield [x/length for x in v]


def estimate(steps, material, reps, extra, reversal_decimals=None):
    """Return independent extrema across signed projections. Never add directions."""
    curves = {"goodman": [(n, a) for n, a, _ in material["sn"]],
              "max_mean": [(n, b) for n, _, b in material["sn"]]}
    summary = {name: dict(lower=0., upper=0., peak_amplitude_MPa=0., cycles=0,
                          lower_direction=None, upper_direction=None) for name in curves}
    ultimate = material["ultimate_MPa"]
    raw = steps[:-1]
    dev = [deviator(x) for x in raw]
    for d in directions(extra):
        if len(d) == 3:
            u, v, w = d
            weights = (u*u, v*v, w*w, 2*u*v, 2*v*w, 2*w*u)
            projection = [dot(weights, s) for s in raw]
        else:
            projection = [dot(d, s) for s in dev]
        amps = {"goodman": [], "max_mean": []}
        # A specified numerical plateau resolution affects reversal detection only.
        levels = (projection if reversal_decimals is None
                  else [round(v, reversal_decimals) for v in projection])
        for i, j in _closed_pairs(levels):
            a = abs(projection[i]-projection[j])/2
            if len(d) == 3:
                mean = (projection[i]+projection[j])/2
            else:
                mean = _principal([(x+y)/2 for x, y in zip(raw[i], raw[j])])
            amps["max_mean"].append(a)
            amps["goodman"].append(a/(1-max(0, mean)/ultimate) if mean < ultimate else None)
        for name, values in amps.items():
            out = summary[name]
            parts = [_interval(a, curves[name]) for a in values]
            low = reps*fsum(p[0] for p in parts)
            high = None if any(p[1] is None for p in parts) else reps*fsum(p[1] for p in parts)
            if low > out["lower"] or out["lower_direction"] is None:
                out.update(lower=low, lower_direction=d)
            if out["upper"] is not None and (high is None or high > out["upper"]
                                             or out["upper_direction"] is None):
                out.update(upper=high, upper_direction=d, cycles=len(values))
            if out["peak_amplitude_MPa"] is not None:
                out["peak_amplitude_MPa"] = (None if None in values
                                             else max([out["peak_amplitude_MPa"]] + values))
    return summary
