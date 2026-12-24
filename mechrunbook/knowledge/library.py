"""Local source cards, inspection boundaries and dimension-safe conversions."""
from datetime import date
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path, PureWindowsPath
import re

from .. import artifacts
from ..agent.cli import _convert, _regular
from ..machine.graph import digest
from ..optimize.cli import _Integer, _Real


KINDS = ("standard", "handbook", "catalog", "manufacturer", "material", "fatigue",
         "process", "tolerance", "offer", "experience")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
SHA = re.compile("[0-9a-f]{64}")
MONEY = re.compile("CNY|USD|EUR|GBP|JPY|HKD|CAD|AUD|SGD|CHF|KRW|INR|TWD")
NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
MAX_JSON = 8*1024*1024
SCALES = (
    {"1": 1, "%": ".01"}, {"mm": 1, "cm": 10, "m": 1000, "um": ".001", "in": "25.4"},
    {"mm2": 1, "cm2": 100, "m2": 1000000}, {"mm3": 1, "cm3": 1000, "m3": 1000000000},
    {"kg": 1, "g": ".001"}, {"N": 1, "kN": 1000}, {"N*m": 1, "N*mm": ".001"},
    {"Pa": 1, "kPa": 1000, "MPa": 1000000, "GPa": 1000000000, "N/mm2": 1000000},
    {"m/s": 1, "mm/s": ".001"}, {"m/s2": 1, "mm/s2": ".001"},
    {"Hz": 1, "rpm": "1/60"}, {"s": 1, "min": 60, "h": 3600, "ms": ".001"},
    {"rad": 1, "deg": str(math.pi/180)}, {"kg/m3": 1, "g/cm3": 1000, "kg/mm3": 1000000000},
    {"W": 1, "kW": 1000}, {"A": 1}, {"V": 1}, {"pcs": 1}, {"cycles": 1},
    {"N/mm": 1, "N/m": ".001"}, {"kg*m2": 1, "kg*mm2": ".000001"},
    {"degC": 1}, {"HRC": 1}, {"HB": 1}, {"mm/rev": 1}, {"1/K": 1},
)
UNITS = {u: (i, Fraction(s)) for i, group in enumerate(SCALES) for u, s in group.items()}


def fields(obj, required, optional=()):
    if type(obj) is not dict or not set(required) <= obj.keys() <= set(required) | set(optional):
        raise ValueError("expected fields "+", ".join(required)+" with optional "+", ".join(optional))


def label(value, key="label", pattern=None):
    if (type(value) is not str or not value.strip() or len(value) > 2048
            or (pattern and not pattern.fullmatch(value))):
        raise ValueError("invalid "+key)
    return value


def strings(value, key, pattern=None, minimum=1):
    if type(value) is not list or not minimum <= len(value) <= 256:
        raise ValueError("invalid "+key)
    unique = {label(i, key, pattern).casefold() for i in value}
    if len(unique) != len(value):
        raise ValueError("duplicate "+key)
    return value


def day(value):
    if date.fromisoformat(label(value, "date")).isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return value


def parse(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs, parse_int=_Integer,
                      parse_float=_Real, parse_constant=artifacts._float)


def read_local(root, filename, limit):
    label(filename, "local basename", re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}"))
    if filename.endswith(".") or PureWindowsPath(filename).is_reserved():
        raise ValueError("invalid local basename")
    path = root/filename
    if path.is_symlink() or path.is_junction():
        raise ValueError("linked file rejected")
    if not path.exists():
        raise FileNotFoundError(filename)
    _regular(path)
    return artifacts._read(path, limit)


def _card(c):
    basic = "id kind title source edition status valid_from valid_to scope file sha256 basis facts".split()
    extra = ("currency", "terms", "availability") if c.get("kind") == "offer" else ()
    fields(c, (*basic, *extra), ("original_file", "original_sha256"))
    label(c["id"], "card id", ID)
    if (c["kind"] not in KINDS or c["status"] not in ("active", "withdrawn", "draft")
            or c["basis"] not in ("original", "transcription")):
        raise ValueError("invalid kind, status or basis")
    for k in ("title", "source", "edition", *extra):
        label(c[k], k)
    strings(c["scope"], "scope")
    for k in ("valid_from", "valid_to"):
        if c[k] is not None or extra:
            day(c[k])
    if c["valid_from"] and c["valid_to"] and c["valid_from"] > c["valid_to"]:
        raise ValueError("reversed validity interval")
    if extra:
        label(c["currency"], "currency", MONEY)
    for k in ("sha256", "original_sha256"):
        if k in c:
            label(c[k], k, SHA)
    if "original_file" in c and "original_sha256" not in c:
        raise ValueError("missing original_sha256")
    if c["basis"] == "original" and ("original_sha256" in c or "original_file" in c):
        raise ValueError("separate original only applies to transcriptions")
    facts = c["facts"]
    if type(facts) is not dict or not 1 <= len(facts) <= 1024:
        raise ValueError("expected 1..1024 facts")
    for key, f in facts.items():
        label(key, "fact id", ID)
        fields(f, ("value", "unit", "locator", "evidence"))
        for k in ("locator", "evidence", "unit"):
            label(f[k], k)
        unit, value = f["unit"], f["value"]
        if unit == "text":
            label(value, "text value")
        elif (type(value) not in (int, float) or not math.isfinite(value)
              or (type(value) is int and abs(value) >= 2**53)):
            raise ValueError("expected finite value")
        elif unit not in UNITS and unit != c.get("currency"):
            raise ValueError("unsupported source unit")
        elif unit == c.get("currency") and value <= 0:
            raise ValueError("offer amount must be positive")


