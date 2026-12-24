"""Strict JSON-domain input checks shared by the verification operations."""
from fractions import Fraction
import re


def fields(row, name, *keys):
    if type(row) is not dict or row.keys() != set(keys):
        raise ValueError(f"{name} expects exactly {', '.join(keys)}")


def model(spec, expected):
    if type(spec["schema"]) is not int or spec["schema"] != 1 or spec["model"] != expected:
        raise ValueError(f"expected schema 1 and {expected}")


def number(x, name, lo, hi, *, integer=False):
    if (type(x) not in ((int,) if integer else (int, float)) or not lo <= x <= hi
            or 0 < abs(x) < 1e-9):
        raise ValueError(f"invalid {name}, range [{lo}, {hi}], nonzero magnitude at least 1e-9")
    return x


def rational(x):
    return Fraction(str(x))


def label(x, name):
    if type(x) is not str or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9._-]{0,63}", x):
        raise ValueError(f"invalid {name} identifier")
    return x


def rows(items, name, lo, hi):
    if type(items) is not list or not lo <= len(items) <= hi:
        raise ValueError(f"expected {lo} to {hi} entries for {name}")
    return items
