"""Evidence-aware component screens, substitutions and whole-BOM comparisons."""
from copy import deepcopy
from itertools import product

from .. import __version__
from ..solid.spec import require
from .economics import Orders, bom, quantity
from .evidence import Index, Package
from .spec import parse
from .technical import combine, screen, status


def _gates(spec, index):
    pending, assumed = index.cite(spec.get("source"))
    failed = []
    for name in ("safety", "manufacturing"):
        gate = spec["gates"].get(name)
        if gate and gate["status"] == "FAIL":
            failed.append(name)
        if not gate or gate["status"] == "UNVERIFIED":
            pending.append(name)
        if gate:
            gaps, assumptions = index.cite(gate.get("source"))
            pending.extend(gaps)
            assumed.extend(assumptions)
    return dict(status=status(failed, pending or assumed), failed=failed,
                missing=sorted(set(pending)), assumptions=sorted(set(assumed)))


def _engineering(spec, rows, eligible, gates, package, cards, build, result):
    prices = spec.get("prices")
    require(prices is None or type(prices) is dict, "expected a prices object")
    orders = Orders(spec, cards, package)
    for row in rows:
        if not eligible or row["screening_status"] != "PASS":
            row["supply"] = dict(status="BLOCKED")
            continue
        documented = not gates["assumptions"] and not row["assumptions"]
        row["supply"] = orders.evaluate(build(row), documented)

    def ranked(state):
        return sorted((r for r in rows if r["supply"]["status"] == state),
                      key=lambda r: (r["supply"]["total_minor"], r["supply"]["arrival"],
                                     r["complexity"], r["id"]))

    verified = ranked("VERIFIED")
    simulated = ranked("SIMULATED")
    result.update(terms=orders.terms, commercial_sources=orders.evidence.audit,
                  quotes=orders.quotes, order_reviews=orders.audit, missing_terms=orders.gaps,
                  rank=["total_minor", "arrival", "complexity", "id"],
                  pricing_status="VERIFIED" if verified else "SIMULATED" if simulated else
                  "INCOMPLETE" if orders.audit else "BLOCKED",
                  all_matches_priced=bool(verified) and len(verified) == len(result["technical_matches"]),
                  simulated_order=[x["id"] for x in simulated])
    return verified, simulated


def review(request, *, package=None):
    """Return a JSON-compatible offline review. Never order parts or issue releases."""
    require(type(request) is dict and request.get("mode") in ("engineering", "course"),
            "expected engineering or course mode")
    course = request["mode"] == "course"
    spec = deepcopy({k: v for k, v in request.items() if not (course and k == "prices")})
    cards, lines, duty = parse(spec)
    local = Package(package)
    index = Index(spec, local)
    gates = _gates(spec, index)
    needs = {k: quantity(line, spec["builds"]) for k, line in lines.items()}
    screens = {k: {sku: screen(line, duty[k], cards[sku], index) for sku in line["choices"]}
               for k, line in lines.items()}
    missing = [k for k, line in lines.items() if not line["choices"]]
    impossible = [k for k, choices in screens.items()
                  if choices and all(c["screening_status"] == "FAIL" for c in choices.values())]
    rows = []
    for selection in product(*(line["choices"] for line in lines.values())):
        ids = dict(zip(lines, selection))
        row = combine(spec, ids, duty, cards, screens)
        rows.append(dict(id="+".join(selection), ids=ids,
                         complexity=sum(cards[key]["item"]["complexity"] for key in selection), **row))
    matches = sorted((row for row in rows if row["screening_status"] == "PASS"),
                     key=lambda row: (row["complexity"], row["id"]))
    pending = missing or any(row["screening_status"] == "UNVERIFIED" for row in rows)
    screen_result = "FAIL" if impossible else "PASS" if matches else "UNVERIFIED" if pending else "FAIL"
    eligible = not gates["failed"] and not gates["missing"]
    result = dict(schema=1, version=__version__, mode=spec["mode"], scope=spec["scope"],
                  as_of=spec["as_of"], source=spec.get("source"), sources=index.audit,
                  gates=spec["gates"], gate_review=gates, missing_lines=missing, failed_lines=impossible,
                  request_digest_basis="canonical_course" if course else "input_bytes",
                  lines=lines, links=spec["links"], trains=spec["trains"], requirements=needs,
                  candidates={k: {name: value for name, value in card.items() if name != "values"}
                              for k, card in cards.items()},
                  screens=screens, combinations=rows, screening_status=screen_result,
                  technical_matches=[row["id"] for row in matches],
                  technical_reference=matches[0]["id"] if matches else None,
                  native_status="NOT_RUN", procurement_authorized=False, safety_release=False,
                  manufacturing_release=False, engineering_release=False, source_authenticated=False,
                  limits=["Declared operating points, interfaces and explicit links only",
                          "Review source authenticity, transcription and actual duty independently",
                          "No authorization to procure, manufacture or release"])

    def build(row):
        return bom(row["ids"], lines, cards, needs)

    if course:
        result.update(rank=["complexity", "id"])
        ranked, simulated = matches if eligible else [], []
    else:
        ranked, simulated = _engineering(spec, rows, eligible, gates, local, cards, build, result)
    choice = ranked[0] if ranked else None
    shown = choice or (simulated[0] if simulated else None) or (matches[0] if matches else None)
    result.update(recommended=choice["id"] if choice else None,
                  alternatives=[row["id"] for row in ranked[1:]],
                  technical_alternatives=[row["id"] for row in matches if row is not shown],
                  bom_for=shown["id"] if shown else None, bom=build(shown) if shown else [],
                  bom_basis="selected" if choice else "simulation" if simulated else
                            "technical_reference" if shown else None)
    if not course and (choice or simulated):
        chosen = shown["supply"]
        for item, ref, key in zip(result["bom"], chosen["order_reviews"], chosen["offers"]):
            record = next(r for r in result["order_reviews"][ref] if r["id"] == key)
            item["order"] = dict(record, supplier=result["quotes"][key]["supplier"])
        result.update(total_minor=chosen["total_minor"], arrival=chosen["arrival"])
    result["status"] = status(gates["failed"] or screen_result == "FAIL",
                              not choice or choice["assumptions"] or gates["status"] != "PASS")
    return result

