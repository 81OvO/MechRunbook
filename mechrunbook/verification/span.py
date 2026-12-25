"""Load transfer in a smooth rotating shaft supported on two solid posts."""
from copy import deepcopy
from math import hypot, isclose, pi, sqrt

from .inputs import fields, label, model, number, rational, rows


def _basis(obj, name, assumptions):
    source = obj["source"]
    if (type(source) is not str or not source.strip() or not source.isprintable()
            or len(source) > 512 or obj["basis"] not in ("assumed", "documented")):
        raise ValueError(f"{name} needs a printable source and assumed or documented basis")
    if obj["basis"] == "assumed":
        assumptions.append(name)


def _validate(spec):
    assumptions = []
    fields(spec, "span", "schema", "model", "shaft", "posts", "limits", "cases")
    model(spec, "rotating_span")
    shaft, posts, limits = spec["shaft"], spec["posts"], spec["limits"]
    fields(shaft, "shaft", "span_mm", "d_mm", "material")
    length = number(shaft["span_mm"], "span_mm", 1, 1e5)
    number(shaft["d_mm"], "shaft.d_mm", .1, 1e4)
    fields(posts, "posts", "material", "left", "right")
    for side in ("left", "right"):
        post = posts[side]
        fields(post, side, "d_mm", "length_mm", "K")
        number(post["d_mm"], side+".d_mm", .1, 1e4)
        number(post["length_mm"], side+".length_mm", .1, 1e5)
        number(post["K"], side+".K", .5, 10)
    for name, part, extra in (("shaft", shaft, ("tested_cycles", "reversed_bending_MPa")),
                              ("posts", posts, ("proportional_limit_MPa",))):
        mat = part["material"]
        fields(mat, name+".material", "id", "basis", "source", "E_MPa", "yield_MPa", *extra)
        label(mat["id"], name+".material")
        _basis(mat, name+".material", assumptions)
        number(mat["E_MPa"], "E_MPa", 1e3, 1e6)
        number(mat["yield_MPa"], "yield_MPa", 1, mat["E_MPa"])
        number(mat[extra[-1]], extra[-1], .001, mat["yield_MPa"])
    number(shaft["material"]["tested_cycles"], "tested_cycles", 1, 10**15, integer=True)
    if (shaft["material"]["id"] == posts["material"]["id"] and
            any(shaft["material"][k] != posts["material"][k] for k in ("E_MPa", "yield_MPa"))):
        raise ValueError("conflicting properties for the same material id")
    factors = ("yield_factor", "fatigue_factor", "buckling_factor")
    fields(limits, "limits", "basis", "source", "deflection_mm", *factors)
    _basis(limits, "limits", assumptions)
    for key in factors:
        number(limits[key], key, 1, 100)
    number(limits["deflection_mm"], "deflection_mm", 1e-9, 1e5)
    ids = set()
    for case in rows(spec["cases"], "cases", 1, 128):
        fields(case, "case", "id", "basis", "source", "force_N", "x_mm", "cycles")
        key = label(case["id"], "case")
        if key.casefold() in ids:
            raise ValueError("duplicate load case")
        ids.add(key.casefold())
        _basis(case, "case."+key, assumptions)
        number(case["force_N"], "force_N", 1e-6, 1e9)
        number(case["x_mm"], "x_mm", 1e-6, length)
        if rational(length) - rational(case["x_mm"]) < rational(1e-6):
            raise ValueError("load must be inside span, at least 1e-6 mm from either end")
        number(case["cycles"], "cycles", 1, 10**15, integer=True)
    return assumptions


def _check(demand, allowable, unit, applicable=True):
    if not applicable:
        return dict(demand=demand, allowable=None, unit=unit, margin=None,
                    utilization=None, status="UNVERIFIED")
    return dict(demand=demand, allowable=allowable, unit=unit, margin=allowable-demand,
                utilization=demand/allowable, status="PASS" if demand <= allowable else "FAIL")


def _rollup(statuses):
    return "FAIL" if "FAIL" in statuses else "UNVERIFIED" if "UNVERIFIED" in statuses else "PASS"


