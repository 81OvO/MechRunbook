"""Limit fits and manufacturing checks at one support of a radial bearing pair."""
from copy import deepcopy
from fractions import Fraction
from typing import NamedTuple

from ..verification import bearings
from ..verification.inputs import fields, label, model, number, rational, rows


class _Band(NamedTuple):
    nominal: Fraction
    low: Fraction
    high: Fraction

    def signed(self, sign):
        if type(sign) is not int or sign not in (-1, 1):
            raise ValueError("each dimension sign must be integer +1 or -1")
        return self if sign == 1 else _Band(-self.nominal, -self.high, -self.low)

    def plus(self, other):
        return _Band(self.nominal+other.nominal, self.low+other.low, self.high+other.high)

    def report(self):
        return dict(nominal_mm=float(self.nominal), min_mm=float(self.low), max_mm=float(self.high))


def _q(x, name, low=0, high=1e6):
    return rational(number(x, name, low, high))


def _text(value, name):
    if type(value) is not str or not value.strip() or not value.isprintable() or len(value) > 1024:
        raise ValueError(f"invalid {name}")


def _basis(record, name, assumptions):
    _text(record["source"], name+".source")
    if record["basis"] == "assumed":
        assumptions.append(name)
    elif record["basis"] != "documented":
        raise ValueError(f"{name} needs assumed or documented basis")


def _size(nominal, record, name, radius=False):
    lo = _q(record["lower_um"], name+".lower_um", -1e6)
    hi = _q(record["upper_um"], name+".upper_um", -1e6)
    if lo >= hi:
        raise ValueError(f"{name} requires positive tolerance width")
    n = rational(nominal)
    result = _Band(n, n+lo/1000, n+hi/1000)
    if result.low < 0 or (not radius and result.low == 0):
        raise ValueError(f"invalid minimum size of {name}")
    return result


def _feature(nominal, item, name, assumptions, *extra):
    fields(item, name, "lower_um", "upper_um", "max_ra_um", "process", *extra)
    size = _size(nominal, item, name, radius=name == "features.ra")
    process = item["process"]
    fields(process, name+".process", "operation", "basis", "source", "tolerance_um", "ra_um")
    _basis(process, name+".process", assumptions)
    _text(process["operation"], "operation")
    width = (size.high-size.low)*1000
    capable = _q(process["tolerance_um"], "tolerance_um", 1e-6) <= width
    finish = _q(process["ra_um"], "ra_um", 1e-6) <= _q(item["max_ra_um"], "max_ra_um", 1e-6)
    return size, dict(deepcopy(item), **size.report(), width_um=float(width),
                      tolerance_ok=capable, ra_ok=finish)


def _limit(name, size, limits, nominal, checks):
    fields(limits, name, "min_mm", "max_mm")
    lo = _q(limits["min_mm"], name+".min_mm", -1e6)
    hi = _q(limits["max_mm"], name+".max_mm", -1e6)
    if lo > hi:
        raise ValueError(f"{name} limits are reversed")
    nominal[name] = lo <= size.nominal <= hi
    checks[name] = lo <= size.low and size.high <= hi
    return dict(**size.report(), limits=deepcopy(limits), nominal_ok=nominal[name],
                passed=checks[name], lower_margin_mm=float(size.low-lo), upper_margin_mm=float(hi-size.high))


def _path(name, path, diameter, width, nominal, checks):
    keys = ("tool_max_mm", "passage_min_mm", "eccentricity_mm", "radial_margin_mm",
            "tool_length_max_mm", "stroke_mm", "available_min_mm", "axial_margin_mm")
    fields(path, name, *keys)
    tool, passage, eccentricity, radial, length, stroke, available, axial = (
        _q(path[k], k, 0 if k in ("eccentricity_mm", "radial_margin_mm", "axial_margin_mm") else 1e-6)
        for k in keys)
    def space(d, b):
        opening = max(d, tool) + 2*(eccentricity+radial)
        travel = length + b + stroke + axial
        return opening, travel
    nd, nb = space(diameter.nominal, width.nominal)
    required_d, required_z = space(diameter.high, width.high)
    nominal[name+".radial"] = passage >= nd
    nominal[name+".axial"] = available >= nb
    checks[name+".radial"] = passage >= required_d
    checks[name+".axial"] = available >= required_z
    return dict(deepcopy(path), required_diameter_mm=float(required_d), required_length_mm=float(required_z),
                radial_surplus_mm=float((passage-required_d)/2), axial_surplus_mm=float(available-required_z),
                nominal_ok=passage >= nd and available >= nb,
                passed=passage >= required_d and available >= required_z)


