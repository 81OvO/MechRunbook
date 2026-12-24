"""One-dimensional end clearances for a translating body and two fixed stop faces."""
from .inputs import number, rational, rows


LOSSES = ("tolerance_mm", "deflection_mm", "overshoot_mm")
BUDGET = (*LOSSES, "required_gap_mm")


def _interval(request, key):
    a, b = (rational(number(x, key, -1e6, 1e6)) for x in rows(request[key], key, 2, 2))
    if a > b or (a == b and key != "travel_mm"):
        raise ValueError(f"invalid interval for {key}")
    return a, b


def _geometry(gap):
    return "PENETRATION" if gap < 0 else "CONTACT" if gap == 0 else "SEPARATE"


def _end(side, gap, budget):
    if type(budget) is not dict or budget.keys() - set(BUDGET):
        raise ValueError(f"{side} expects only {', '.join(BUDGET)}")
    values = {k:budget.get(k) for k in BUDGET}
    known = {k:rational(number(v, f"{side}.{k}", 0, 1e6))
             for k,v in values.items() if v is not None}
    missing = [k for k in BUDGET if k not in known]
    required = known.get("required_gap_mm")
    # Each unknown loss can only decrease the worst gap. Never treat this bound
    # as the computed worst gap until all three losses have been supplied.
    bound = gap - sum(known[k] for k in LOSSES if k in known)
    worst = bound if all(k in known for k in LOSSES) else None
    kind = "INCOMPLETE"
    if worst is not None:
        if worst <= 0:
            kind = _geometry(worst)
        elif required is not None:
            kind = "SHORTFALL" if worst < required else "CLEAR"
    return dict(nominal_gap_mm=float(gap), exact_nominal_gap_mm=str(gap), nominal_kind=_geometry(gap),
                budget=values, missing=missing, gap_upper_bound_mm=float(bound),
                violation_proven=bound <= 0 or (required is not None and bound < required),
                worst_gap_mm=None if worst is None else float(worst),
                exact_worst_gap_mm=None if worst is None else str(worst),
                margin_mm=None if missing else float(worst-required),
                kind=kind, passed=kind == "CLEAR")


def clearance(request):
    """Check both stops over the closed, unchanged translation interval in mm."""
    keys = {"schema", "moving_mm", "stops_mm", "travel_mm"}
    if (type(request) is not dict or not keys <= request.keys() <= keys | {"lower", "upper"}
            or type(request["schema"]) is not int or request["schema"] != 1):
        raise ValueError("expected schema 1, moving_mm, stops_mm, travel_mm and optional lower, upper")
    a, b = _interval(request, "moving_mm")
    left, right = _interval(request, "stops_mm")
    lo, hi = _interval(request, "travel_mm")
    # The gaps are affine in translation q with slopes +1 and -1 respectively.
    lower = _end("lower", a+lo-left, request.get("lower", {}))
    upper = _end("upper", right-b-hi, request.get("upper", {}))
    missing = [f"{side}.{key}" for side, row in (("lower", lower), ("upper", upper))
               for key in row["missing"]]
    return dict(schema=1, model="axial_stops", moving_mm=list(request["moving_mm"]),
                stops_mm=list(request["stops_mm"]), travel_mm=list(request["travel_mm"]),
                lower=lower, upper=upper, budget_complete=not missing, missing=missing,
                status="PASS" if lower["passed"] and upper["passed"] else "FAIL",
                engineering_release=False)
