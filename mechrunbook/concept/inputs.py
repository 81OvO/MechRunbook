"""Shared performance contract, finite design domains and dependency checks."""
import math
import re
import unicodedata

from ..verification.inputs import fields, rows
from .formula import identifier, parse, scalar

_COMMERCIAL = re.compile(
    r"pric[ei]|cost|quot(?:e|ation)|budget|commercial|currency|monetary|supplier|tariff|"
    r"invoice|market|expense|payment|dollar|total_?minor|unit_?rate|"
    r"(?<![a-z])(?:usd|cny|rmb|eur|gbp|jpy|yuan|offer|fee)(?![a-z])|"
    r"[$¥€£]|(?<![评等])价|金额|成本|费用|预算|币|采购|单款|(?<![限单])元(?:整|钱|每|/)|\d\s*元|^元$"
)


def _check_technical_text(value):
    # Keep economic inputs outside the equation graph in both modes.
    if type(value) is str:
        folded = unicodedata.normalize("NFKC", value).casefold()
        # Keep operators, parentheses and word boundaries intact. Joining
        # unrelated tokens could turn a cosine or a unit name into a hit.
        if _COMMERCIAL.search(folded):
            raise ValueError("commercial data in technical input")
    elif type(value) is dict:
        for key, child in value.items():
            _check_technical_text(key)
            _check_technical_text(child)
    elif type(value) is list:
        for child in value:
            _check_technical_text(child)


def text(value, limit=1024):
    if type(value) is not str or not value.strip() or not value.isprintable() or len(value) > limit:
        raise ValueError("expected nonblank printable text")
    return value


def _symbols(data, varying=False):
    if type(data) is not dict or len(data) > 64:
        raise ValueError("expected an object with up to 64 symbols")
    units = {}
    for key, item in data.items():
        fields(item, "symbol", "unit", "source", "values" if varying else "value")
        units[identifier(key)] = text(item["unit"], 48)
        text(item["source"])
        if varying:
            values = rows(item["values"], "axis", 1, 256)
            if len({scalar(x) for x in values}) != len(values):
                raise ValueError("duplicate parameter value")
        else:
            scalar(item["value"])
    return units


def _contract(spec):
    kinds, constraints, units = set(), set(), {"complexity": "1"}
    for requirement in rows(spec["requirements"], "requirements", 3, 48):
        fields(requirement, "requirement", "id", "kind", "unit", "op", "limit", "source")
        key = identifier(requirement["id"])
        kind, op = requirement["kind"], requirement["op"]
        if kind not in ("function", "safety", "manufacture") or op not in ("<=", ">="):
            raise ValueError("invalid requirement kind or comparison")
        if (key, kind, op) in constraints:
            raise ValueError("duplicate requirement")
        kinds.add(kind)
        constraints.add((key, kind, op))
        text(requirement["source"])
        scalar(requirement["limit"])
        if units.setdefault(key, text(requirement["unit"], 48)) != requirement["unit"]:
            raise ValueError("inconsistent requirement units")
    if len(kinds) != 3:
        raise ValueError("function, safety and manufacture checks are required")
    goals = set()
    for objective in rows(spec["objectives"], "objectives", 1, 12):
        fields(objective, "objective", "id", "unit", "goal")
        key = identifier(objective["id"])
        if key in goals or key == "complexity" or objective["goal"] not in ("min", "max"):
            raise ValueError("invalid or repeated objective")
        goals.add(key)
        if units.setdefault(key, text(objective["unit"], 48)) != objective["unit"]:
            raise ValueError("inconsistent objective units")
    return units


def _compile(family, symbols, contract):
    axes = _symbols(family["parameters"], True)
    if symbols.keys() & axes.keys():
        raise ValueError("parameter shadows a shared input")
    available = set(symbols) | set(axes)
    plan, units, dependencies = {}, {}, {}
    for rule in rows(family["equations"], "equations", 1, 96):
        fields(rule, "equation", "id", "expr", "unit")
        key = identifier(rule["id"])
        if key in available:
            raise ValueError("duplicate symbol")
        units[key] = text(rule["unit"], 48)
        program, used = parse(rule["expr"], available)
        plan[key] = program
        dependencies[key] = set().union(*(dependencies.get(k, {k}) for k in used))
        available.add(key)
    if not contract.items() <= units.items():
        raise ValueError("missing output equation or mismatched unit")
    physical = set().union(*(dependencies[k] for k in contract if k != "complexity"))
    if not axes.keys() <= physical | dependencies["complexity"]:
        raise ValueError("unused parameter in design grid")
    if not any(k in physical and len(item["values"]) > 1 for k, item in family["parameters"].items()):
        raise ValueError("vary a parameter used by a physical requirement or objective")
    count = math.prod(len(record["values"]) for record in family["parameters"].values())
    return count, plan


def prepare(spec):
    if type(spec) is not dict or spec.get("mode") not in ("engineering", "course"):
        raise ValueError("choose course or engineering mode")
    if spec["mode"] == "course":
        # Legacy price blocks are discarded before validation and hashing.
        spec = {k: v for k, v in spec.items() if k != "prices"}
    technical = {k: v for k, v in spec.items() if k != "market"}
    if spec["mode"] == "course" and "market" in spec:
        raise ValueError("unexpected course field")
    if spec["mode"] == "engineering" and "market" not in spec:
        raise ValueError("engineering requires a market basis")
    _check_technical_text(technical)
    fields(technical, "study", "schema", "mode", "function", "basis", "constants", "cases",
           "requirements", "objectives", "families")
    if type(spec["schema"]) is not int or spec["schema"] != 1:
        raise ValueError("schema must be integer 1")
    text(spec["function"])
    text(spec["basis"])
    symbols, case_units, cases = _symbols(spec["constants"]), None, set()
    for case in rows(spec["cases"], "cases", 1, 64):
        fields(case, "case", "id", "values")
        key = identifier(case["id"]).casefold()
        units = _symbols(case["values"])
        if key in cases or symbols.keys() & units.keys() or case_units not in (None, units):
            raise ValueError("repeated case or incompatible case symbols")
        case_units = units
        cases.add(key)
    contract = _contract(spec)
    plans, principles, total, work = {}, set(), 0, 0
    for family in rows(spec["families"], "families", 2, 64):
        fields(family, "family", "id", "principle", "structure", "source", "parameters", "equations")
        key = identifier(family["id"]).casefold()
        principle = text(family["principle"]).strip().casefold()
        text(family["structure"])
        text(family["source"])
        if key in plans:
            raise ValueError("duplicate family id")
        principles.add(principle)
        count, plan = _compile(family, symbols | case_units, contract)
        total += count
        work += count * len(cases) * sum(map(len, plan.values()))
        plans[key] = plan
    if len(principles) < 2:
        raise ValueError("supply at least two principles")
    # A renamed copy of a single model is insufficient even when the labels
    # differ. Real physical independence still needs external review.
    signatures = {tuple((name, tuple(code)) for name, code in plan.items() if name != "complexity")
                  for plan in plans.values()}
    if len(signatures) < 2:
        raise ValueError("supply at least two distinct physical models")
    if total > 4096 or total * len(cases) > 16384 or work > 8_000_000:
        raise ValueError("design, case or expression budget exceeded")
    return technical, plans
