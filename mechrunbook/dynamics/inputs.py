"""Validate the loading, contact and envelope assumptions separately from synthesis."""
from copy import deepcopy
import json
from math import hypot

from .. import artifacts
from ..agent.cli import _convert
from ..optimize.cli import _Integer, _Real
from ..verification.inputs import fields, label, model, number, rows


def _clean(spec):
    if type(spec) is dict and spec.get("mode") == "course":
        spec = {k:v for k,v in spec.items() if k != "prices"}
        if type(spec.get("synthesis")) is dict:
            spec["synthesis"] = {k:v for k,v in spec["synthesis"].items() if k != "prices"}
    return spec


def read(path):
    try:
        data = artifacts._read(path, 1048576)
        spec = json.loads(data.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs,
                          parse_constant=artifacts._float, parse_int=_Integer, parse_float=_Real)
        return _convert(_clean(spec))
    except RecursionError as error:
        raise ValueError("excessive input nesting") from error


def _vector(pair, key, low=-1e5, high=1e5):
    for v in rows(pair, key, 2, 2):
        number(v, key, low, high)


def validate(request):
    spec = _clean(request)
    fields(spec, "dynamics", "schema", "model", "mode", "basis", "source", "synthesis", "crank_kg",
           "rod_kg", "tip_kg", "rotor_kg_m2", "external_N", "impact", "clearance", "probe")
    model(spec, "fivebar")
    source = spec["source"]
    if (spec["basis"] not in ("assumed", "documented") or type(source) is not str
            or not source.strip() or len(source) > 1024 or not source.isprintable()):
        raise ValueError("give basis assumed or documented and a printable source")
    if type(spec["synthesis"]) is not dict or spec["mode"] != spec["synthesis"].get("mode"):
        raise ValueError("synthesis and dynamics modes must match")
    for key in ("crank_kg", "rod_kg", "tip_kg"):
        number(spec[key], key, 0, 1e4)
    _vector(spec["rotor_kg_m2"], "rotor_kg_m2", 0, 100)
    _vector(spec["external_N"], "external_N")
    p = spec["impact"]
    if p is not None:
        fields(p, "impact", "start_s", "duration_s", "mass_kg", "speed_m_s", "restitution", "direction")
        number(p["start_s"], "start_s", 0, 640000)
        number(p["duration_s"], "duration_s", 1e-6, 640000)
        number(p["mass_kg"], "mass_kg", 1e-6, 1e4)
        number(p["speed_m_s"], "speed_m_s", 1e-6, 1e3)
        number(p["restitution"], "restitution", 0, 1)
        _vector(p["direction"], "direction")
        if not hypot(*p["direction"]):
            raise ValueError("nonzero impact direction required")
    c = spec["clearance"]
    fields(c, "clearance", "crank_mm", "rod_mm", "tip_mm", "depth", "obstacles")
    for k in ("crank_mm", "rod_mm", "tip_mm"):
        number(c[k], k, 1e-6, 1e5)
    number(c["depth"], "depth", 0, 20, integer=True)
    seen = set()
    for obs in rows(c["obstacles"], "obstacles", 1, 16):
        fields(obs, "obstacle", "id", "center_mm", "radius_mm")
        key = label(obs["id"], "obstacle").casefold()
        if key in seen:
            raise ValueError("duplicate obstacle id")
        seen.add(key)
        _vector(obs["center_mm"], "center_mm")
        number(obs["radius_mm"], "radius_mm", 1e-6, 1e5)
    return deepcopy(spec)
