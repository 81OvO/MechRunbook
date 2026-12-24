"""Closed-loop selection and verification of a rectangular steel cantilever."""
from copy import deepcopy
from decimal import Decimal
from math import hypot, isclose, isfinite, pi, sqrt
import re

from .. import fea, manufacture
from .brief import compile_brief

MATERIAL = dict(E_MPa=210000, nu=0.3, density_kg_m3=7800)
LIMITS = ("max_deflection_mm", "max_stress_MPa", "max_mass_kg", "min_frequency_Hz", "min_buckling_factor")
STAGES = ("requirements", "design", "verify", "correct", "draw")
RATES = ("stock_fen_per_kg", "cut_fen", "trim_fen", "finish_fen")


def _normalize(request):
    if type(request) is not dict:
        raise ValueError("expected a design brief")
    # Drop even malformed or non-copyable course pricing before doing any work.
    spec = {k:v for k,v in request.items() if k != "prices" or request.get("mode") != "course"}
    missing = []

    def fields(obj, prefix, keys):
        if type(obj) is not dict or set(obj)-set(keys):
            raise ValueError(f"expected only {', '.join(keys)} at {prefix or 'root'}")
        missing.extend(prefix+k for k in keys if k not in obj)

    def number(obj, key, low, high, *, integer=False):
        if key not in obj:
            return
        value = obj[key]
        if type(value) not in ((int,) if integer else (int,float)) or not low <= value <= high:
            raise ValueError(f"invalid {key}, expected {'integer ' if integer else ''}in [{low}, {high}]")

    def label(obj, key, pattern):
        if key in obj and (type(obj[key]) is not str or not re.fullmatch(pattern,obj[key])):
            raise ValueError(f"{key} must match {pattern}")

    keys = ["schema","mode","drawing","revision","task","limits","finish","stock","max_attempts"]
    if spec.get("mode") == "engineering" or "prices" in spec:
        keys.append("prices")
    fields(spec, "", keys)
    number(spec,"schema",1,1,integer=True)
    number(spec,"max_attempts",1,32,integer=True)
    label(spec,"mode","engineering|course")
    label(spec,"drawing",r"[A-Z][A-Z0-9-]{0,11}")
    label(spec,"revision",r"[A-Z0-9]{1,3}")
    if "task" in spec:
        task = spec["task"]
        fields(task,"task.",("span_mm","payload_kg","side_N","compression_N"))
        number(task,"span_mm",100,3000,integer=True)
        number(task,"payload_kg",.001,100000)
        number(task,"side_N",-1e6,1e6)
        number(task,"compression_N",.001,1e6)
        if 0 < abs(task.get("side_N",0)) < 1e-8:
            raise ValueError("nonzero side force must have magnitude at least 1e-8 N")
    if "limits" in spec:
        limits = spec["limits"]
        fields(limits,"limits.",LIMITS)
        for k in LIMITS:
            number(limits,k,1e-8,1e10)
    if "finish" in spec:
        finish = spec["finish"]
        fields(finish,"finish.",("lower_mm","upper_mm","ra_um"))
        for k,low,high in (("lower_mm",-5,0),("upper_mm",0,5),("ra_um",.05,50)):
            number(finish,k,low,high)
            if k in finish:
                value = Decimal(str(finish[k]))
                if value != value.quantize(Decimal(".001")):
                    raise ValueError(f"{k} must be a multiple of 0.001")
        if finish.get("lower_mm") == finish.get("upper_mm") == 0:
            raise ValueError("a positive length tolerance band is required")
    if "prices" in spec:
        prices = spec["prices"]
        fields(prices,"prices.",("source",*RATES))
        label(prices,"source",r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}")
        for k in RATES:
            number(prices,k,1,10**7,integer=True)
    if "stock" in spec:
        stock = spec["stock"]
        if type(stock) is not list or not 1 <= len(stock) <= 128:
            raise ValueError("provide 1 to 128 stock options")
        seen = set()
        for i,row in enumerate(stock):
            fields(row,f"stock[{i}].",("width_mm","thickness_mm","blank_width_mm"))
            number(row,"width_mm",5,300,integer=True)
            number(row,"thickness_mm",1,200,integer=True)
            number(row,"blank_width_mm",5,1000,integer=True)
            if "width_mm" in row and "thickness_mm" in row:
                b,h = row["width_mm"],row["thickness_mm"]
                if row.get("blank_width_mm",b) < b or b < h or (b,h) in seen:
                    raise ValueError("each flat section must be unique and fit its blank")
                seen.add((b,h))
                length = spec.get("task",{}).get("span_mm")
                if length and Decimal(length)+Decimal(str(spec.get("finish",{}).get("lower_mm",0))) < 10*b:
                    raise ValueError("minimum length must be at least ten times the larger finished dimension")
    return deepcopy(spec), sorted(missing)


