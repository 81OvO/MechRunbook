"""Closed-block, fixed-direction fatigue screen for solid Gauss points and bolts."""

from ..structural.fatigue import _closed_pairs, directions


def _cycles(series, data, repeats, mean_bound=None):
    """One projected stress channel at many points. Count nested cycles as well."""
    import numpy as np

    # The final sample is a duplicate under the periodic block assumption.
    s = series[:-1]
    amp_ref = data["amplitude_at_1e6_MPa"]
    ultimate = data["ultimate_MPa"]
    slope = data["slope"]
    rounded = np.round(s, 9)
    high, low = s.max(axis=0), s.min(axis=0)
    means = .5*(high+low) if mean_bound is None else mean_bound
    if np.any(means >= ultimate):
        return dict(status="FAIL", reason="mean_at_or_above_ultimate",
                    point=int(means.argmax()), damage=None)
    # Most paths have only two reversals. Use total variation to identify
    # candidates for multiple ranges, including plateaux and cyclic wraparound.
    span = rounded.max(axis=0)-rounded.min(axis=0)
    variation = abs(rounded-np.roll(rounded, 1, axis=0)).sum(axis=0)
    effective = .5*(high-low)/(1-np.maximum(means, 0.)/ultimate)
    damage = repeats/1e6*(effective/amp_ref)**slope
    damage[span == 0.] = 0.
    for i in np.flatnonzero(variation > 2*span + 1e-10):
        damage[i] = 0.
        for a, b in _closed_pairs(rounded[:, i]):
            mean = (s[a, i]+s[b, i])/2 if mean_bound is None else means[i]
            if mean >= ultimate:
                return dict(status="FAIL", reason="mean_at_or_above_ultimate",
                            point=int(i), damage=None)
            amp = abs(s[a, i]-s[b, i])/2/(1-max(0., mean)/ultimate)
            damage[i] += repeats/1e6*(amp/amp_ref)**slope
    i = int(damage.argmax())
    details = []
    for a, b in _closed_pairs(rounded[:, i]):
        mean = (s[a, i]+s[b, i])/2 if mean_bound is None else means[i]
        amp = abs(s[a, i]-s[b, i])/2
        eff = amp/(1-max(0., mean)/ultimate)
        details.append(dict(samples=[int(a), int(b)], amplitude_MPa=float(amp),
                            mean_MPa=float(mean), equivalent_MPa=float(eff),
                            damage=float(repeats/1e6*(eff/amp_ref)**slope)))
    return dict(status="EVALUATED", damage=float(damage[i]), point=i, cycles=details,
                history_MPa=series[:, i].tolist())


def _projections(s):
    import numpy as np

    x, y, z, xy, yz, zx = s.transpose(2, 0, 1)
    # Max tensile principal over the block bounds the principal stress of
    # every cycle mean. Evaluate that bound once for the five signed J2 axes.
    mat = np.stack([x, xy, zx, xy, y, yz, zx, yz, z], axis=-1).reshape(*x.shape, 3, 3)
    bound = np.linalg.eigvalsh(mat)[..., -1].max(axis=0)
    dev = (3**.5*(x-y)/2, (x+y-2*z)/2, 3**.5*xy, 3**.5*yz, 3**.5*zx)
    for d in directions([]):
        if len(d) == 3:
            a, b, c = d
            yield d, x*a*a+y*b*b+z*c*c+2*(xy*a*b+yz*b*c+zx*c*a), None
        else:
            yield d, dev[d.index(1.)], bound


def screen(stresses, tensions, sizes, specs, area, closure):
    import numpy as np

    repeats = specs["repeats"]
    table = {}
    start = 0
    for part, count in zip(("plate", "left", "right"), sizes, strict=True):
        mat = specs["plate" if part == "plate" else "support"]
        s = np.stack([a[start:start+count].reshape(-1, 6) for a in stresses])
        best = None
        for d, projection, bound in _projections(s):
            row = _cycles(projection, mat, repeats, bound)
            if best is None or row["damage"] is None or row["damage"] > best["damage"]:
                best = dict(row, element=start+row["point"]//8, gauss=row["point"]%8,
                            direction=d, mean_rule="peak_principal" if bound is not None else "cycle_mean")
            if row["damage"] is None:
                break
        table[part] = best
        start += count
    table["bolt"] = _cycles(np.stack(tensions)/area, specs["bolt"], repeats)
    values = [row["damage"] for row in table.values()]
    return dict(repeats=repeats, rule="Goodman_Basquin_Miner", projections=14,
                status="FAIL" if None in values else "PERIODIC_SCREEN" if closure else "TRIAL_ONLY",
                damage=None if None in values else max(values), components=table)
