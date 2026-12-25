"""Selection of two identical single-row deep groove ball bearings, pure radial duty."""
from copy import deepcopy
from datetime import date
import re
from urllib.parse import urlsplit

from .inputs import fields, label, model, number, rational, rows
from .span import span


_PROPERTIES = ("d_mm", "D_mm", "B_mm", "da_min_mm", "da_max_mm", "Da_max_mm",
               "ra_max_mm", "C_N", "C0_N", "grease_rpm", "protection", "clearance")
_SOURCE = ("basis", "url", "accessed", "locator", "summary", "units")


def _text(value, field):
    if (type(value) is not str or not value.strip() or len(value) > 1024
            or not value.isprintable()):
        raise ValueError(f"invalid {field}")
    return value


def _date(value):
    if type(value) is not str or date.fromisoformat(value).isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return value


def _currency(value):
    if not re.fullmatch("[A-Z]{3}", _text(value, "currency")):
        raise ValueError("expected three uppercase letters for currency")
    return value


def _basis(value):
    if value not in ("assumed", "documented"):
        raise ValueError("expected assumed or documented basis")


def _requirements(req, bore):
    fields(req, "requirements", "source", "basis", "rpm", "static_factor", "D_mm", "B_mm",
           "da_mm", "Da_mm", "ra_mm", "protection")
    _basis(req["basis"])
    _text(req["source"], "requirements.source")
    number(req["rpm"], "rpm", .001, 1e7)
    number(req["static_factor"], "static_factor", 1, 100)
    for k in ("D_mm", "B_mm", "da_mm", "Da_mm", "ra_mm"):
        number(req[k], k, 0 if k == "ra_mm" else .001, 1e5)
    if not bore < req["da_mm"] < req["Da_mm"] < req["D_mm"]:
        raise ValueError("expected d < da < Da < D")
    for item in rows(req["protection"], "protection", 1, 32):
        label(item, "protection")
    if len(set(req["protection"])) != len(req["protection"]):
        raise ValueError("duplicate protection")


def _source(record, as_of):
    if type(record) is not dict or record.keys() - set(_PROPERTIES + _SOURCE):
        raise ValueError("unexpected bearing record or property")
    missing = [k for k in _SOURCE if record.get(k) is None]
    for k in _SOURCE:
        if k in missing:
            continue
        value = _text(record[k], k)
        if k == "basis":
            _basis(value)
        if k == "units" and value != "mm,N,rpm":
            raise ValueError("convert catalog to mm,N,rpm")
        if k == "accessed" and _date(value) > as_of:
            raise ValueError("catalog accessed after as_of")
        if k == "url":
            url = urlsplit(value)
            if (url.scheme != "https" or not url.hostname or url.username is not None
                    or "\\" in value or any(c.isspace() for c in value)):
                raise ValueError("expected HTTPS catalog URL without credentials")
    return missing


def _catalog(candidate, as_of):
    """Retain provenance for every parameter. No averaging or last-write-wins."""
    values, sources, missing, conflicts, assumptions = {}, {}, [], [], []
    for i, record in enumerate(rows(candidate["records"], "records", 0, 32)):
        incomplete = _source(record, as_of)
        missing.extend(f"records[{i}].{k}" for k in incomplete)
        if record.get("basis") == "assumed":
            assumptions.append(i)
        for k in _PROPERTIES:
            v = record.get(k)
            if v is None:
                continue
            if k in ("protection", "clearance"):
                label(v, k)
            else:
                number(v, k, 0 if k == "ra_max_mm" else .000001, 1e12)
            if incomplete:
                continue
            sources.setdefault(k, []).append(i)
            if k in values and values[k] != v and k not in conflicts:
                conflicts.append(k)
            values[k] = v
    missing.extend(k for k in _PROPERTIES if k not in values)
    for k in conflicts:
        del values[k]
    for low, high, inclusive in (("d_mm", "da_min_mm", False), ("da_min_mm", "da_max_mm", True),
                                 ("da_max_mm", "D_mm", False), ("d_mm", "Da_max_mm", False),
                                 ("Da_max_mm", "D_mm", False), ("d_mm", "D_mm", False)):
        if low in values and high in values and (values[low] > values[high] or
                                                 (values[low] == values[high] and not inclusive)):
            conflicts.append(low + "/" + high)
    for issue in conflicts:
        for key in issue.split("/"):
            values.pop(key, None)
    return dict(parameters=values, sources=sources, missing=missing, conflicts=conflicts,
                assumed_records=assumptions)


