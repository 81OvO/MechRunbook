"""Contracts between mechanism definitions, numerical checks and output writers."""

from dataclasses import dataclass
from operator import ge, le
import re
from typing import Callable

from .units import finite


@dataclass(frozen=True)
class Metric:
    metric: str
    label: str
    actual: float
    unit: str
    phase_deg: float


@dataclass(frozen=True)
class Criterion:
    parameter: str
    unit: str
    operator: str


@dataclass(frozen=True)
class Analysis:
    title: str
    method: str
    series: dict[str, tuple[float, ...]]
    metrics: tuple[Metric, ...]
    plot_key: str
    plot_label: str


@dataclass(frozen=True)
class Mechanism:
    units: dict[str, str]
    evaluate: Callable[[dict[str, float], tuple[float, ...]], Analysis]
    criteria: dict[str, Criterion]
    description: str
    validate_limits: Callable[[dict[str, float]], None]
    defaults: tuple[tuple[str, float], ...] = ()


def worst_error(observed, reference, phases, unit, key, label):
    """Return the absolute error curve and a metric at the first largest error."""
    errors = tuple(abs(x - y) for x, y in zip(observed, reference, strict=True))
    peak = max(errors)
    return errors, Metric(key, label, peak, unit, phases[errors.index(peak)])


def validate(result, count, criteria):
    if result.plot_key not in result.series or not result.metrics:
        raise ValueError("model must provide a plot series and at least one check")
    for key, values in result.series.items():
        if not re.fullmatch("[a-z][a-z0-9_]*", key) or key == "phase_deg":
            raise ValueError(f"invalid column {key!r}")
        if len(values) != count:
            raise ValueError(f"{key} does not cover the requested phases")
        for x in values:
            finite(x, key)
    if [m.metric for m in result.metrics] != list(criteria):
        raise ValueError("metric list does not match registered criteria")
    for m in result.metrics:
        finite(m.actual, m.metric)
        if m.unit != criteria[m.metric].unit or not 0 <= finite(m.phase_deg, "phase_deg") <= 360:
            raise ValueError("unexpected unit or phase")


def compare(metric, criterion, limit):
    if criterion.operator not in ("<=", ">="):
        raise ValueError(f"unsupported operator {criterion.operator}")
    actual = finite(metric["actual"], "actual")
    limit = finite(limit, "limit")
    ok = {"<=": le, ">=": ge}[criterion.operator](actual, limit)
    return dict(metric, operator=criterion.operator, limit=limit, status="PASS" if ok else "FAIL")


def rollup(items):
    if not items:
        raise ValueError("empty set of checks")
    return "PASS" if all(item["status"] == "PASS" for item in items) else "FAIL"
