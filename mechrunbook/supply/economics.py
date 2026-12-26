"""Complete, independently shipped SKU orders. All monetary values are integers."""
from datetime import date
import re

from ..catalog.spec import day, identifier, text
from ..solid.spec import require
from ..verification.inputs import rows
from .evidence import Index
from .spec import count, keys


TERMS = ("supplier", "specification_sha256", "source", "currency", "destination",
         "issued", "valid_until", "available", "lead_days", "minimum", "pack",
         "max_extra", "tiers", "freight_minor", "setup_minor", "duty_bps", "tax_bps")


def _ceiling(a, b):
    return (a+b-1)//b


def _rate(a, bps):
    return (a*bps+5000)//10000


def quantity(line, builds):
    installed = line["qty"]*builds
    net = installed + line["spares"]
    gross = _ceiling(net*10000, 10000-line["loss_bps"])
    return dict(line=line["id"], qty=line["qty"], builds=builds, installed=installed,
                spares=line["spares"], loss_bps=line["loss_bps"], loss=gross-net, gross=gross)


def bom(ids, lines, cards, requirements):
    groups = {}
    for line, sku in ids.items():
        item = cards[sku]["item"]
        row = groups.setdefault(sku, dict(id=sku, kind=item["kind"], maker=item.get("maker"),
            model=item.get("model"), source=item.get("source"), qty=0, installed=0, spares=0, loss=0,
            gross=0, lines=[], specification_sha256=cards[sku]["specification_sha256"]))
        for key in ("qty", "installed", "spares", "loss", "gross"):
            row[key] += requirements[line][key]
        row["lines"].append(line)
    return list(groups.values())


def _currency(code):
    require(re.fullmatch("[A-Z]{3}", text(code, "currency")), "expected three-letter currency")


def _validate(q, cards):
    keys(q, "quote", ("id", "sku"), TERMS)
    identifier(q["id"])
    require(identifier(q["sku"]) in cards, "unknown quoted SKU")
    for key in TERMS:
        value = q.get(key)
        if value is None:
            continue
        if key in ("supplier", "destination"):
            text(value, key)
        elif key == "currency":
            _currency(value)
        elif key == "source":
            identifier(value)
        elif key in ("issued", "valid_until"):
            day(value)
        elif key == "specification_sha256":
            require(type(value) is str and re.fullmatch("[a-f0-9]{64}", value),
                    "expected lowercase quoted specification digest")
        elif key == "tiers":
            previous = 0
            for tier in rows(value, "tiers", 0, 128):
                keys(tier, "tier", ("from_qty", "unit_minor"))
                previous = count(tier["from_qty"], "strictly ascending tiers", previous+1, 10**16)
                count(tier["unit_minor"], "unit_minor", 1, 10**15)
        elif key in ("duty_bps", "tax_bps"):
            count(value, key, 0, 100000)
        elif key == "lead_days":
            count(value, key, 0, 100000)
        else:
            count(value, key, int(key in ("pack", "minimum")), 10**16)
    if q.get("issued") and q.get("valid_until"):
        require(q["issued"] <= q["valid_until"], "reversed quote validity")


def _cost(q, units, unit):
    merchandise = units*unit
    duty = _rate(merchandise, q["duty_bps"])
    net = merchandise+duty+q["setup_minor"]+q["freight_minor"]
    tax = _rate(net, q["tax_bps"])
    return dict(ordered=units, unit_minor=unit, merchandise_minor=merchandise, duty_minor=duty,
                setup_minor=q["setup_minor"], freight_minor=q["freight_minor"], tax_minor=tax,
                total_minor=net+tax)


def _best_quantity(q, gross):
    # Cost is non-decreasing within an all-units tier. Check only its first
    # legal pack multiple, including threshold jumps that cross other tiers.
    pack = q["pack"]
    first = _ceiling(max(gross, q["minimum"]), pack)*pack
    last = min(q["available"], first+q["max_extra"])
    candidates = []
    for i, tier in enumerate(q["tiers"]):
        amount = max(first, _ceiling(tier["from_qty"], pack)*pack)
        if amount > last or (i+1 < len(q["tiers"]) and amount >= q["tiers"][i+1]["from_qty"]):
            continue
        candidates.append(dict(tier_from=tier["from_qty"], **_cost(q, amount, tier["unit_minor"])))
    best = min(candidates, key=lambda c: (c["total_minor"], c["ordered"]), default=None)
    return first, best


