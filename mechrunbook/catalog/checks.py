"""Coupled steady-duty checks. Compute all independent failures even if evidence is missing."""
from fractions import Fraction
from math import pi

from .spec import SCHEMA


def _value(x):
    return float(x) if isinstance(x, Fraction) else x


class Screen:
    def __init__(self):
        self.checks = {}
        self.metrics = {}
        self.pending = []

    def compare(self, key, actual, op, limit, unit=""):
        margin = passed = None
        if actual is not None and limit is not None:
            if op == "=":
                passed = actual == limit
                if unit:
                    margin = -abs(actual-limit)
            elif op == "in":
                passed = actual in limit
            else:
                margin = limit-actual if op == "<=" else actual-limit
                passed = margin >= 0
        else:
            self.pending.append(key)
        self.checks[key] = dict(actual=_value(actual), op=op, limit=_value(limit), unit=unit,
                                margin=_value(margin), passed=passed)

    def metrics_for(self, key, **values):
        self.metrics[key] = {k:_value(v) for k, v in values.items()}


def _capacity(values, key, retained):
    return values[key]*retained if key in values else None


def _drive(s, duty, motor, reducer):
    m, mv = motor
    r, rv = reducer
    close = s.compare
    close("drive.maker", r["maker"], "=", m["maker"])
    close("drive.pair", r["interfaces"].get("motor"), "=", m["model"])
    close("drive.phase", m["interfaces"].get("phase"), "=", duty["phase"])
    close("drive.voltage", mv.get("voltage"), "=", duty["voltage_V"], "V")
    close("drive.frequency", mv.get("frequency"), "=", duty["frequency_Hz"], "Hz")
    close("drive.output_diameter", rv.get("output_diameter"), "=", duty["output_diameter_mm"], "mm")
    rpm = rv.get("output_speed")
    close("drive.speed_min", rpm, ">=", duty["speed_min_rpm"], "rpm")
    close("drive.speed_max", rpm, "<=", duty["speed_max_rpm"], "rpm")
    if r["interfaces"].get("speed_basis") == "synchronous":
        s.pending.append("drive.loaded_speed")
    torque = duty["tangential_N"] * duty["roller_radius_mm"] * duty["service_factor"] / 1000
    eta = min(duty["efficiency"], rv.get("efficiency", 1))
    derate = duty["derate"]
    power = float(torque/eta * rpm) * pi/30 if rpm else None
    close("drive.torque", torque, "<=", _capacity(rv, "output_torque", derate), "N.m")
    close("drive.power", power, "<=", _capacity(mv, "power", derate), "W")
    ratio = rv.get("ratio")
    input_torque = torque/ratio/eta if ratio else None
    input_speed = rpm*ratio if rpm and ratio else None
    if "torque" in mv:
        close("drive.input_torque", input_torque, "<=", mv["torque"]*derate, "N.m")
    if "speed" in mv:
        close("drive.input_speed", input_speed, "<=", mv["speed"], "rpm")
    for name in ("radial", "axial"):
        if name+"_N" in duty:
            close("drive."+name, duty[name+"_N"], "<=", _capacity(rv, name, derate), "N")
    s.metrics_for("drive", rpm=rpm, input_rpm=input_speed, torque_Nm=torque, motor_torque_Nm=input_torque,
                  motor_power_W=power, efficiency=eta, belt_mm_s=pi*float(duty["roller_radius_mm"]*rpm)/30 if rpm else None)
    return rpm


