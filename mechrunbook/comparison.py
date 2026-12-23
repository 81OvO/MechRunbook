"""Standalone absolute comparison for aligned arrays. No mechanism dependencies."""

from decimal import Decimal, localcontext

from .units import FACTORS, finite


def _as_float(x):
    v = finite(float(x), "normalized value")
    if x and not v:
        raise ValueError("normalized value underflow")
    return v


def _value(x, symbol, unit):
    if type(x) not in (int, float, Decimal):
        raise ValueError("values must be finite numbers")
    number = Decimal(str(x))
    if not number.is_finite() or len(number.as_tuple().digits) > 64:
        raise ValueError("expected a finite number of at most 64 significant digits")
    if not isinstance(symbol, str) or symbol not in FACTORS[unit]:
        raise ValueError(f"unit must be compatible with {unit}")
    _as_float(number)
    value = number * Decimal(str(FACTORS[unit][symbol]))
    _as_float(value)
    return value


def compare(request):
    """Independent aligned comparison. Exact decimal length conversion and subtraction."""
    if type(request) is not dict or request.keys() != {"schema", "observed", "reference", "tolerance"}:
        raise ValueError("provide schema, observed, reference and tolerance")
    if type(request["schema"]) is not int or request["schema"] != 1:
        raise ValueError("schema must be integer 1")
    observed, reference = request["observed"], request["reference"]
    for series in (observed, reference):
        if (type(series) is not dict or series.keys() != {"values", "unit"}
                or not isinstance(series["unit"], str) or type(series["values"]) is not list
                or not 1 <= len(series["values"]) <= 250000):
            raise ValueError("a series requires a unit and 1 to 250000 values")
    tolerance = request["tolerance"]
    if type(tolerance) is not list or len(tolerance) != 2:
        raise ValueError("tolerance requires [number, unit]")
    unit = next((u for u, factors in FACTORS.items() if observed["unit"] in factors), None)
    if unit is None:
        raise ValueError("unknown observed unit")
    with localcontext() as ctx:
        # Covers the full accepted exponent span plus operand digits and conversion.
        ctx.prec = 768
        limit = _value(tolerance[0], tolerance[1], unit)
        if limit < 0:
            raise ValueError("negative tolerance")
        peak = Decimal(-1)
        pairs = zip(observed["values"], reference["values"], strict=True)
        for i, (left, right) in enumerate(pairs):
            x = _value(left, observed["unit"], unit)
            y = _value(right, reference["unit"], unit)
            error = abs(x - y)
            if error > peak:
                peak, index, a, b = error, i, x, y
        return dict(tool="compare", status="PASS" if peak <= limit else "FAIL",
                    points=len(observed["values"]), worst_index=index,
                    observed=_as_float(a), reference=_as_float(b), actual=_as_float(peak),
                    unit=unit, operator="<=", limit=_as_float(limit),
                    actual_decimal=str(peak.normalize()), limit_decimal=str(limit.normalize()))
