"""Typed, bounded engineering duties and attributed catalog values."""
from copy import deepcopy
from datetime import date
from fractions import Fraction
from math import prod
import re
from urllib.parse import urlsplit

from ..solid.spec import require
from ..verification.inputs import fields, number, rational, rows


# Each map converts the *identified* original quantity to a named working unit.
# Keep exact decimal values through the load and dimension checks.
UNITS = {
    "mm": {"mm":1, "m":1000, "in":"25.4"}, "mm2":{"mm2":1, "mm²":1},
    "N": {"N":1, "kN":1000, "lbf":"4.4482216152605", "kgf":"9.80665"},
    "N.m": {"N.m":1, "N·m":1, "kN.m":1000, "kN·m":1000, "mN.m":".001",
            "N.cm":".01", "N·cm":".01", "lb-in":"0.1129848290276167",
            "oz-in":Fraction("0.1129848290276167")/16},
    "W": {"W":1, "kW":1000}, "V":{"V":1}, "Hz":{"Hz":1},
    "rpm": {"rpm":1, "min-1":1, "r/min":1}, "1":{"1":1, "%":".01"},
    "km": {"km":1, "m":".001"}, "J":{"J":1, "mJ":".001"},
    "MPa":{"MPa":1, "bar":".1", "kPa":".001", "N/mm2":1, "N/mm²":1},
    "mm/s":{"mm/s":1, "m/s":1000},
}

# Interfaces, mandatory numeric fields and supported supplementary evidence.
SCHEMA = {
    "motor": (("phase",), dict(power="W", voltage="V", frequency="Hz"),
              dict(speed="rpm", torque="N.m", frame="mm")),
    "reducer": (("motor",), dict(ratio="1", output_speed="rpm", output_torque="N.m", output_diameter="mm"),
                dict(efficiency="1", radial="N", axial="N")),
    "bearing": (("protection", "clearance"),
                dict(bore="mm", outside="mm", width="mm", shaft_min="mm", shaft_max="mm",
                     housing_max="mm", fillet_max="mm", dynamic="N", static="N", speed="rpm"), {}),
    "guide": (("rail", "thread"), dict(rail_width="mm", height="mm", dynamic="N", static="N",
                                      life_base="km", roll="N.m", pitch="N.m", yaw="N.m"),
              dict(thread_depth="mm", block_length="mm", speed="mm/s", rail_length="mm", holes="1")),
    "cylinder": (("mount",), dict(bore="mm", rod="mm", stroke="mm", pressure_min="MPa",
                                  pressure_max="MPa", speed_min="mm/s", speed_max="mm/s", energy="J"),
                 dict(force_extend="N", force_retract="N", force_pressure="MPa", mount_pitch="mm")),
    "fastener": (("thread", "grade"), dict(diameter="mm", pitch="mm", length="mm", min_tensile="N"),
                 dict(yield_strength="MPa", stress_area="mm2", seating_torque="N.m", shank_shear="N")),
}
MANDATORY = {
    "drive": "phase voltage_V frequency_Hz output_diameter_mm roller_radius_mm speed_min_rpm speed_max_rpm "
             "tangential_N service_factor efficiency derate",
    "bearing": "bore_mm outside_mm width_mm shaft_mm housing_mm fillet_mm protection clearance radial_N "
               "static_factor life_h derate",
    "guide": "rail_width_mm height_mm rail_length_mm end_margin_mm radial_N roll_Nm pitch_Nm yaw_Nm "
             "load_factor static_factor cycles derate",
    "cylinder": "mount stroke_mm pressure_MPa speed_mm_s mass_kg extend_N retract_N derate",
    "fastener": "thread pitch_mm grade qty grip_mm engagement_min_mm engagement_max_mm "
                "preload_N tension_N shear_N friction safety derate",
}
EXTRA = {"drive":"radial_N axial_N", "guide":"block_length_max_mm",
         "cylinder":"mount_pitch_mm stroke_max_mm", "fastener":"grip_tolerance_mm length_tolerance_mm"}
ZERO_OK = {"fillet_mm", "roll_Nm", "pitch_Nm", "yaw_Nm", "tension_N", "shear_N",
           "grip_tolerance_mm", "length_tolerance_mm", "end_margin_mm", "extend_N", "retract_N"}