def _loads(spec):
    task = spec["task"]
    worst_length = float(Decimal(task["span_mm"])+Decimal(str(spec["finish"]["upper_mm"])))
    return dict(nominal_length_mm=task["span_mm"], worst_length_mm=worst_length,
                force_x_N=task["side_N"], force_y_N=-task["payload_kg"]*9.80665,
                compression_N=task["compression_N"])


def _estimate(loads, row, combined):
    """Static tip load, unloaded beam frequency, separate axial buckling reference."""
    b,h = row["width_mm"], row["thickness_mm"]
    length = loads["worst_length_mm" if combined else "nominal_length_mm"]
    fx = abs(loads["force_x_N"]) if combined else 0
    fy = abs(loads["force_y_N"])
    e = MATERIAL["E_MPa"]
    ix,iy = b*h**3/12, h*b**3/12
    mass = float(Decimal(b*h*MATERIAL["density_kg_m3"])*Decimal(str(length))/Decimal(1_000_000_000))
    weak = e*min(ix,iy)
    return dict(mass_kg=mass, stress_MPa=6*length*(fx/b+fy/h)/(b*h),
                deflection_mm=hypot(fx/iy,fy/ix)*length**3/(3*e),
                frequency_Hz=1.875104068711961**2*sqrt(1000*weak/(length**3*mass))/(2*pi),
                buckling_factor=pi**2*weak/(4*length**2*loads["compression_N"]))


def _checks(limits, estimate, summary=None, keys=LIMITS):
    for key in keys:
        kind,metric = key.split("_",1)
        upper = kind == "max"
        actual = estimate[metric]
        evidence = {}
        if summary is not None:
            measured = summary["max_abs_stress_MPa" if metric == "stress_MPa" else metric]
            evidence = dict(analytical=actual, fea=measured)
            if metric == "mass_kg":
                # The beam solver independently multiplies binary floats. Require
                # agreement, then use the exact decimal volume for this closed limit.
                if not isclose(actual, measured, rel_tol=1e-14, abs_tol=0):
                    raise ArithmeticError("solver mass disagrees with stock geometry")
                evidence["basis"] = "decimal_volume"
            else:
                actual = (max if upper else min)(actual,measured)
        limit = limits[key]
        yield dict(key=key, actual=actual, op="<=" if upper else ">=", limit=limit,
                   passed=actual <= limit if upper else actual >= limit, **evidence)


def _failed(checks):
    return [c["key"] for c in checks if not c["passed"]]


def _candidate(spec, loads, stock):
    b,h = stock["width_mm"], stock["thickness_mm"]
    trim = stock["blank_width_mm"] > b
    estimate = _estimate(loads,stock,False)
    checks = list(_checks(spec["limits"],estimate))
    item = dict(stock, id=f"B{b}x{h}", operations=2+int(trim), checks=checks, reasons=_failed(checks))
    if spec["mode"] == "engineering":
        p = spec["prices"]
        # Charge nominal-length blank volume, including the edge removed in trimming.
        ug = stock["blank_width_mm"]*h*loads["nominal_length_mm"]*MATERIAL["density_kg_m3"]
        charges = dict(stock_fen=(ug*p["stock_fen_per_kg"]+500_000_000)//1_000_000_000,
                       cut_fen=p["cut_fen"], trim_fen=p["trim_fen"] if trim else 0, finish_fen=p["finish_fen"])
        item["cost"] = dict(source=p["source"],total_fen=sum(charges.values()),**charges)
    return item


def _rank(item):
    operations = item["operations"]
    area = item["width_mm"]*item["thickness_mm"]
    first = (item["cost"]["total_fen"],) if "cost" in item else ()
    return (*first, operations, area, item["id"])


def _trial(row, loads):
    request = dict(schema=1,model="cantilever_rect_z",boundary="clamped_z0",
                   length_mm=loads["worst_length_mm"],width_x_mm=row["width_mm"],height_y_mm=row["thickness_mm"],
                   material=dict(MATERIAL),tip_force_N=dict(x=loads["force_x_N"],y=loads["force_y_N"]),
                   compression_N=loads["compression_N"],elements=32)
    result = fea.solve(request)
    if (result["status"] != "SOLVED" or not result["convergence"]
            or not all(type(v) in (int,float) and isfinite(v) for v in result["summary"].values())
            or not all(c["passed"] is True for c in result["convergence"])
            or not result["max_relative_residual"] <= result["residual_limit"]):
        raise ArithmeticError("numerical verification failed, no design decision")
    return request,result