def _interfaces(p, rings, features, checks, nominal):
    # The ring seats and the nominal shoulders are inherited, never independently overridden.
    da, housing, radius = (features[k] for k in ("da", "Da", "ra"))
    for out, a, b, r, shaft, hole, d, outer in (
            (nominal, da.nominal, housing.nominal, radius.nominal,
             features["shaft"].nominal, features["housing"].nominal, rings["d"].nominal, rings["D"].nominal),
            (checks, da.low, housing.high, radius.high, features["shaft"].high,
             features["housing"].low, rings["d"].high, rings["D"].low)):
        out["da_min_mm"] = a >= rational(p["da_min_mm"])
        out["Da_max_mm"] = b <= rational(p["Da_max_mm"])
        out["ra_max_mm"] = r <= rational(p["ra_max_mm"])
        out["shaft_shoulder"] = max(d, shaft) < a
        out["housing_shoulder"] = b < min(outer, hole)
    nominal["da_max_mm"] = da.nominal <= rational(p["da_max_mm"])
    checks["da_max_mm"] = da.high <= rational(p["da_max_mm"])
    nominal["shoulder_order"] = da.nominal < housing.nominal
    checks["shoulder_order"] = da.high < housing.low


def fit(request):
    """Check one specified candidate, preserving the upstream result and evidence limits."""
    fields(request, "fit", "schema", "model", "bearings", "candidate_id", "basis", "source",
           "rings", "features", "fits", "stack", "access")
    model(request, "bearing_fit")
    selected = label(request["candidate_id"], "candidate_id")
    upstream = bearings(request["bearings"])
    item = next((c for c in upstream["candidates"] if c["id"] == selected), None)
    if item is None:
        raise ValueError("unknown candidate_id")
    assumptions = []
    _basis(request, "fit", assumptions)
    result = dict(schema=1, model=request["model"], candidate_id=selected, mode=upstream["mode"],
                  bearings=upstream, basis=request["basis"], source=request["source"],
                  assumptions=assumptions, engineering_release=False)
    if upstream["screening_status"] != "PASS" or selected not in upstream["technical_matches"]:
        statuses = (item["screening_status"], upstream["span"]["screening_status"])
        status = "FAIL" if "FAIL" in statuses else "UNVERIFIED"
        return dict(result, status=status, screening_status=status, nominal_status="NOT_RUN",
                    failed=["upstream"] if status == "FAIL" else [], checks={}, stop="upstream")

    p, req = item["parameters"], upstream["requirements"]
    nominal, checks = {}, {}
    rings = request["rings"]
    fields(rings, "rings", "d", "D", "B", "basis", "source")
    _basis(rings, "rings", assumptions)
    sizes = {}
    result["rings"] = dict(basis=rings["basis"], source=rings["source"])
    for k in ("d", "D", "B"):
        fields(rings[k], k, "lower_um", "upper_um")
        sizes[k] = _size(p[k+"_mm"], rings[k], k)
        result["rings"][k] = dict(rings[k], **sizes[k].report())

    names = dict(shaft=p["d_mm"], housing=p["D_mm"], da=req["da_mm"], Da=req["Da_mm"], ra=req["ra_mm"])
    fields(request["features"], "features", *names)
    features = {}
    result["features"] = {}
    for k, n in names.items():
        feature, detail = _feature(n, request["features"][k], "features."+k, assumptions)
        features[k] = feature
        result["features"][k] = detail
        checks["features."+k+".tolerance"] = detail["tolerance_ok"]
        checks["features."+k+".Ra"] = detail["ra_ok"]
    _interfaces(p, sizes, features, checks, nominal)
    fields(request["fits"], "fits", "shaft", "housing")
    fit_sizes = dict(shaft=sizes["d"].plus(features["shaft"].signed(-1)),
                     housing=features["housing"].plus(sizes["D"].signed(-1)))
    result["fits"] = {k:_limit("fits."+k, v, request["fits"][k], nominal, checks)
                      for k,v in fit_sizes.items()}

    stack = request["stack"]
    fields(stack, "stack", "sign_B", "limits", "terms")
    total = sizes["B"].signed(stack["sign_B"])
    details, ids = [], {"b"}
    for term in rows(stack["terms"], "stack.terms", 1, 128):
        if type(term) is not dict:
            raise ValueError("expected stack term")
        key = label(term.get("id"), "term")
        if key.casefold() in ids:
            raise ValueError("duplicate chain term or reserved B")
        ids.add(key.casefold())
        n = number(term.get("nominal_mm"), "nominal_mm", .000001, 1e6)
        name = "stack."+key
        size, detail = _feature(n, term, name, assumptions, "id", "sign", "nominal_mm")
        checks[name+".tolerance"] = detail["tolerance_ok"]
        checks[name+".Ra"] = detail["ra_ok"]
        total = total.plus(size.signed(term["sign"]))
        details.append(detail)
    result["stack"] = dict(_limit("stack", total, stack["limits"], nominal, checks),
                           sign_B=stack["sign_B"], terms=details)

    paths = ("installation", "maintenance")
    fields(request["access"], "access", *paths)
    result["access"] = {k:_path("access."+k, request["access"][k], sizes["D"], sizes["B"],
                                nominal, checks) for k in paths}
    failed = [k for k,v in checks.items() if not v]
    screening = "FAIL" if failed else "PASS"
    pending = (assumptions or item["assumed_records"] or upstream["status"] != "PASS"
               or (upstream["mode"] == "engineering" and item["offer"]["failed"]))
    status = "UNVERIFIED" if pending and not failed else screening
    return dict(result, nominal_checks=nominal, nominal_status="PASS" if all(nominal.values()) else "FAIL",
                checks=checks, failed=failed, screening_status=screening, status=status)