def _bearing(s, d, bearing, rpm):
    b, v = bearing
    for key in ("bore", "outside", "width"):
        s.compare("bearing."+key, v.get(key), "=", d[key+"_mm"], "mm")
    for key, role, op in (("shaft_min", "shaft", ">="), ("shaft_max", "shaft", "<="),
                          ("housing_max", "housing", "<="), ("fillet_max", "fillet", "<=")):
        s.compare("bearing."+key, d[role+"_mm"], op, v.get(key), "mm")
    s.compare("bearing.protection", b["interfaces"].get("protection"), "in", d["protection"])
    s.compare("bearing.clearance", b["interfaces"].get("clearance"), "=", d["clearance"])
    s.compare("bearing.speed", rpm, "<=", v.get("speed"), "rpm")
    load = d["radial_N"]
    c, c0 = (_capacity(v, key, d["derate"]) for key in ("dynamic", "static"))
    s.compare("bearing.static", load*d["static_factor"], "<=", c0, "N")
    cycles = None
    if c and c0:
        if 2*load > c or load > c0:
            s.pending.append("bearing.outside_basic_life_domain")
        else:
            cycles = 10**6 * (c/load)**3
    hours = cycles / (60*rpm) if cycles and rpm else None
    s.compare("bearing.life", hours, ">=", d["life_h"], "h")
    s.metrics_for("bearing", L10_rev=cycles, L10_h=hours, radial_N=load,
                  static_factor=c0/load if c0 else None)


def _guide(s, d, cylinder, guide, stroke):
    _, v = guide
    for key in ("rail_width", "height"):
        s.compare("guide."+key, v.get(key), "=", d[key+"_mm"], "mm")
    block = v.get("block_length")
    if "block_length_max_mm" in d:
        s.compare("guide.block_envelope", block, "<=", d["block_length_max_mm"], "mm")
        if block:
            block = max(block, d["block_length_max_mm"])
    if "rail_length" in v:
        s.compare("guide.rail_length", v["rail_length"], "=", d["rail_length_mm"], "mm")
    if "speed" in v:
        s.compare("guide.speed", cylinder["speed_mm_s"], "<=", v["speed"], "mm/s")
    required = stroke + block + 2*d["end_margin_mm"] if block else None
    s.compare("guide.travel", required, "<=", d["rail_length_mm"], "mm")
    static = d["static_factor"]
    s.compare("guide.static", d["radial_N"]*static, "<=", _capacity(v, "static", d["derate"]), "N")
    for key in ("roll", "pitch", "yaw"):
        s.compare("guide."+key, d[key+"_Nm"]*static, "<=", _capacity(v, key, d["derate"]), "N.m")
    target = 2*stroke*d["cycles"]/10**6
    load = d["radial_N"] * d["load_factor"]
    life = v["life_base"]*(v["dynamic"]*d["derate"]/load)**3 if "life_base" in v and "dynamic" in v else None
    s.compare("guide.life", life, ">=", target, "km")
    s.metrics_for("guide", L10_km=life, required_km=target, equivalent_N=load, rail_required_mm=required,
                  stroke_envelope_mm=stroke, block_envelope_mm=block)


def _cylinder(s, d, cylinder):
    row, v = cylinder
    s.compare("cylinder.mount", row["interfaces"].get("mount"), "=", d["mount"])
    if "mount_pitch_mm" in d:
        s.compare("cylinder.mount_pitch", v.get("mount_pitch"), "=", d["mount_pitch_mm"], "mm")
    s.compare("cylinder.stroke", v.get("stroke"), "=", d["stroke_mm"], "mm")
    stroke = d.get("stroke_max_mm", d["stroke_mm"])
    if "stroke_max_mm" in d:
        s.compare("cylinder.stroke_envelope", v.get("stroke"), "<=", stroke, "mm")
    pressure = d["pressure_MPa"]
    for suffix, op in (("_min", ">="), ("_max", "<=")):
        s.compare("cylinder.pressure"+suffix, pressure, op, v.get("pressure"+suffix), "MPa")
        s.compare("cylinder.speed"+suffix, d["speed_mm_s"], op, v.get("speed"+suffix), "mm/s")
    forces = {}
    for action in ("extend", "retract"):
        area = None
        if "bore" in v and (action == "extend" or "rod" in v):
            area = v["bore"]**2 - (v["rod"]**2 if action == "retract" else 0)
        geometric = pi * float(area*pressure/4) if area else None
        published = (pressure*v["force_"+action]/v["force_pressure"]
                     if "force_"+action in v and "force_pressure" in v else None)
        bounds = [x for x in (geometric, published) if x is not None]
        limit = min(bounds) * d["derate"] if bounds else None
        forces[action+"_pA_N"] = geometric
        forces[action+"_table_N"] = published
        forces[action+"_available_N"] = limit
        s.compare("cylinder."+action, d[action+"_N"], "<=", limit, "N")
    energy = d["mass_kg"]*(d["speed_mm_s"]/1000)**2/2
    s.compare("cylinder.energy", energy, "<=", _capacity(v, "energy", d["derate"]), "J")
    s.metrics_for("cylinder", kinetic_J=energy, **forces)
    return max(stroke, d["stroke_mm"], v.get("stroke", 0))