def convert(value, unit, target):
    if unit == target:
        return value
    if unit not in UNITS or target not in UNITS or UNITS[unit][0] != UNITS[target][0]:
        raise ValueError("incompatible units")
    exact = Fraction(str(value))*UNITS[unit][1]/UNITS[target][1]
    result = float(exact)
    if not math.isfinite(result) or (exact and not result):
        raise ValueError("conversion overflow or underflow")
    return int(exact) if exact.denominator == 1 and abs(exact) < 2**53 else result


def _supported(c, f):
    """Check an entire local line. A transcription is still a human assertion."""
    line = f["evidence"]
    if f["unit"] == "text":
        return line == f["value"] or line.partition("=")[2].strip() == f["value"]
    if f["unit"] == c.get("currency"):
        pattern = re.escape(c["id"])+r"[ \t]*=[ \t]*("+NUMBER+r")[ \t]+"+f["unit"]
        match = re.fullmatch(pattern, line)
        return bool(match and Decimal(match[1]) == Decimal(str(f["value"])))
    pattern = r"(?:[^=\r\n]+=[ \t]*)?("+NUMBER+r")[ \t]+"+re.escape(f["unit"])
    match = re.fullmatch(pattern, line)
    return bool(match and Decimal(match[1]) == Decimal(str(f["value"])))


class Library:
    """Read only explicitly named flat files. Never dereference source URLs."""

    def __init__(self, root, mode):
        self.root = Path(root)
        _regular(self.root, True)
        catalog = parse(read_local(self.root, "catalog.json", MAX_JSON))
        fields(catalog, ("schema", "cards"))
        if (type(catalog["schema"]) is not _Integer or catalog["schema"] != "1"
                or type(catalog["cards"]) is not list or len(catalog["cards"]) > 4096):
            raise ValueError("expected schema 1 with up to 4096 cards")
        self.cards = {}
        seen = set()
        for item in catalog["cards"]:
            if type(item) is not dict:
                raise ValueError("expected card object")
            if mode == "course" and item.get("kind") == "offer":
                continue
            card = _convert(item)
            _card(card)
            if card["id"].casefold() in seen:
                raise ValueError("duplicate card")
            seen.add(card["id"].casefold())
            self.cards[card["id"]] = card
        self.catalog_digest = digest(self.cards)
        self.checked = {}

    def inspect(self, card):
        name = card["id"]
        if name in self.checked:
            return self.checked[name]
        failures = []
        try:
            raw = read_local(self.root, card["file"], 16*1024*1024)
            if sha256(raw).hexdigest() != card["sha256"]:
                failures.append("SOURCE_CHANGED")
            else:
                evidence = set(raw.decode("utf-8-sig").splitlines())
                if any(f["evidence"] not in evidence for f in card["facts"].values()):
                    failures.append("EVIDENCE_MISSING")
                elif any(not _supported(card, f) for f in card["facts"].values()):
                    failures.append("EVIDENCE_MISMATCH")
            if "original_file" in card:
                original = read_local(self.root, card["original_file"], 128*1024*1024)
                if sha256(original).hexdigest() != card["original_sha256"]:
                    failures.append("ORIGINAL_CHANGED")
        except FileNotFoundError:
            failures.append("SOURCE_MISSING")
        self.checked[name] = failures
        return failures


def eligibility(card, as_of, scope, kind=None, edition=None):
    issues = []
    if card["status"] != "active":
        issues.append("INACTIVE")
    if card["valid_from"] and card["valid_from"] > as_of:
        issues.append("NOT_YET_VALID")
    if card["valid_to"] and card["valid_to"] < as_of:
        issues.append("EXPIRED")
    if not set(scope) <= set(card["scope"]):
        issues.append("SCOPE_MISMATCH")
    if kind and kind != card["kind"]:
        issues.append("KIND_MISMATCH")
    if edition and edition != card["edition"]:
        issues.append("EDITION_MISMATCH")
    return issues


def citation(card, fact):
    row = {k: v for k, v in card.items() if k != "facts"}
    item = card["facts"][fact]
    row.update(fact=fact, locator=item["locator"], value=item["value"], unit=item["unit"],
               evidence_sha256=sha256(item["evidence"].encode()).hexdigest(),
               original_checked=card["basis"] == "original" or "original_file" in card)
    return row
