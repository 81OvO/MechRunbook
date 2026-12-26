"""Typed duty, inventory identity and units for independent or linked BOM rows."""
from fractions import Fraction
import json
from math import prod

from ..api import digest
from ..catalog.spec import UNITS, day, identifier, text
from ..solid.spec import require
from ..verification.inputs import fields, number, rational, rows


# Capacity units, duty keys and comparable interface tokens. A token can be
# fixed by the duty, or constrained through another selected component.
CYLINDER = (
    "mount port",
    "pressure_MPa stroke_mm extend_N retract_N speed_mm_s efficiency",
    dict(bore="mm", rod="mm", stroke="mm", pressure_min="MPa", pressure_max="MPa",
         speed_min="mm/s", speed_max="mm/s", force_max="N"),
)
KINDS = {
    "drive": ("mount shaft", "torque_Nm speed_rpm voltage_V derate",
              dict(torque="N.m", speed="rpm", voltage="V")),
    "transmission": ("input output mount", "torque_Nm speed_rpm ratio derate",
                     dict(torque="N.m", speed="rpm", ratio="1", efficiency="1")),
    "support": ("mount shaft", "radial_N speed_rpm life_h static_factor derate",
                dict(dynamic="N", static="N", speed="rpm")),
    "pneumatic": CYLINDER,
    "hydraulic": CYLINDER,
    "fastener": ("thread grade", "grip_mm engagement_min_mm engagement_max_mm tension_N safety",
                 dict(length="mm", area="mm2", proof="MPa")),
    "material": ("grade form", "thickness_mm length_mm width_mm stress_MPa safety",
                 dict(thickness="mm", length="mm", width="mm", yield_min="MPa")),
    "process": ("material operation", "length_mm width_mm depth_mm tolerance_mm",
                dict(length="mm", width="mm", depth="mm", error_max="mm")),
}
FORCE_POINT = dict(force_pressure="MPa", force_extend="N", force_retract="N")
EXTRA = {
    "pneumatic": FORCE_POINT, "hydraulic": FORCE_POINT,
    "drive": dict(peak_torque="N.m", brake_holding="N.m", power="W"),
    "transmission": dict(peak_torque="N.m", efficiency_max="1", input_speed_max="rpm"),
    "material": dict(thickness_above="mm", thickness_through="mm"),
}
MAX_SETS = 2048


def decode(raw, raw_digest):
    # Follow optimize's deferred numeric conversion. Price literals are outside
    # the course domain, even when too large to convert to an int or float.
    from ..artifacts import _float, _pairs
    from ..optimize.cli import _Integer, _Real, _convert

    request = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
                         parse_constant=_float, parse_float=_Real, parse_int=_Integer)
    course = type(request) is dict and request.get("mode") == "course"
    if course:
        request.pop("prices", None)
    request = _convert(request)
    return request, digest(request) if course else raw_digest


def keys(obj, title, required, optional=()):
    required = set(required)
    require(type(obj) is dict and required <= obj.keys() <= required.union(optional),
            f"invalid {title}, required {sorted(required)}, optional {sorted(optional)}")


def count(n, title, lo=0, hi=10**9):
    return number(n, title, lo, hi, integer=True)


def specification_sha256(card):
    """A quote is for a particular model, interface set and set of ratings."""
    return digest({k: card.get(k) for k in ("kind", "maker", "model", "interfaces", "ratings")})


def _kind(item):
    kind = item["kind"]
    require(type(kind) is str and kind in KINDS, "unsupported supply family")
    return kind


def _tokens(record, allowed):
    keys(record, "interfaces", (), allowed.split())
    for name, value in record.items():
        if value is not None:
            text(value, name)


def _card(item):
    keys(item, "candidate", ("id", "kind", "complexity", "interfaces", "ratings"),
         ("maker", "model", "source"))
    kind = _kind(item)
    count(item["complexity"], "complexity", 1, 100)
    for k in ("maker", "model"):
        if item.get(k) is not None:
            text(item[k], k)
    if item.get("source") is not None:
        identifier(item["source"])
    ports, _, required = KINDS[kind]
    units = {**required, **EXTRA.get(kind, {})}
    _tokens(item["interfaces"], ports)
    keys(item["ratings"], "ratings", (), units)
    values, facts, missing = {}, {}, []
    for k, unit in units.items():
        raw = item["ratings"].get(k)
        if raw is None:
            if k in required:
                missing.append(k)
            continue
        keys(raw, "rating", (), ("value", "unit", "source"))
        if raw.get("source") is not None:
            identifier(raw["source"])
        if raw.get("value") is None or raw.get("unit") is None:
            missing.append(k)
            continue
        original = text(raw["unit"], "unit")
        require(original in UNITS[unit], f"{k} requires units compatible with {unit}")
        factor = Fraction(UNITS[unit][original])
        lower = 0 if k in ("speed_min", "pressure_min") else 1e-9
        x = rational(number(raw["value"], k, lower, 1e12))*factor
        if k in ("efficiency", "efficiency_max"):
            require(x <= 1, "efficiency must be at most one")
        values[k] = x
        facts[k] = dict(original=raw["value"], original_unit=original, unit=unit,
                        factor=float(factor), value=float(x), source=raw.get("source", item.get("source")))
    if kind in ("pneumatic", "hydraulic") and values.keys() & FORCE_POINT.keys():
        missing = [k for k in missing if k not in ("rod", "bore")]
        missing.extend(k for k in FORCE_POINT if k not in values)
    for a, b in (("pressure_min", "pressure_max"), ("speed_min", "speed_max"), ("rod", "bore"),
                 ("torque", "peak_torque"), ("efficiency", "efficiency_max"),
                 ("thickness_above", "thickness_through")):
        if a in values and b in values:
            require(values[a] < values[b] or (a not in ("rod", "thickness_above") and values[a] == values[b]),
                    f"contradictory ratings {a}/{b}")
    return dict(item=item, values=values, facts=facts, missing=missing,
                specification_sha256=specification_sha256(item))