def text(value, key):
    require(type(value) is str and value.isprintable() and value.strip() and len(value) <= 2048,
            "invalid " + key)
    return value


def identifier(value):
    require(type(value) is str and re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,47}", value),
            "expected catalog ID")
    return value


def day(value):
    require(type(value) is str and date.fromisoformat(value).isoformat() == value, "expected YYYY-MM-DD")
    return value


def _keys(row, name, required, optional):
    required = set(required)
    require(type(row) is dict and required <= row.keys() <= required.union(optional),
            f"invalid {name} fields, required {sorted(required)}, optional {sorted(optional)}")


def _duty(raw):
    fields(raw, "duty", *MANDATORY)
    duty = deepcopy(raw)
    for kind, row in duty.items():
        _keys(row, kind, MANDATORY[kind].split(), EXTRA.get(kind, "").split())
        for key, val in row.items():
            path = kind + "." + key
            if key == "protection":
                rows(val, path, 1, 32)
                for item in val:
                    text(item, path)
                require(len(set(val)) == len(val), "duplicate bearing protection")
            elif key in ("phase", "clearance", "mount", "thread", "grade"):
                text(val, path)
            elif key in ("qty", "cycles"):
                number(val, key, 1, 10000 if key == "qty" else 10**12, integer=True)
            else:
                minimum = 0 if key in ZERO_OK or (kind == "drive" and key in ("radial_N", "axial_N")) else 1e-6
                if key in ("static_factor", "service_factor", "load_factor", "safety"):
                    minimum = 1
                maximum = 1 if key in ("efficiency", "derate") else 1e9
                row[key] = rational(number(val, path, minimum, maximum))
    require(duty["drive"]["speed_min_rpm"] <= duty["drive"]["speed_max_rpm"], "reversed speed window")
    b = duty["bearing"]
    require(b["bore_mm"] < b["shaft_mm"] < b["housing_mm"] < b["outside_mm"], "invalid bearing shoulders")
    f = duty["fastener"]
    require(f["engagement_min_mm"] <= f["engagement_max_mm"], "reversed engagement window")
    require(f["grip_mm"] > f.get("grip_tolerance_mm", 0), "nonpositive grip at lower limit")
    require(re.fullmatch(r"M[1-9][0-9]{0,2}(?:[.][0-9]{1,3})?", f["thread"]), "expected metric thread like M5")
    return duty


def _sources(sources, as_of):
    require(type(sources) is dict and len(sources) <= 512, "expected source map")
    keys = {"maker", "title", "url", "locator", "accessed", "sha256", "basis"}
    evidence = {}
    for key, src in sources.items():
        require(identifier(key).casefold() not in evidence, "duplicate source ID")
        _keys(src, "source", (), keys)
        missing = []
        for field in sorted(keys):
            value = src.get(field)
            if value is None or value == "":
                missing.append(field)
                continue
            text(value, field)
            if field == "accessed":
                require(day(value) <= as_of, "source accessed after as_of")
            elif field == "basis":
                require(value in ("assumed", "documented"), "invalid source basis")
            elif field == "sha256":
                require(re.fullmatch("[0-9a-f]{64}", value), "invalid source SHA-256")
            elif field == "url":
                url = urlsplit(value)
                require(url.scheme == "https" and url.hostname and url.username is None and
                        not any(c.isspace() or c == "\\" for c in value), "expected HTTPS source URL")
        evidence[key.casefold()] = missing
    return evidence


