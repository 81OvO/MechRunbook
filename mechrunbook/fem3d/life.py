"""Closed-block Miner screens at every TET4 material point."""

from ..structural.fatigue import _closed_pairs, _interval, _principal, deviator, estimate
from ..structural.numerics import dot, number, require, vector


_DIGITS = 9


def _cycles(steps, element, d, method, material):
    """Trace the direction governing this bound, including out-of-table cycles."""
    raw = [step["stress_MPa"][element] for step in steps[:-1]]
    if len(d) == 3:
        u, v, w = d
        weights = (u*u, v*v, w*w, 2*u*v, 2*v*w, 2*w*u)
        projected = [dot(weights, s) for s in raw]
    else:
        projected = [dot(d, deviator(s)) for s in raw]
    ultimate = material["ultimate_MPa"]
    curve = [(n, a if method == "goodman" else b) for n, a, b in material["sn"]]
    for i, j in _closed_pairs([round(p, _DIGITS) for p in projected]):
        amplitude = abs(projected[i] - projected[j])/2
        mean = ((projected[i]+projected[j])/2 if len(d) == 3 else
                _principal([(x+y)/2 for x, y in zip(raw[i], raw[j])]))
        effective = amplitude
        if method == "goodman":
            effective = amplitude/(1-max(0, mean)/ultimate) if mean < ultimate else None
        low, high = _interval(effective, curve)
        yield dict(frames=[i, j], amplitude_MPa=amplitude, mean_MPa=mean,
                   effective_amplitude_MPa=effective, damage_lower=low, damage_upper=high)


def evaluate(steps, material, repeats):
    """Inputs are solved frames and a validated material with both S-N columns.

    Damage is cumulative over repeats, cycles describe a single block. For each
    method, maximize the lower and upper damage independently across elements
    and directions. Invert these bounds in reverse order for blocks to D=1.
    """
    require(type(repeats) is int and 1 <= repeats <= 10**12, "invalid block count")
    require(isinstance(material, dict) and material.get("sn"), "missing S-N data")
    number(material.get("ultimate_MPa"), "ultimate_MPa", 1e-6)
    require(isinstance(steps, list) and len(steps) >= 3, "expected a repeated block")
    fields = [s.get("stress_MPa") if isinstance(s, dict) else None for s in steps]
    require(all(isinstance(s, list) and s and len(s) == len(fields[0]) for s in fields),
            "expected stress at the same elements in every frame")
    require(fields[0] == fields[-1], "stress history does not close")
    methods = {key: {"peak_amplitude_MPa": 0.} for key in ("goodman", "max_mean")}
    for element, series in enumerate(zip(*fields)):
        for s in series:
            vector(s, 6, "stress_MPa")
        point = estimate(series, material, repeats, [], reversal_decimals=_DIGITS)
        for key, row in methods.items():
            stats = point[key]
            a, b = row["peak_amplitude_MPa"], stats["peak_amplitude_MPa"]
            row["peak_amplitude_MPa"] = None if a is None or b is None else max(a, b)
            for bound in ("lower", "upper"):
                if (bound not in row or row[bound] is not None and
                        (stats[bound] is None or stats[bound] > row[bound])):
                    row[bound] = stats[bound]
                    row[bound+"_element"] = element
                    row[bound+"_direction"] = stats[bound+"_direction"]
    for key, row in methods.items():
        for bound in ("lower", "upper"):
            cycles = list(_cycles(steps, row[bound+"_element"], row[bound+"_direction"],
                                  key, material))
            row[bound+"_cycles"] = len(cycles)
            row[bound+"_cycle_details"] = cycles
        low, high = row["lower"], row["upper"]
        row["life_blocks_lower"] = 0. if high is None else repeats/high if high else None
        row["life_blocks_upper"] = repeats/low if low else None
    return dict(repeats=repeats, elements=len(fields[0]), reversal_decimals=_DIGITS,
                projections=14, **methods)