def _duty(line):
    ports, duty, _ = KINDS[_kind(line)]
    _tokens(line["interfaces"], ports)
    for k, v in line["interfaces"].items():
        text(v, k)
    fields(line["duty"], "duty", *duty.split())
    values = {}
    for k, x in line["duty"].items():
        lo = 0 if k in ("retract_N", "extend_N") else 1e-9
        if k in ("safety", "static_factor"):
            lo = 1
        hi = 1 if k in ("derate", "efficiency") else 1e12
        values[k] = rational(number(x, k, lo, hi))
    require(values.get("engagement_min_mm", 0) <= values.get("engagement_max_mm", 0),
            "reversed engagement range")
    require(values.get("retract_N", 1) or values.get("extend_N", 1), "zero cylinder load")
    return values


def _unique(items, name):
    lookup = {}
    for item in items:
        require(type(item) is dict and "id" in item, f"{name} must have an id")
        key = identifier(item["id"])
        require(key.casefold() not in lookup, f"duplicate {name} ID")
        lookup[key.casefold()] = item
    return {item["id"]: item for item in lookup.values()}


def parse(request):
    keys(request, "supply request", ("schema", "mode", "as_of", "scope", "builds", "gates",
         "lines", "links", "trains", "candidates"), ("sources", "source", "prices"))
    count(request["schema"], "schema", 1, 1)
    day(request["as_of"])
    text(request["scope"], "scope")
    count(request["builds"], "builds", 1, 10**6)
    if request.get("source") is not None:
        identifier(request["source"])
    keys(request["gates"], "gates", (), ("safety", "manufacturing"))
    for gate in request["gates"].values():
        if gate is not None:
            keys(gate, "gate", ("status",), ("source",))
            require(gate["status"] in ("PASS", "FAIL", "UNVERIFIED"), "invalid gate status")
            if gate.get("source") is not None:
                identifier(gate["source"])
    raw = _unique(rows(request["candidates"], "candidates", 0, 256), "candidate")
    cards = {k: _card(item) for k, item in raw.items()}
    identities = [(v["maker"].casefold(), v["model"].casefold()) for v in raw.values()
                  if v.get("maker") and v.get("model")]
    require(len(set(identities)) == len(identities), "use one SKU for repeated maker/model")
    lines = _unique(rows(request["lines"], "BOM lines", 1, 64), "line")
    duty, open_ports = {}, set()
    for key, item in lines.items():
        fields(item, "line", "id", "kind", "qty", "spares", "loss_bps", "interfaces", "duty", "choices")
        count(item["qty"], "qty", 1, 10**6)
        count(item["spares"], "spares")
        count(item["loss_bps"], "loss_bps", 0, 9999)
        duty[key] = _duty(item)
        choices = rows(item["choices"], "choices", 0, 32)
        for sku in choices:
            require(identifier(sku) in raw and raw[sku]["kind"] == item["kind"],
                    "unknown or wrong-family choice")
        require(len(set(choices)) == len(choices), "duplicate line choice")
        open_ports.update((key, p) for p in KINDS[item["kind"]][0].split() if p not in item["interfaces"])
    require(prod(max(1, len(line["choices"])) for line in lines.values()) <= MAX_SETS,
            "limit of 2048 combinations")
    for link in rows(request["links"], "links", 0, 128):
        fields(link, "link", "left", "right")
        for endpoint in link.values():
            line, port = rows(endpoint, "endpoint", 2, 2)
            require(identifier(line) in lines and identifier(port) in KINDS[lines[line]["kind"]][0].split(),
                    "unknown interface endpoint")
            open_ports.discard((line, port))
        require(link["left"][0] != link["right"][0], "self-linked line")
    seen = set()
    for train in rows(request["trains"], "trains", 0, 32):
        fields(train, "train", "drive", "transmission")
        for kind, key in train.items():
            require(identifier(key) in lines and lines[key]["kind"] == kind and key not in seen,
                    "trains must join distinct drives and transmissions")
            seen.add(key)
        a, b = train["drive"], train["transmission"]
        require(lines[a]["qty"] == lines[b]["qty"], "one drive per transmission")
        open_ports.discard((a, "shaft"))
        open_ports.discard((b, "input"))
    require(not open_ports, "unconstrained mandatory interface")
    return cards, lines, duty