def _fastener(s, d, guide, fastener):
    g, gv = guide
    f, v = fastener
    qty = d["qty"]
    if "holes" in gv:
        s.compare("fastener.holes", qty, "=", gv["holes"], "holes")
    s.compare("fastener.thread", f["interfaces"].get("thread"), "=", d["thread"])
    s.compare("fastener.guide", g["interfaces"].get("thread"), "=", f["interfaces"].get("thread"))
    s.compare("fastener.grade", f["interfaces"].get("grade"), "=", d["grade"])
    s.compare("fastener.pitch", v.get("pitch"), "=", d["pitch_mm"], "mm")
    s.compare("fastener.diameter", v.get("diameter"), "=", Fraction(d["thread"][1:]), "mm")
    lo = hi = nominal = None
    if "length" in v:
        nominal = v["length"] - d["grip_mm"]
        tol = d.get("grip_tolerance_mm", 0) + d.get("length_tolerance_mm", 0)
        lo, hi = nominal-tol, nominal+tol
    s.compare("fastener.engagement_min", lo, ">=", d["engagement_min_mm"], "mm")
    s.compare("fastener.engagement_max", hi, "<=", d["engagement_max_mm"], "mm")
    s.compare("fastener.thread_depth", hi, "<=", gv.get("thread_depth"), "mm")
    bolt = d["preload_N"] + d["tension_N"]/qty
    reduction = d["derate"]/d["safety"]
    s.compare("fastener.tensile", bolt, "<=", _capacity(v, "min_tensile", reduction), "N")
    if "stress_area" in v and "yield_strength" in v:
        s.compare("fastener.yield", bolt/v["stress_area"], "<=", v["yield_strength"]*reduction, "MPa")
    clamp = qty*d["preload_N"] - d["tension_N"]
    s.compare("fastener.clamp", clamp, ">=", 0, "N")
    s.compare("fastener.slip", d["shear_N"], "<=", d["friction"]*max(0, clamp)*d["derate"], "N")
    s.metrics_for("fastener", engagement_mm=nominal, engagement_min_mm=lo, engagement_max_mm=hi,
                  per_bolt_N=bolt, residual_clamp_N=clamp)


def evaluate(duty, combo):
    s = Screen()
    slots = dict(zip(SCHEMA, combo, strict=True))
    ids = {kind:card["id"] for kind, (card, _) in slots.items()}
    for card, _ in combo:
        s.pending.extend(card["id"]+"."+name for name in card["missing"])
    rpm = _drive(s, duty["drive"], slots["motor"], slots["reducer"])
    _bearing(s, duty["bearing"], slots["bearing"], rpm)
    stroke = _cylinder(s, duty["cylinder"], slots["cylinder"])
    _guide(s, duty["guide"], duty["cylinder"], slots["guide"], stroke)
    _fastener(s, duty["fastener"], slots["guide"], slots["fastener"])
    failed = [k for k, v in s.checks.items() if v["passed"] is False]
    verdict = "FAIL" if failed else "UNVERIFIED" if s.pending else "PASS"
    return dict(id="+".join(ids.values()), ids=ids, checks=s.checks, metrics=s.metrics,
                complexity=sum(p["complexity"] for p, _ in combo), failed=failed, pending=s.pending,
                assumptions=sorted({src for p, _ in combo for src in p["assumed_sources"]}),
                screening_status=verdict)
