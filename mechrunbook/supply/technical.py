"""One screen per SKU and duty, then checks on actual selected pairings."""
from fractions import Fraction

from ..catalog.checks import Screen
from .spec import FORCE_POINT, KINDS


def _scaled(values, k, scale):
    return values[k]*scale if k in values else None


def _support(s, d, v):
    # Ball bearing basic life, pure radial dynamic equivalent load.
    p, n = d["radial_N"], d["speed_rpm"]
    s.compare("speed", v.get("speed"), ">=", n, "rpm")
    s.compare("static", _scaled(v, "static", d["derate"]), ">=", p*d["static_factor"], "N")
    c = _scaled(v, "dynamic", d["derate"])
    life = (c/p)**3 * 10**6/(60*n) if c else None
    s.compare("basic_L10", life, ">=", d["life_h"], "h")


def _cylinder(s, d, v):
    for k, op in (("pressure_min", "<="), ("pressure_max", ">="),
                  ("speed_min", "<="), ("speed_max", ">=")):
        pressure = k.startswith("pressure")
        s.compare(k, v.get(k), op, d["pressure_MPa" if pressure else "speed_mm_s"],
                  "MPa" if pressure else "mm/s")
    s.compare("stroke", v.get("stroke"), "=", d["stroke_mm"], "mm")
    # Lower bound on pi for the force screen. N/mm² = MPa.
    k = Fraction("3.141592653589793")/4*d["pressure_MPa"]*d["efficiency"]
    extension = k*v["bore"]**2 if "bore" in v else None
    retraction = extension - k*v["rod"]**2 if extension and "rod" in v else None
    if v.keys() & FORCE_POINT.keys():
        s.compare("force_pressure", v.get("force_pressure"), "=", d["pressure_MPa"], "MPa")
        extension = _scaled(v, "force_extend", d["efficiency"])
        retraction = _scaled(v, "force_retract", d["efficiency"])
    s.compare("extend", extension, ">=", d["extend_N"], "N")
    s.compare("retract", retraction, ">=", d["retract_N"], "N")
    s.compare("rated_force", v.get("force_max"), ">=", max(d["extend_N"], d["retract_N"]), "N")


def _local(s, kind, d, v):
    if kind in ("drive", "transmission"):
        s.compare("torque", _scaled(v, "torque", d["derate"]), ">=", d["torque_Nm"], "N.m")
        s.compare("speed", v.get("speed"), ">=", d["speed_rpm"], "rpm")
        if kind == "drive":
            s.compare("voltage", v.get("voltage"), "=", d["voltage_V"], "V")
        else:
            s.compare("ratio", v.get("ratio"), "=", d["ratio"], "1")
            if "input_speed_max" in v:
                rpm = _scaled(v, "ratio", d["speed_rpm"])
                s.compare("input_speed", rpm, "<=", v["input_speed_max"], "rpm")
    elif kind == "support":
        _support(s, d, v)
    elif kind in ("hydraulic", "pneumatic"):
        _cylinder(s, d, v)
    elif kind == "fastener":
        engaged = v["length"]-d["grip_mm"] if "length" in v else None
        s.compare("engagement_min", engaged, ">=", d["engagement_min_mm"], "mm")
        s.compare("engagement_max", engaged, "<=", d["engagement_max_mm"], "mm")
        proof = v["area"]*v["proof"] if "area" in v and "proof" in v else None
        s.compare("proof", proof, ">=", d["tension_N"]*d["safety"], "N")
    elif kind in ("material", "process"):
        for dim in ("length", "width"):
            s.compare(dim, v.get(dim), ">=", d[dim+"_mm"], "mm")
        if kind == "material":
            s.compare("thickness", v.get("thickness"), "=", d["thickness_mm"], "mm")
            if "thickness_above" in v:
                s.compare("applicable_thickness", d["thickness_mm"] > v["thickness_above"], "=", True)
            if "thickness_through" in v:
                s.compare("thickness_max", d["thickness_mm"], "<=", v["thickness_through"], "mm")
            s.compare("yield_min", v.get("yield_min"), ">=", d["stress_MPa"]*d["safety"], "MPa")
        else:
            s.compare("depth", v.get("depth"), ">=", d["depth_mm"], "mm")
            s.compare("error_max", v.get("error_max"), "<=", d["tolerance_mm"], "mm")


def status(failed, pending):
    return "FAIL" if failed else "UNVERIFIED" if pending else "PASS"


def _result(s, failed=(), missing=(), assumptions=()):
    failed = sorted(set(failed).union(k for k, c in s.checks.items() if c["passed"] is False))
    missing = sorted(set(missing).union(s.pending))
    return dict(screening_status=status(failed, missing), checks=s.checks,
                failed=failed, missing=missing, assumptions=sorted(set(assumptions)))


def screen(line, duty, card, evidence):
    s = Screen()
    item = card["item"]
    for k in KINDS[line["kind"]][0].split():
        if k in line["interfaces"]:
            s.compare(k, item["interfaces"].get(k), "=", line["interfaces"][k])
    _local(s, line["kind"], duty, card["values"])
    missing = [k for k in ("maker", "model") if not item.get(k)]
    missing.extend("ratings."+name for name in card["missing"])
    pending, assumptions = [], []
    sources = [item.get("source")] + [row["source"] for row in card["facts"].values()]
    for key in dict.fromkeys(sources):
        gaps, assumed = evidence.cite(key, item.get("maker"))
        pending.extend(gaps)
        assumptions.extend(assumed)
    return _result(s, missing=missing + pending, assumptions=assumptions)


def combine(spec, ids, duty, cards, screens):
    s = Screen()
    selected = {k: cards[sku] for k, sku in ids.items()}

    def port(line, name):
        return selected[line]["item"]["interfaces"].get(name)

    for i, link in enumerate(spec["links"]):
        s.compare("link."+str(i), port(*link["left"]), "=", port(*link["right"]))
    for train in spec["trains"]:
        a, b = train["drive"], train["transmission"]
        d = duty[b]
        v, g = selected[a]["values"], selected[b]["values"]
        s.compare(a+".shaft", port(a, "shaft"), "=", port(b, "input"))
        n = d["speed_rpm"]*g["ratio"] if "ratio" in g else None
        torque = d["torque_Nm"]/g["ratio"]/g["efficiency"] if {"ratio", "efficiency"} <= g.keys() else None
        s.compare(a+".input_speed", v.get("speed"), ">=", n, "rpm")
        s.compare(a+".input_torque", _scaled(v, "torque", duty[a]["derate"]), ">=", torque, "N.m")
    failed, missing, assumptions = [], [], []
    for k, sku in ids.items():
        row = screens[k][sku]
        failed.extend(k+"/"+name for name in row["failed"])
        missing.extend(k+"/"+name for name in row["missing"])
        assumptions.extend(row["assumptions"])
    return _result(s, failed, missing, assumptions)