class Orders:
    def __init__(self, spec, cards, package):
        p = spec.get("prices") or {}
        keys(p, "prices", (), ("currency", "destination", "need_by", "quotes", "sources"))
        self.terms = {k: p.get(k) for k in ("currency", "destination", "need_by")}
        self.gaps = ["prices."+k for k, v in self.terms.items() if v is None]
        if p.get("currency") is not None:
            _currency(p["currency"])
        if p.get("destination") is not None:
            text(p["destination"], "destination")
        if p.get("need_by") is not None:
            day(p["need_by"])
        self.as_of = spec["as_of"]
        self.quotes = {}
        self.index = {k: [] for k in cards}
        self.audit = {}
        supplied = set()
        for q in rows(p.get("quotes", []), "quotes", 0, 512):
            _validate(q, cards)
            key = q["id"]
            require(key.casefold() not in supplied, "duplicate quote ID")
            self.quotes[key] = q
            self.index[q["sku"]].append(key)
            supplied.add(key.casefold())
        self.evidence = Index(dict(spec, prices=p), package, commercial=True)

    def _evaluate(self, q, item):
        issues, assumed = self.evidence.cite(q.get("source"), q.get("supplier"))
        issues.extend("missing."+k for k in TERMS if q.get(k) is None)
        issues.extend(self.gaps)
        record = dict(id=q["id"], missing=issues, assumptions=assumed, rejected=[])
        rejected = record["rejected"]
        for k in ("currency", "destination"):
            if q.get(k) and self.terms[k] and q[k] != self.terms[k]:
                rejected.append(k+"_mismatch")
        if q.get("specification_sha256") and q["specification_sha256"] != item["specification_sha256"]:
            rejected.append("specification_mismatch")
        if (q.get("issued") or self.as_of) > self.as_of or (q.get("valid_until") or self.as_of) < self.as_of:
            rejected.append("outside_validity")
        if q.get("lead_days") is not None:
            ordinal = date.fromisoformat(self.as_of).toordinal()+q["lead_days"]
            require(ordinal <= date.max.toordinal(), "arrival beyond calendar range")
            record["arrival"] = date.fromordinal(ordinal).isoformat()
            if self.terms["need_by"] and record["arrival"] > self.terms["need_by"]:
                rejected.append("late")
        if not q.get("tiers"):
            issues.append("no_tiers")
        if not any(q.get(k) is None for k in ("minimum", "available", "pack")):
            pack = q["pack"]
            first = _ceiling(max(item["gross"], q["minimum"]), pack)*pack
            record["minimum_order"] = first
            if first > q["available"]:
                rejected.append("insufficient_quantity")
        if not issues and not rejected:
            first, best = _best_quantity(q, item["gross"])
            if best:
                record.update(best, extra=best["ordered"]-first, surplus=best["ordered"]-item["gross"])
            else:
                issues.append("no_applicable_tier")
        record["status"] = "FAIL" if rejected else "UNVERIFIED" if issues or assumed else "PASS"
        return record

    def evaluate(self, items, documented):
        selections, missing, assumptions, refs = [], [], [], []
        for item in items:
            sku = item["id"]
            key = f"{sku}/{item['gross']}"
            refs.append(key)
            if key not in self.audit:
                self.audit[key] = [self._evaluate(self.quotes[q], item) for q in self.index[sku]]
            offers = self.audit[key]
            if not offers:
                missing.append(sku+".no_quote")
            usable = [o for o in offers if "total_minor" in o]
            if not usable:
                if offers:
                    missing.append(sku+".no_eligible_quote")
                continue
            # A cheaper hypothetical offer can never displace verified supply.
            selected = min(usable, key=lambda o: (bool(o["assumptions"]), o["total_minor"],
                                                  o["arrival"], o["id"]))
            assumptions.extend(selected["assumptions"])
            selections.append(selected)
        result = dict(order_reviews=refs, missing=missing, assumptions=sorted(set(assumptions)))
        if missing:
            result["status"] = "INCOMPLETE"
        else:
            result.update(status="VERIFIED" if documented and not assumptions else "SIMULATED",
                          offers=[r["id"] for r in selections],
                          arrival=max(r["arrival"] for r in selections),
                          total_minor=sum(r["total_minor"] for r in selections))
        return result

