"""Strict dimensional input. All rule and model values use millimetres and degrees."""

from math import degrees, isfinite


FACTORS = {
    "mm": {"um": 0.001, "mm": 1.0, "cm": 10.0, "m": 1000.0},
    "deg": {"deg": 1.0, "rad": degrees(1.0)},
}


def finite(value, field):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError(f"{field} must be a finite number")
    return value


def normalize(raw, spec):
    if not isinstance(raw, dict) or raw.keys() != spec.keys():
        raise ValueError(f"parameters must be exactly {', '.join(spec)}")
    result = {}
    for key, unit in spec.items():
        pair = raw[key]
        if type(pair) is not list or len(pair) != 2 or not isinstance(pair[1], str):
            raise ValueError(f"{key} requires [number, unit]")
        value, symbol = pair
        if symbol not in FACTORS[unit]:
            raise ValueError(f"{key} expects a unit compatible with {unit}")
        converted = finite(value, key) * FACTORS[unit][symbol]
        if value and not converted:
            raise ValueError(f"{key} unit conversion underflow")
        result[key] = finite(converted, key)
    return result