def _post(spec, side, load, checks):
    post, mat, limits = spec["posts"][side], spec["posts"]["material"], spec["limits"]
    d = post["d_mm"]
    area = pi*d**2/4
    slenderness = post["K"]*post["length_mm"]/(d/4)
    stress = pi**2*mat["E_MPa"]/slenderness**2
    elastic = stress <= mat["proportional_limit_MPa"]
    checks[side+"_compression"] = _check(load/area, mat["yield_MPa"]/limits["yield_factor"], "MPa")
    checks[side+"_buckling"] = _check(load, stress*area/limits["buckling_factor"], "N", elastic)
    return dict(compression_N=load, area_mm2=area, slenderness=slenderness,
                euler_stress_MPa=stress, elastic_domain=elastic,
                critical_N=stress*area if elastic else None)


def _case(spec, case):
    shaft, limits = spec["shaft"], spec["limits"]
    length, d, mat = shaft["span_mm"], shaft["d_mm"], shaft["material"]
    force, a = case["force_N"], case["x_mm"]
    # Preserve decimal clearances near the right support.
    b = float(rational(length)-rational(a))
    left, right = force*b/length, force*a/length
    if not (isclose(left+right, force, rel_tol=1e-12)
            and isclose(right*length, force*a, rel_tol=1e-12)):
        raise ArithmeticError("reaction equilibrium mismatch")
    moment = left*a
    bend = 32*moment/(pi*d**3)
    shear = 4*max(left,right)/(3*pi*d**2/4)
    # Upper bound using independent maxima, not a local stress state.
    equivalent = hypot(bend, sqrt(3)*shear)
    inertia = pi*d**4/64
    # Measure z from the support farther from the point force.
    near = min(a,b)
    z = sqrt((length**2-near**2)/3)
    peak = length-z if a < b else z
    delta = force*near*z**3/(3*length*mat["E_MPa"]*inertia)
    domain = []
    if rational(length) < 10*rational(d):
        domain.append("span_to_diameter_below_10")
    if delta > .01*length:
        domain.append("deflection_exceeds_1_percent_span")
    fatigue = case["cycles"] <= mat["tested_cycles"]
    checks = {
        "shaft_yield_bound": _check(equivalent, mat["yield_MPa"]/limits["yield_factor"], "MPa"),
        "shaft_shear": _check(shear, mat["yield_MPa"]/(sqrt(3)*limits["yield_factor"]), "MPa"),
        "deflection": _check(delta, limits["deflection_mm"], "mm", not domain),
        "reversed_bending": _check(bend, mat["reversed_bending_MPa"]/limits["fatigue_factor"],
                                   "MPa", fatigue),
    }
    if not fatigue:
        domain.append("cycles_beyond_test")
    reactions = dict(left=left, right=right)
    posts = {side:_post(spec, side, load, checks) for side, load in reactions.items()}
    domain.extend(side+"_outside_elastic_euler" for side,p in posts.items() if not p["elastic_domain"])
    controlling = max((k for k,c in checks.items() if c["utilization"] is not None),
                      key=lambda k: checks[k]["utilization"])
    return dict(id=case["id"], reactions_N=reactions, force_residual_N=left+right-force,
                moment_residual_Nmm=right*length-force*a, peak_moment_Nmm=moment,
                bending_MPa=bend, shear_MPa=shear, inertia_mm4=inertia,
                deflection_mm=delta, peak_x_mm=peak, posts=posts, checks=checks,
                controlling=controlling, domain_issues=domain,
                screening_status=_rollup([c["status"] for c in checks.values()]))


def span(request):
    """Screen independent constant-amplitude duties. No cumulative life or release."""
    assumptions = _validate(request)
    cases = [_case(request, c) for c in request["cases"]]
    screening = _rollup([c["screening_status"] for c in cases])
    status = "UNVERIFIED" if assumptions and screening == "PASS" else screening
    critical = max(cases, key=lambda c:c["checks"][c["controlling"]]["utilization"])
    return dict(schema=1, model=request["model"], status=status, engineering_release=False,
                screening_status=screening, assumptions=assumptions, inputs=deepcopy(request),
                controlling=dict(case=critical["id"], check=critical["controlling"]), cases=cases)