def _candidate(card, sources, gaps):
    _keys(card, "part", ("id", "kind", "maker", "model", "complexity", "interfaces", "ratings"),
          ("source", "references", "notes"))
    key = identifier(card["id"])
    kind = text(card["kind"], "kind")
    require(kind in SCHEMA, "invalid part kind")
    number(card["complexity"], "complexity", 1, 100, integer=True)
    if "notes" in card:
        text(card["notes"], "notes")
    missing, assumptions, facts, values = [], [], {}, {}
    for field in ("maker", "model"):
        if card[field] is None:
            missing.append(field)
        else:
            text(card[field], field)

    def cite(src, role):
        if src is None or identifier(src) not in sources:
            missing.append(role + ".source")
            return
        row = sources[src]
        missing.extend("sources."+src+"."+f for f in gaps[src.casefold()])
        if row.get("maker") and row["maker"] != card["maker"]:
            missing.append("sources."+src+".maker_mismatch")
        if row.get("basis") == "assumed":
            assumptions.append(src)

    main = card.get("source")
    cite(main, "identity")
    for other in rows(card.get("references", []), "references", 0, 32):
        cite(other, "references")
    interfaces, required, optional = SCHEMA[kind]
    names = set(interfaces)
    if kind == "reducer":
        names.add("speed_basis")
    _keys(card["interfaces"], "interfaces", (), names)
    for name in sorted(names):
        item = card["interfaces"].get(name)
        if item is not None:
            text(item, name)
            if name == "speed_basis":
                require(item in ("rated", "synchronous"), "invalid speed basis")
        elif name in interfaces:
            missing.append("interfaces."+name)
    ratings = card["ratings"]
    _keys(ratings, "ratings", (), {*required, *optional})
    for name, unit in {**required, **optional}.items():
        row = ratings.get(name)
        if row is None:
            if name in required:
                missing.append("ratings."+name)
            continue
        _keys(row, "rating", (), ("value", "unit", "source"))
        if row.get("value") is None or row.get("unit") is None:
            missing.append("ratings."+name)
            continue
        original = text(row["unit"], name+".unit")
        require(original in UNITS[unit], f"{key}.{name} incompatible unit {original}, expected {unit}")
        factor = Fraction(UNITS[unit][original])
        lower = 0 if name in ("radial", "axial", "fillet_max") else 1e-9
        value = rational(number(row["value"], name, lower, 1e12))*factor
        if name == "efficiency":
            require(value <= 1, "efficiency exceeds one")
        if name == "holes":
            require(value.denominator == 1, "hole count must be integral")
        src = row.get("source", main)
        cite(src, name)
        values[name] = value
        facts[name] = dict(original=row["value"], original_unit=original, factor=float(factor),
                           value=float(value), unit=unit, source=src)
    for group in (("force_extend", "force_retract", "force_pressure"), ("yield_strength", "stress_area")):
        if values.keys() & set(group):
            missing.extend("ratings."+k for k in group if k not in values)
    for low, high, equal in (("pressure_min","pressure_max",True), ("speed_min","speed_max",True),
                             ("rod","bore",False), ("shaft_min","shaft_max",True),
                             ("bore","outside",False), ("bore","shaft_min",False),
                             ("shaft_max","outside",False), ("housing_max","outside",False)):
        if low in values and high in values:
            require(values[low] < values[high] or (equal and values[low] == values[high]),
                    f"contradictory {key} ratings {low}/{high}")
    output = dict(deepcopy(card), converted=facts, missing=sorted(set(missing)), assumed_sources=sorted(set(assumptions)))
    return output, values


def parse(request):
    _keys(request, "catalog", ("schema", "mode", "as_of", "basis", "source", "duty", "gates", "sources", "parts"),
          ("prices",))
    require(type(request["schema"]) is int and request["schema"] == 1, "expected catalog schema 1")
    require(request["mode"] in ("engineering", "course"), "invalid mode")
    require(request["basis"] in ("documented", "assumed"), "invalid duty basis")
    text(request["source"], "duty source")
    fields(request["gates"], "gates", "safety", "manufacturing")
    for key, gate in request["gates"].items():
        if gate is not None:
            fields(gate, key, "status", "source")
            require(gate["status"] in ("PASS", "FAIL", "UNVERIFIED"), "invalid gate")
            text(gate["source"], key)
    gaps = _sources(request["sources"], day(request["as_of"]))
    duty = _duty(request["duty"])
    groups = {kind:[] for kind in SCHEMA}
    seen, models = set(), set()
    for card in rows(request["parts"], "parts", 1, 128):
        row, values = _candidate(card, request["sources"], gaps)
        key = row["id"].casefold()
        require(key not in seen, "duplicate part ID")
        seen.add(key)
        if row["maker"] and row["model"]:
            model = tuple(" ".join(row[k].casefold().split()) for k in ("maker", "model"))
            require(model not in models, "duplicate manufacturer and model")
            models.add(model)
        groups[row["kind"]].append((row, values))
    require(prod(map(len, groups.values())) <= 2048, "too many combinations")
    return duty, groups