def _feedback(attempt, remaining, loads, limits):
    """Re-screen only the constraints just falsified. Retain every elimination witness."""
    failed = _failed(attempt["checks"])
    keep = []
    for candidate in remaining:
        metrics = _estimate(loads,candidate,True)
        checks = list(_checks(limits,metrics,keys=failed))
        rejected = bool(_failed(checks))
        attempt["feedback"].append(dict(id=candidate["id"],checks=checks,rejected=rejected))
        if rejected:
            attempt["excluded"].append(candidate["id"])
        else:
            keep.append(candidate)
    return keep


def plan(request):
    """Return normalized brief, decision trace, real solver pairs and optional plate input."""
    brief,_ = compile_brief(request)
    spec,missing = _normalize(brief)
    studies = []
    tasks = {name:dict(id=name,status="SKIPPED") for name in STAGES}
    result = dict(schema=1,mode=spec.get("mode"),status="FAIL",stop="MISSING",missing=missing,
                  recommended=None,total=0,attempt_count=0,remaining=[],tasks=list(tasks.values()),
                  loads={},candidates=[],attempts=[],manufacturing=None,engineering_release=False)
    if missing:
        tasks["requirements"].update(status="FAIL", missing=missing)
        return spec,result,studies,None

    loads = result["loads"] = _loads(spec)
    tasks["requirements"].update(status="PASS", source="task", gravity_m_s2=9.80665,
                                 limits={k:spec["limits"][k] for k in LIMITS}, material=dict(MATERIAL))
    candidates = result["candidates"] = sorted((_candidate(spec,loads,s) for s in spec["stock"]),key=_rank)
    pending = [r for r in candidates if not r["reasons"]]
    result.update(total=len(candidates),stop="EXHAUSTED")
    tasks["design"].update(status="PASS" if pending else "FAIL", nominal_feasible=len(pending),
                           priority="total_fen" if spec["mode"] == "engineering" else "operations")
    while pending and len(studies) < spec["max_attempts"]:
        row = pending.pop(0)
        trial,study = _trial(row,loads)
        studies.append((trial,study))
        checks = list(_checks(spec["limits"],_estimate(loads,row,True),study["summary"]))
        reasons = _failed(checks) + ["warning."+w for w in study["warnings"]]
        entry = dict(iteration=len(studies),id=row["id"],input=trial,summary=study["summary"],
                     checks=checks,reasons=reasons,passed=not reasons,warnings=study["warnings"],
                     feedback=[],excluded=[],next=None)
        result["attempts"].append(entry)
        tasks["verify"].update(status="FAIL" if reasons else "PASS", tool="fea.solve", attempts=len(studies))
        if not reasons:
            plate = dict(schema=1,drawing=spec["drawing"],revision=spec["revision"],material="S235JR",
                         length_mm=loads["nominal_length_mm"],width_mm=row["width_mm"],
                         thickness_mm=row["thickness_mm"],ribs=None,**spec["finish"])
            drawing = manufacture.build(plate)
            if (drawing["status"] != "OK" or drawing["length_max_mm"] != trial["length_mm"]
                    or drawing["bom"][0]["y_mm"] != trial["width_x_mm"]
                    or drawing["bom"][0]["z_mm"] != trial["height_y_mm"]):
                raise ArithmeticError("drawing does not match verified section or length")
            if len(studies)>1:
                tasks["correct"].update(status="PASS")
            tasks["draw"].update(status="PASS",tool="manufacture.build",sheets=drawing["sheets"])
            result.update(status="PASS",stop="VERIFIED",recommended=row["id"],manufacturing=plate)
            break
        tasks["correct"].update(status="FAIL")
        pending = _feedback(entry,pending,loads,spec["limits"])
        if pending and len(studies) == spec["max_attempts"]:
            result["stop"] = "BUDGET"
            break
        if pending:
            entry["next"] = pending[0]["id"]
    result.update(attempt_count=len(studies),remaining=[r["id"] for r in pending])
    return spec,result,studies,result["manufacturing"]


def solve(request: dict) -> dict:
    """Return the design decision and all screening and correction steps."""
    return plan(request)[1]
