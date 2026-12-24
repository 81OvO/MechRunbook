"""Closed schema and auditable, unrounded hard constraints."""

import math
import re


# Numerical scope of this screening model, not manufacturer limits.
_DUTY = {
    "stroke_mm": (0.1, 4900), "mass_kg": (0.01, 10000),
    "speed_mm_s": (0.1, 10000), "accel_mm_s2": (0.1, 100000),
    "dwell_s": (0, 3600), "forward_n": (0, 1e6), "return_n": (0, 1e6),
    "radial_n": (0.01, 1e6), "span_mm": (100, 5000), "life_h": (1, 1e7),
}
_SIZE = (0.1, 250)
_INERTIA = (1e-9, 100)
_SPEED = (1, 100000)
_TORQUE = (1e-4, 1e5)
_EFF = (0.05, 1)
_LOAD = (1, 1e8)
_COEFFICIENT = (0.001, 20)
_CATALOGS = {
    "motors": {
        "shaft_mm": _SIZE, "rotor_kg_m2": _INERTIA, "max_rpm": _SPEED,
        "continuous_nm": _TORQUE, "peak_nm": _TORQUE, "max_inertia_ratio": (0.01, 1000),
    },
    "screws": {
        "diameter_mm": _SIZE, "root_mm": _SIZE, "lead_mm": _SIZE,
        "journal_mm": _SIZE, "drive_mm": _SIZE,
        "eta_drive": _EFF, "eta_back": _EFF, "max_rpm": _SPEED,
        "dn_mm_rpm": (1, 1e7), "dynamic_n": _LOAD, "static_n": _LOAD,
    },
    "bearings": {
        "bore_mm": _SIZE, "max_rpm": _SPEED, "dynamic_n": _LOAD, "static_n": _LOAD,
        "x": _COEFFICIENT, "y": _COEFFICIENT, "x0": _COEFFICIENT, "y0": _COEFFICIENT,
    },
    "reducers": {
        "ratio": (1, 1000), "input_mm": _SIZE, "output_mm": _SIZE,
        "eta_drive": _EFF, "eta_back": _EFF, "input_kg_m2": _INERTIA,
        "max_input_rpm": _SPEED, "continuous_nm": _TORQUE, "peak_nm": _TORQUE,
    },
}


def _fields(record, required, path):
    if type(record) is not dict or any(type(k) is not str for k in record):
        raise ValueError(f"{path} must be an object with string keys")
    missing = set(required) - record.keys()
    extra = record.keys() - set(required)
    if missing:
        raise ValueError(f"{path} missing {', '.join(sorted(missing))}")
    if extra:
        raise ValueError(f"{path} unknown field(s) {', '.join(sorted(extra))}")


def _numbers(record, ranges, path):
    for key, (lo, hi) in ranges.items():
        v = record[key]
        # Compare bounds before floating conversion, even for very large integers.
        if type(v) not in (int, float) or not lo <= v <= hi:
            raise ValueError(f"{path}.{key} must be a finite number in [{lo}, {hi}]")


def validate(request):
    _fields(request, {"schema", "source", "duty", *_CATALOGS}, "request")
    if type(request["schema"]) is not int or request["schema"] != 1:
        raise ValueError("schema must be integer 1")
    if type(request["source"]) is not str or request["source"] != "illustrative":
        raise ValueError("source must be 'illustrative'")
    duty = request["duty"]
    _fields(duty, _DUTY, "duty")
    _numbers(duty, _DUTY, "duty")
    if duty["span_mm"] < duty["stroke_mm"] + 100:
        raise ValueError("duty.span_mm must allow duty.stroke_mm plus 100 mm")
    count = 1
    for group, ranges in _CATALOGS.items():
        rows = request[group]
        if type(rows) is not list or not 1 <= len(rows) <= 100:
            raise ValueError(f"{group} must list 1 to 100 records")
        count *= len(rows)
        if count > 2000:
            raise ValueError("catalog product exceeds 2000 combinations")
        seen = set()
        for i, row in enumerate(rows):
            path = f"{group}[{i}]"
            _fields(row, {"id", "cost_points", *ranges}, path)
            ident = row["id"]
            if type(ident) is not str or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,31}", ident):
                raise ValueError(f"{path}.id must be a 1-32 character ASCII identifier")
            if ident.casefold() in seen:
                raise ValueError(f"{path}.id duplicates another identifier in {group}")
            seen.add(ident.casefold())
            if type(row["cost_points"]) is not int or not 1 <= row["cost_points"] <= 1000000:
                raise ValueError(f"{path}.cost_points must be an integer in [1, 1000000]")
            _numbers(row, ranges, path)
            if group in ("motors", "reducers") and row["continuous_nm"] > row["peak_nm"]:
                raise ValueError(f"{path}.peak_nm below continuous_nm")
            if group == "screws":
                if row["root_mm"] >= row["diameter_mm"]:
                    raise ValueError(f"{path}.root_mm must be below diameter_mm")
                if max(row["journal_mm"], row["drive_mm"]) > row["diameter_mm"]:
                    raise ValueError(f"{path} end diameters cannot exceed diameter_mm")


def check(key, actual, limit, unit, op="<="):
    """Capacity consumed. A perfect interface match has no scalar headroom."""
    if not all(math.isfinite(n) and n >= 0 for n in (actual, limit)) or limit == 0:
        raise ValueError(f"invalid constraint values for {key}")
    if op == "<=":
        passed, utilization = actual <= limit, actual / limit
    elif op == ">=" and actual > 0:
        passed, utilization = actual >= limit, limit / actual
    elif op == "=":
        passed, utilization = actual == limit, None
    else:
        raise ValueError(f"invalid comparison for {key}")
    return {"key": key, "actual": actual, "limit": limit, "unit": unit, "op": op,
            "pass": passed, "utilization": utilization,
            "margin_pct": None if utilization is None else 100 * (1 - utilization)}
