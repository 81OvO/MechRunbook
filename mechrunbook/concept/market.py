"""Compare whole-system offers only for hard-gate survivors."""
from datetime import date
import re

from ..api import digest
from ..verification.inputs import fields, rows
from .inputs import text


def _date(value):
    if type(value) is not str or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("expected YYYY-MM-DD")
    return date.fromisoformat(value)


def basis(market):
    fields(market, "market", "as_of", "basis", "currency", "quotes")
    _date(market["as_of"])
    text(market["basis"])
    if not re.fullmatch("[A-Z]{3}", text(market["currency"])):
        raise ValueError("expected three-letter currency")
    return {"currency": market["currency"], "basis": market["basis"]}


def _inspect(quote, known, as_of):
    fields(quote, "offer", "specification_sha256", "supplier", "source", "issued", "expires",
           "available", "total_minor", "evidence")
    key = text(quote["specification_sha256"])
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("invalid specification digest")
    for k in ("supplier", "source"):
        text(quote[k])
    issued, expires = _date(quote["issued"]), _date(quote["expires"])
    amount = quote["total_minor"]
    if (issued > expires or type(quote["available"]) is not bool
            or type(amount) is not int or not 1 <= amount <= 2**53
            or quote["evidence"] not in ("document", "assumption")):
        raise ValueError("invalid offer terms")
    reasons = []
    row = known.get(key)
    if not row:
        reasons.append("specification_mismatch")
    elif not row["feasible"]:
        reasons.append("failed_gates")
    if quote["evidence"] != "document":
        reasons.append("undocumented")
    if not issued <= as_of <= expires:
        reasons.append("outside_validity")
    if not quote["available"]:
        reasons.append("supply_unconfirmed")
    return dict(candidate=row["id"] if row else None, reasons=reasons,
                offer_sha256=digest(quote), eligible=not reasons)


def compare(market, candidates, ranked):
    known = {row["specification_sha256"]: row for row in candidates}
    as_of = _date(market["as_of"])
    audit, best = [], {}
    for index, quote in enumerate(rows(market["quotes"], "quotes", 0, 8192)):
        check = _inspect(quote, known, as_of)
        audit.append(dict(index=index, **check))
        if check["eligible"]:
            pair = (quote["total_minor"], index)
            key = check["candidate"]
            best[key] = min(pair, best.get(key, pair))
    missing = [row["id"] for row in ranked if row["id"] not in best]
    complete = bool(ranked) and not missing
    summary = {k: dict(total_minor=v, offer_index=i) for k, (v, i) in best.items()}
    return dict(as_of=market["as_of"], **basis(market), audit=audit, eligible_offers=summary,
                missing=missing, complete=complete, evidence_authenticated=False,
                procurement_release=False)