def _envelope(shaft):
    # Reconstruct the exact decimal reactions for inclusive rating comparisons.
    # span() has already checked the input, equilibrium and all shaft/post criteria.
    length = rational(shaft["inputs"]["shaft"]["span_mm"])
    loads = []
    for case in shaft["inputs"]["cases"]:
        x, p = rational(case["x_mm"]), rational(case["force_N"])
        for side, arm in (("left", length-x), ("right", x)):
            loads.append((p*arm/length, case["id"], side))
    load, case_id, side = max(loads, key=lambda item: item[0])
    longest = max(shaft["inputs"]["cases"], key=lambda c:c["cycles"])
    return load, dict(radial_N=float(load), case=case_id, side=side,
                      cycles=longest["cycles"], cycles_case=longest["id"])


def _evaluate(candidate, spec, load, cycles):
    catalog = _catalog(candidate, spec["as_of"])
    req = spec["requirements"]
    row = dict(deepcopy(candidate), **catalog, checks={}, failed=[], screening_status="UNVERIFIED")
    p = catalog["parameters"]
    # Both high-load limits must be known before applying the basic life law.
    domain = []
    if "C_N" in p and 2*load > rational(p["C_N"]):
        domain.append("P_exceeds_half_C")
    if "C0_N" in p and load > rational(p["C0_N"]):
        domain.append("P_exceeds_C0")
    life = None
    if not domain and "C_N" in p and "C0_N" in p:
        life = 10**6 * (rational(p["C_N"])/load)**3
    safety = rational(p["C0_N"])/load if "C0_N" in p else None
    # Missing independent dimensions cannot erase a known interface failure.
    checks = {
        "d_mm": p["d_mm"] == spec["span"]["shaft"]["d_mm"] if "d_mm" in p else None,
        "D_mm": p["D_mm"] == req["D_mm"] if "D_mm" in p else None,
        "B_mm": p["B_mm"] == req["B_mm"] if "B_mm" in p else None,
        "da_min_mm": req["da_mm"] >= p["da_min_mm"] if "da_min_mm" in p else None,
        "da_max_mm": req["da_mm"] <= p["da_max_mm"] if "da_max_mm" in p else None,
        "Da_max_mm": req["Da_mm"] <= p["Da_max_mm"] if "Da_max_mm" in p else None,
        "ra_max_mm": req["ra_mm"] <= p["ra_max_mm"] if "ra_max_mm" in p else None,
        "protection": p["protection"] in req["protection"] if "protection" in p else None,
        "clearance": p["clearance"] == "CN" if "clearance" in p else None,
        "grease_rpm": p["grease_rpm"] >= req["rpm"] if "grease_rpm" in p else None,
        "static_factor": safety >= rational(req["static_factor"]) if safety is not None else None,
        "L10_cycles": life >= cycles if life is not None else None,
    }
    failed = [k for k,v in checks.items() if v is False]
    row.update(checks=checks, failed=failed, domain_issues=domain,
               L10_cycles=float(life) if life is not None else None,
               L10_hours=float(life/(60*rational(req["rpm"]))) if life is not None else None,
               static_factor=float(safety) if safety is not None else None,
               screening_status="FAIL" if failed else (
                   "UNVERIFIED" if domain or catalog["missing"] or catalog["conflicts"] else "PASS"))
    return row


