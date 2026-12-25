"""Match supported combinations and rank only eligible, complete sets."""
from copy import deepcopy
from itertools import product
import re

from .. import __version__
from ..solid.spec import require
from ..verification.inputs import fields, number, rows
from .checks import evaluate
from .spec import day, identifier, parse, text


def _bom(combo, candidates, duty):
    result = []
    for kind, key in combo["ids"].items():
        card = candidates[key]
        qty = {"bearing":2, "fastener":duty["fastener"]["qty"]}.get(kind, 1)
        line = dict(kind=kind, id=key, maker=card["maker"], model=card["model"], qty=qty,
                    source=card["source"])
        if kind == "guide":
            line.update(rail=card["interfaces"]["rail"], rail_qty=1,
                        rail_length_mm=duty["guide"]["rail_length_mm"])
        result.append(line)
    return result


def _quotes(data, candidates, as_of):
    fields(data, "prices", "currency", "max_lead_days", "quotes")
    require(re.fullmatch("[A-Z]{3}", text(data["currency"], "currency")), "expected three-letter currency")
    days = number(data["max_lead_days"], "max_lead_days", 0, 100000, integer=True)
    quotes = {}
    for offer in rows(data["quotes"], "quotes", 0, 128):
        fields(offer, "quote", "id", "basis", "source", "currency", "unit_minor", "available",
               "lead_days", "issued", "valid_until")
        key = identifier(offer["id"])
        require(key in candidates and key not in quotes, "unknown or duplicate quote")
        require(offer["basis"] in ("documented", "assumed"), "invalid quote basis")
        text(offer["source"], "offer source")
        number(offer["available"], "available", 0, 10**10, integer=True)
        number(offer["unit_minor"], "unit_minor", 1, 10**15, integer=True)
        number(offer["lead_days"], "lead_days", 0, 100000, integer=True)
        require(day(offer["issued"]) <= day(offer["valid_until"]), "reversed quote validity")
        if (offer["basis"] == "documented" and offer["currency"] == data["currency"]
                and offer["issued"] <= as_of <= offer["valid_until"] and offer["lead_days"] <= days):
            quotes[key] = offer
    return quotes


def _rank(request, matches, candidates, eligible):
    # A guide quote covers the designated block and rail together.
    if request["mode"] == "course":
        return matches, dict(rank=["complexity", "id"])
    priced = []
    info = dict(rank=["total_minor", "id"], pricing_status="BLOCKED")
    documented = [row for row in matches if not row["assumptions"]]
    if eligible and documented and request.get("prices") is not None:
        offers = _quotes(request["prices"], candidates, request["as_of"])
        for row in documented:
            items = _bom(row, candidates, request["duty"])
            if not all(item["id"] in offers and offers[item["id"]]["available"] >= item["qty"]
                       for item in items):
                continue
            row["total_minor"] = sum(offers[item["id"]]["unit_minor"]*item["qty"] for item in items)
            priced.append(row)
        info["pricing_status"] = "COMPLETE_SETS_ONLY" if priced else "INCOMPLETE"
        if priced:
            info["currency"] = request["prices"]["currency"]
            priced.sort(key=lambda r:(r["total_minor"], r["id"]))
    return priced, info


def review(request):
    """Compute a conditional technical shortlist, evidence limits and selected BOM."""
    duty, groups = parse(request)
    candidates = {card["id"]:card for group in groups.values() for card, _ in group}
    absent = [k for k, group in groups.items() if not group]
    combinations = [evaluate(duty, combination) for combination in product(*groups.values())]
    matches = sorted((c for c in combinations if c["screening_status"] == "PASS"),
                     key=lambda c:(c["complexity"], c["id"]))
    pending = absent or any(c["screening_status"] == "UNVERIFIED" for c in combinations)
    screen = "PASS" if matches else "UNVERIFIED" if pending else "FAIL"
    gates = {k:(item["status"] if item else "UNVERIFIED") for k, item in request["gates"].items()}
    failed_gates = sorted(k for k, status in gates.items() if status == "FAIL")
    open_gates = sorted(k for k, status in gates.items() if status == "UNVERIFIED")
    eligible = request["basis"] == "documented" and not open_gates and not failed_gates
    options, rank = _rank(request, matches, candidates, eligible)
    if failed_gates:
        options = []
    choice = options[0] if options else None
    reference = matches[0] if matches else None
    selected = choice or reference
    status = screen
    if failed_gates:
        status = "FAIL"
    elif screen == "PASS" and (not choice or choice["assumptions"] or request["basis"] == "assumed"
                               or request["mode"] == "engineering" and open_gates):
        status = "UNVERIFIED"
    return dict(schema=1, version=__version__, mode=request["mode"], status=status, screening_status=screen,
                native_status="NOT_RUN", engineering_release=False, procurement_authorized=False,
                as_of=request["as_of"], basis=request["basis"], source=request["source"],
                duty=deepcopy(request["duty"]), gates=deepcopy(request["gates"]),
                failed_gates=failed_gates, open_gates=open_gates, missing_kinds=absent,
                sources=deepcopy(request["sources"]), candidates=list(candidates.values()), combinations=combinations,
                technical_matches=[c["id"] for c in matches], technical_reference=reference["id"] if reference else None,
                recommended=choice["id"] if choice else None, alternatives=[r["id"] for r in options[1:]],
                technical_alternatives=[c["id"] for c in matches if c is not selected],
                bom_for=selected["id"] if selected else None,
                bom=_bom(selected, candidates, request["duty"]) if selected else [],
                review_limits=["source text and transcription require independent confirmation",
                               "steady load only, verify slip, acceleration, duty and thermal limits",
                               "radial bearing and ball guide basic life only, verify combined loads and lubrication",
                               "check alignment, pneumatic flow, cushioning, thread stripping, fatigue and tightening",
                               "review interfaces, availability and safety independently"], **rank)
