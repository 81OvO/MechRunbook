"""Deterministic, exhaustive search over stock rectangular bars and tubes."""

from itertools import product
from math import pi, sqrt
import re

from ..fea.element import operators


LIMITS = ("max_mass_kg", "max_stress_MPa", "max_deflection_mm", "min_stiffness_N_mm",
          "min_frequency_Hz", "min_buckling_factor")
GRID = ("widths_mm", "heights_mm", "walls_mm")
RATES = ("stock_fen_per_kg", "cut_fen", "deburr_fen_per_contour")
COMPLEXITY = ("parts", "joints", "operations", "inner_contours")


def _fields(obj, name, *keys):
    if type(obj) is not dict or set(obj) != set(keys):
        raise ValueError(f"{name}: expected exactly {', '.join(keys)}")


def _number(value, name, lo, hi, *, integer=False):
    kinds = (int,) if integer else (int, float)
    if type(value) not in kinds or not lo <= value <= hi:
        raise ValueError(f"{name}: expected {'integer' if integer else 'number'} in [{lo}, {hi}]")


def _rates(prices):
    _fields(prices, "prices", "source", "solid", "tube")
    source = prices["source"]
    if type(source) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", source):
        raise ValueError("prices.source must be an ASCII reference of 1 to 64 characters")
    for section in ("solid", "tube"):
        _fields(prices[section], "prices."+section, *RATES)
        for key in RATES:
            _number(prices[section][key], f"prices.{section}.{key}", 1, 10**7, integer=True)


def normalize(request):
    """Omit all pricing before validating or exporting a course request."""
    if type(request) is not dict or request.get("mode") not in ("engineering", "course"):
        raise ValueError("set mode explicitly to engineering or course")
    keys = ("schema", "mode", "length_mm", "material", "force_y_N", "compression_N", "grid", "limits")
    if request["mode"] == "course":
        spec = {k: v for k, v in request.items() if k != "prices"}
        _fields(spec, "request", *keys)
    else:
        spec = dict(request)
        _fields(spec, "request", *keys, "prices")
        _rates(spec["prices"])
    if type(spec["schema"]) is not int or spec["schema"] != 1:
        raise ValueError("schema must be integer 1")
    _number(spec["length_mm"], "length_mm", 100, 10000, integer=True)
    _number(spec["compression_N"], "compression_N", 0.001, 1e6)
    _number(spec["force_y_N"], "force_y_N", -1e6, 1e6)
    if abs(spec["force_y_N"]) < 0.001:
        raise ValueError("force_y_N magnitude must be at least 0.001 N")
    mat = spec["material"]
    _fields(mat, "material", "E_MPa", "density_kg_m3")
    _number(mat["E_MPa"], "E_MPa", 100, 1e6)
    _number(mat["density_kg_m3"], "density_kg_m3", 100, 30000, integer=True)
    _fields(spec["limits"], "limits", *LIMITS)
    for key in LIMITS:
        _number(spec["limits"][key], key, 1e-8, 1e10)
    grid = spec["grid"]
    _fields(grid, "grid", *GRID)
    for key in GRID:
        values = grid[key]
        if type(values) is not list or not 1 <= len(values) <= 32:
            raise ValueError(f"grid.{key} must contain 1 to 32 integers")
        for value in values:
            _number(value, key, 1, 1000, integer=True)
        if len(set(values)) != len(values):
            raise ValueError("duplicate grid entry in "+key)
    widths, heights, walls = (grid[key] for key in GRID)
    if min(widths+heights) <= 2*max(walls):
        raise ValueError("each tube must have a positive interior width and height")
    if spec["length_mm"] < 10*max(widths+heights):
        raise ValueError("length must be at least 10 times the largest outer dimension")
    if len(widths)*len(heights)*(len(walls)+1) > 4096:
        raise ValueError("at most 4096 candidates")
    spec["grid"] = {k: sorted(grid[k]) for k in GRID}
    return spec


def _cost(rates, mass_ug, inner):
    # One kg is 10^9 micrograms. Round half up using only integer arithmetic.
    stock = (mass_ug*rates["stock_fen_per_kg"] + 500_000_000)//1_000_000_000
    cut = rates["cut_fen"]
    deburr = (1+inner)*rates["deburr_fen_per_contour"]
    return dict(stock_fen=stock, cut_fen=cut, deburr_fen=deburr, total_fen=stock+cut+deburr)


def _check(key, limit, metrics):
    kind, field = key.split("_", 1)
    value = metrics[field]
    margin = limit-value if kind == "max" else value-limit
    return dict(key=key, actual=value, op="<=" if kind == "max" else ">=", limit=limit,
                margin=margin, passed=margin >= 0)