def _offers(prices, ids, eligible, as_of):
    fields(prices, "prices", "currency", "max_lead_days", "quotes")
    currency = _currency(prices["currency"])
    deadline = number(prices["max_lead_days"], "max_lead_days", 0, 100000, integer=True)
    offers, seen = {}, set()
    for q in rows(prices["quotes"], "quotes", 0, 256):
        fields(q, "quote", "id", "basis", "source", "currency", "unit_minor", "available",
               "lead_days", "issued", "valid_until")
        key = label(q["id"], "quote")
        if key not in ids or key in seen:
            raise ValueError("expected at most one quote per known candidate id")
        seen.add(key)
        _basis(q["basis"])
        _text(q["source"], "quote source")
        _currency(q["currency"])
        number(q["unit_minor"], "unit_minor", 1, 10**15, integer=True)
        number(q["available"], "available", 0, 10**10, integer=True)
        number(q["lead_days"], "lead_days", 0, 100000, integer=True)
        if _date(q["issued"]) > _date(q["valid_until"]):
            raise ValueError("reversed quote validity")
        if key not in eligible:
            continue
        ok = dict(documented=q["basis"] == "documented", currency=q["currency"] == currency,
                  validity=q["issued"] <= as_of <= q["valid_until"],
                  quantity=q["available"] >= 2, lead_days=q["lead_days"] <= deadline)
        offers[key] = dict(quote=deepcopy(q), failed=[k for k,v in ok.items() if not v],
                           total_minor=2*q["unit_minor"] if all(ok.values()) else None)
    return offers


def bearings(spec):
    """Recompute the supporting span and screen an explicitly supplied bearing catalog."""
    if type(spec) is not dict or spec.get("mode") not in ("course", "engineering"):
        raise ValueError("expected course or engineering mode")
    engineering = spec["mode"] == "engineering"
    if not engineering:
        spec = {k:v for k,v in spec.items() if k != "prices"}
    fields(spec, "bearings", "schema", "model", "mode", "as_of", "span", "requirements",
           "candidates", *(["prices"] if "prices" in spec else []))
    model(spec, "radial_pair")
    as_of = _date(spec["as_of"])
    shaft = span(spec["span"])
    _requirements(spec["requirements"], spec["span"]["shaft"]["d_mm"])
    load, envelope = _envelope(shaft)
    candidates, ids, models = [], set(), set()
    for c in rows(spec["candidates"], "candidates", 1, 128):
        fields(c, "bearing", "id", "brand", "designation", "complexity", "records")
        key = label(c["id"], "bearing")
        identity = tuple(" ".join(_text(c[k], k).casefold().split()) for k in ("brand", "designation"))
        if key.casefold() in ids or identity in models:
            raise ValueError("duplicate bearing id or model; group sources under one candidate")
        ids.add(key.casefold())
        models.add(identity)
        number(c["complexity"], "complexity", 1, 100000, integer=True)
        candidates.append(_evaluate(c, spec, load, envelope["cycles"]))

    matches = sorted(c["id"] for c in candidates if c["screening_status"] == "PASS")
    upstream = shaft["screening_status"]
    pending = any(c["screening_status"] == "UNVERIFIED" for c in candidates)
    if upstream == "FAIL" or (not matches and not pending):
        screening = "FAIL"
    elif upstream != "PASS" or not matches:
        screening = "UNVERIFIED"
    else:
        screening = "PASS"
    options = [c for c in candidates if c["id"] in matches and screening == "PASS"]
    result = dict(schema=1, model=spec["model"], mode=spec["mode"], as_of=as_of,
                  span=shaft, envelope=envelope, requirements=deepcopy(spec["requirements"]),
                  candidates=candidates, technical_matches=matches, screening_status=screening,
                  engineering_release=False)
    if engineering:
        prices = spec.get("prices")
        offers = (_offers(prices, {c["id"] for c in candidates}, {c["id"] for c in options}, as_of)
                  if "prices" in spec else {})
        if prices:
            result.update(currency=prices["currency"], max_lead_days=prices["max_lead_days"])
        for c in options:
            c["offer"] = offers.get(c["id"], dict(failed=["missing_quote"], total_minor=None))
        options = [c for c in options if not c["offer"]["failed"]]
        result["rank"] = ["total_minor", "id"]
        def score(c):
            return c["offer"]["total_minor"]
    else:
        result["rank"] = ["complexity", "id"]
        def score(c):
            return c["complexity"]
    options.sort(key=lambda c:(score(c), c["id"]))
    winner = options[0] if options else None
    status = screening
    if screening == "PASS" and (not winner or shaft["status"] != "PASS"
            or spec["requirements"]["basis"] == "assumed" or winner["assumed_records"]):
        status = "UNVERIFIED"
    result.update(status=status, recommended=winner["id"] if winner else None,
                  alternatives=[c["id"] for c in options[1:]],
                  ties=[c["id"] for c in options if score(c) == score(winner)])
    return result
