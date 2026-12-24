"""Static envelope and counted-cycle fatigue screening, N, mm and MPa."""
from itertools import pairwise
from math import degrees, exp, hypot, log1p, pi, sqrt

from .inputs import fields, label, model, number, rational, rows
from .motion import prepare


def _validate(request):
    if type(request) is not dict or request.get("mode") not in ("course", "engineering"):
        raise ValueError("expected course or engineering mode")
    spec = {k:v for k,v in request.items() if k != "prices" or request["mode"] == "engineering"}
    optional = ["prices"] if spec["mode"] == "engineering" else []
    fields(spec, "shaft", "schema", "model", "mode", "length_mm", "material", "limits",
           "process", "candidates", "blocks", "motion", *optional)
    model(spec, "smooth_round_shaft")
    number(spec["length_mm"], "length_mm", 1, 1e5)

    mat = spec["material"]
    fields(mat, "material", "source", "E_MPa", "nu", "yield_MPa", "ultimate_MPa", "sn")
    label(mat["source"], "material source")
    number(mat["E_MPa"], "E_MPa", 1000, 1e6)
    number(mat["nu"], "nu", 0, .499)
    number(mat["yield_MPa"], "yield_MPa", 1, mat["E_MPa"])
    number(mat["ultimate_MPa"], "ultimate_MPa", mat["yield_MPa"], mat["E_MPa"])
    table = rows(mat["sn"], "sn", 2, 64)
    for item in table:
        n, s = rows(item, "S-N point", 2, 2)
        number(n, "cycles to failure", 1, 10**15, integer=True)
        number(s, "S-N amplitude", .001, mat["ultimate_MPa"])
    if any(n >= nn or s <= ss for (n,s),(nn,ss) in pairwise(table)):
        raise ValueError("S-N cycles must increase and stress must decrease strictly")

    limits = spec["limits"]
    fields(limits, "limits", "min_d_mm", "max_d_mm", "max_ra_um", "max_bend_mm",
           "max_twist_deg", "yield_factor", "max_damage")
    number(limits["min_d_mm"], "min_d_mm", .1, 10000)
    number(limits["max_d_mm"], "max_d_mm", limits["min_d_mm"], 10000)
    number(limits["max_ra_um"], "max_ra_um", .001, 1000)
    number(limits["max_bend_mm"], "max_bend_mm", 0, 1e5)
    number(limits["max_twist_deg"], "max_twist_deg", 0, 360)
    number(limits["yield_factor"], "yield_factor", 1, 100)
    number(limits["max_damage"], "max_damage", 1e-9, 1)

    process = spec["process"]
    fields(process, "process", "source", "min_half_band_mm", "min_ra_um", "max_length_mm",
           "max_blank_mm")
    label(process["source"], "process source")
    number(process["min_half_band_mm"], "min_half_band_mm", .000001, 100)
    number(process["min_ra_um"], "min_ra_um", .001, 1000)
    number(process["max_length_mm"], "max_length_mm", 1, 1e5)
    number(process["max_blank_mm"], "max_blank_mm", .1, 20000)
    ids = set()
    for c in rows(spec["candidates"], "candidates", 1, 64):
        fields(c, "candidate", "id", "d_mm", "half_band_mm", "blank_mm", "ra_um", "operations")
        key = label(c["id"], "candidate")
        if key in ids:
            raise ValueError("duplicate candidate")
        ids.add(key)
        number(c["d_mm"], "d_mm", .1, 10000)
        number(c["half_band_mm"], "half_band_mm", 1e-6, c["d_mm"]/2)
        number(c["blank_mm"], "blank_mm", .1, 20000)
        number(c["ra_um"], "ra_um", .001, 1000)
        number(c["operations"], "operations", 1, 10000, integer=True)

    if "prices" in spec:
        p = spec["prices"]
        fields(p, "prices", "source", "unit_fen")
        label(p["source"], "quote source")
        fields(p["unit_fen"], "one all-in unit quote per candidate", *sorted(ids))
        for price in p["unit_fen"].values():
            number(price, "unit_fen", 1, 10**12, integer=True)

    loads = []
    for block in rows(spec["blocks"], "blocks", 1, 64):
        fields(block, "block", "cycles", "a", "b")
        number(block["cycles"], "cycles", 1, 10**15, integer=True)
        for end in (block["a"], block["b"]):
            fields(end, "end load", "tension_N", "Mx_Nmm", "My_Nmm", "T_Nmm")
            number(end["tension_N"], "tension_N", 0, 1e9)
            for k in ("Mx_Nmm", "My_Nmm", "T_Nmm"):
                number(end[k], k, -1e12, 1e12)
            loads.extend(end.values())
    if not any(loads):
        raise ValueError("at least one nonzero end load required")
    return spec


def _life(stress, table):
    """Piecewise log-log interpolation. Never credit more than the final test life."""
    if stress > table[0][1]:
        return None, "ABOVE_CURVE"
    if stress < table[-1][1]:
        return table[-1][0], "LAST_POINT_BOUND"
    for n, s in table:
        if stress == s:
            return n, "ANCHOR"
    for (n, s), (nn, ss) in pairwise(table):
        if ss < stress < s:
            ratio = log1p((s-stress)/stress)/log1p((s-ss)/ss)
            return min(nn, max(n, n*exp(ratio*log1p((nn-n)/n)))), "INTERPOLATED"
    raise ArithmeticError("no S-N bracket")