def _candidate(spec, iteration, b, h, t):
    length, mat = spec["length_mm"], spec["material"]
    e, force = mat["E_MPa"], abs(spec["force_y_N"])
    section = "tube" if t else "solid"
    key = f"T-{b}x{h}x{t}" if t else f"S-{b}x{h}"
    wi, hi = (b-2*t, h-2*t) if t else (0, 0)
    area = b*h - wi*hi
    ix, iy = (b*h**3 - wi*hi**3)/12, (h*b**3 - hi*wi**3)/12
    # Y translation uses Ix. The first free mode and global bifurcation use min(Ix,Iy).
    weak = "y" if ix < iy else "x" if iy < ix else "xy"
    mass_ug = area*length*mat["density_kg_m3"]
    mass = mass_ug/1e9
    stiffness = 3*e*ix/length**3
    stress = force*length*h/(2*ix)
    frequency = 1.875104068711961**2*sqrt(1000*e*min(ix,iy)/(length**3*mass))/(2*pi)
    critical = pi**2*e*min(ix,iy)/(4*length**2)
    metrics = dict(area_mm2=area, Ix_mm4=ix, Iy_mm4=iy, mass_kg=mass, weight_N=mass*9.80665,
                   stiffness_N_mm=stiffness, stress_MPa=stress, deflection_mm=force/stiffness,
                   frequency_Hz=frequency, critical_load_N=critical, buckling_factor=critical/spec["compression_N"])
    inner = int(t > 0)
    complexity = dict(parts=1, joints=0, operations=2+inner, inner_contours=inner)
    checks = [_check(k, spec["limits"][k], metrics) for k in LIMITS]
    reasons = [c["key"] for c in checks if not c["passed"]]
    row = dict(id=key, iteration=iteration, section=section, width_x_mm=b, height_y_mm=h, wall_mm=t,
               complexity=complexity, weak_axis=weak, metrics=metrics, checks=checks,
               feasible=not reasons, reasons=reasons, pareto=False)
    if spec["mode"] == "engineering":
        row["cost"] = _cost(spec["prices"][section], mass_ug, inner)
    return row


def _objectives(row):
    first = (row["cost"]["total_fen"] if "cost" in row else
             tuple(row["complexity"][key] for key in COMPLEXITY))
    return first, row["metrics"]["mass_kg"], -row["metrics"]["stiffness_N_mm"]


def _frontier(rows):
    # Lexicographic order puts every possible strict dominator before its target.
    # Equal objective triples remain separate, even if their identifiers differ.
    front = []
    for row in rows:
        if not row["feasible"]:
            break
        obj = _objectives(row)
        if any(other != obj and other[1] <= obj[1] and other[2] <= obj[2] for other in front):
            continue
        row["pareto"] = True
        front.append(obj)
        yield row["id"]


def _recheck(spec, row):
    """Re-evaluate the winner with the 0.22 dimensionless Hermite beam operator."""
    u, curvature, residual, modes, buckling = operators(32)
    length, e = spec["length_mm"], spec["material"]["E_MPa"]
    b, h, t = row["width_x_mm"], row["height_y_mm"], row["wall_mm"]
    # Independent SI section calculation. The uniform beam depends only on A and I.
    width, height, wall = b/1000, h/1000, t/1000
    wi, hi = (width-2*wall, height-2*wall) if t else (0, 0)
    span = length/1000
    mass = spec["material"]["density_kg_m3"]*(width*height-wi*hi)*span
    ix = (width*height**3-wi*hi**3)/12
    iy = (height*width**3-hi*wi**3)/12
    k = e*1e6*ix/span**3
    weak = e*1e6*min(ix,iy)/span**3
    force = abs(spec["force_y_N"])
    critical = buckling[0][0]*weak*span
    metrics = dict(stress_MPa=force*span*max(map(abs,curvature))*height/(2*ix*1e6),
                   deflection_mm=force*u[-2]*1000/k, stiffness_N_mm=k/(1000*u[-2]),
                   frequency_Hz=sqrt(modes[0][0]*weak/mass)/(2*pi), critical_load_N=critical,
                   buckling_factor=critical/spec["compression_N"])
    err = max(abs(value/row["metrics"][key]-1) for key,value in metrics.items())
    if err > 1e-5 or max(residual, modes[0][2], buckling[0][2]) > 1e-7:
        raise ArithmeticError("independent beam recheck failed")
    return dict(id=row["id"], elements=32, metrics=metrics, max_relative_error=err, passed=True)


def solve(request: dict) -> dict:
    """Return ranked candidates, a feasible Pareto set and one reproducible recommendation."""
    spec = normalize(request)
    widths, heights, walls = (spec["grid"][key] for key in GRID)
    grid = product(widths, heights, [0,*walls])
    rows = [_candidate(spec, i, *dims) for i,dims in enumerate(grid,1)]
    rows.sort(key=lambda r: (not r["feasible"], *_objectives(r), r["id"]))
    pareto = list(_frontier(rows))
    count = sum(r["feasible"] for r in rows)
    return dict(schema=1, mode=spec["mode"], status="PASS" if count else "FAIL", total=len(rows),
                feasible_count=count, pareto_count=len(pareto), pareto=pareto, candidates=rows,
                recommended=rows[0]["id"] if count else None, recheck=_recheck(spec,rows[0]) if count else None)