def _stress(end, d):
    bending = hypot(end["Mx_Nmm"], end["My_Nmm"])
    normal = 4*abs(end["tension_N"])/(pi*d**2) + 32*bending/(pi*d**3)
    shear = 16*abs(end["T_Nmm"])/(pi*d**3)
    return dict(normal_MPa=normal, shear_MPa=shear, vm_MPa=hypot(normal, sqrt(3)*shear))


def _block(block, d, length, mat):
    a, b = block["a"], block["b"]
    e = mat["E_MPa"]
    g = e/(2*(1 + mat["nu"]))
    inertia = pi*d**4/64
    ends = []
    for end in (a, b):
        bend = hypot(end["Mx_Nmm"], end["My_Nmm"])*length**2/(2*e*inertia)
        twist = degrees(abs(end["T_Nmm"])*length/(2*g*inertia))
        ends.append(dict(_stress(end, d), bend_mm=bend, twist_deg=twist))
    # The normal-stress envelope may peak at different angular positions for
    # mean and amplitude. Adding them in Goodman is conservative for this model.
    mean = _stress({k:(a[k]+b[k])/2 for k in a}, d)["vm_MPa"]
    amp = _stress({k:(b[k]-a[k])/2 for k in a}, d)["vm_MPa"]
    corrected, life, damage = None, None, None
    if not amp:
        basis, damage = "STATIC_ONLY", 0
    elif mean >= mat["ultimate_MPa"]:
        basis = "GOODMAN_DOMAIN"
    else:
        corrected = amp/(1 - mean/mat["ultimate_MPa"])
        life, basis = _life(corrected, mat["sn"])
        if life is not None:
            damage = block["cycles"]/life
    return dict(ends=ends, cycles=block["cycles"], mean_MPa=mean, amplitude_MPa=amp,
                goodman_MPa=corrected, life_cycles=life, basis=basis, damage=damage)


def _evaluate(spec, c, motion):
    d, band = rational(c["d_mm"]), rational(c["half_band_mm"])
    small, large = d - band, d + band
    length, mat, p, limits = (spec[k] for k in ("length_mm","material","process","limits"))
    blocks = [_block(block, float(small), length, mat) for block in spec["blocks"]]
    ends = [end for block in blocks for end in block["ends"]]
    peak = max(end["vm_MPa"] for end in ends)
    bend = max(end["bend_mm"] for end in ends)
    twist = max(end["twist_deg"] for end in ends)
    damage = None
    if all(b["damage"] is not None for b in blocks):
        # Accumulate the reported cycle lives before rounding each damage ratio.
        damage = sum(b["cycles"]/rational(b["life_cycles"]) for b in blocks
                     if b["life_cycles"] is not None)
    sweep = motion(large/2)
    checks = {
        "min_d_mm": small >= rational(limits["min_d_mm"]),
        "max_d_mm": large <= rational(limits["max_d_mm"]),
        "blank_mm": large <= rational(c["blank_mm"]) <= rational(p["max_blank_mm"]),
        "length_mm": length <= p["max_length_mm"],
        "half_band_mm": c["half_band_mm"] >= p["min_half_band_mm"],
        "ra_um": p["min_ra_um"] <= c["ra_um"] <= limits["max_ra_um"],
        "yield": peak <= mat["yield_MPa"]/limits["yield_factor"],
        "max_bend_mm": bend <= limits["max_bend_mm"],
        "max_twist_deg": twist <= limits["max_twist_deg"],
        "motion_allowance": bend <= spec["motion"]["radius_allowance_mm"],
        "motion": sweep["status"] == "PASS",
        "fatigue": damage is not None and damage <= rational(limits["max_damage"]),
    }
    row = dict(c, d_min_mm=float(small), d_max_mm=float(large), peak_vm_MPa=peak,
               bend_mm=bend, twist_deg=twist, blocks=blocks,
               damage=float(damage) if damage is not None else None,
               spectra_to_unit_damage=float(1/damage) if damage else None,
               spectra_to_limit=float(rational(limits["max_damage"])/damage) if damage else None,
               motion=sweep, failed=[k for k,v in checks.items() if not v], passed=all(checks.values()))
    if spec["mode"] == "engineering":
        row["cost"] = dict(source=spec["prices"]["source"], total_fen=spec["prices"]["unit_fen"][c["id"]])
    return row


def solve(request):
    """Select one fully compliant shaft from a finite catalog, with rejection witnesses."""
    spec = _validate(request)
    motion = prepare(spec["motion"], shaft=True)
    candidates = [_evaluate(spec, c, motion) for c in spec["candidates"]]
    rank = (["total_fen"] if spec["mode"] == "engineering" else []) + ["operations", "d_mm", "id"]

    def order(row):
        return tuple(row["cost"][k] if k == "total_fen" else row[k] for k in rank)

    winner = min((row for row in candidates if row["passed"]), key=order, default=None)
    return dict(schema=1, model=spec["model"], mode=spec["mode"], engineering_release=False,
                status="PASS" if winner else "FAIL", recommended=winner["id"] if winner else None,
                rank=rank, material_source=spec["material"]["source"],
                process_source=spec["process"]["source"], candidates=candidates)
