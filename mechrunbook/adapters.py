"""Optional import boundary. This module never starts or attaches to software.

A trusted application-specific adapter must validate the native evidence before
populating Trace. A positive flag alone cannot prove what an external tool ran.
"""

from dataclasses import dataclass

from .model import Criterion, compare, worst_error
from .units import finite, normalize


@dataclass(frozen=True)
class Trace:
    source: str
    input_sha256: str
    case_id: str
    unit: str
    phase_deg: tuple[float, ...]
    values: tuple[float, ...]
    calculation: bool
    measurement: bool
    saved: bool
    exited_cleanly: bool


def compare_trace(solved, case_id, column, trace, tolerance):
    """Compare one imported series against a matching solved reference.

    This is a separate check. It does not mutate the original kinematic results.
    """
    if solved.document["stage"] != "solved" or solved.document["status"] != "SOLVED":
        raise ValueError("expected a solved reference")
    if not isinstance(trace.source, str) or not trace.source.strip():
        raise ValueError("trace source is required")
    if trace.case_id != case_id or trace.input_sha256 != solved.document["input_sha256"]:
        raise ValueError("trace does not identify this case and solve request")
    stages = {key: getattr(trace, key) for key in
              ("calculation", "measurement", "saved", "exited_cleanly")}
    rejected = [key for key, status in stages.items() if status is not True]
    if rejected:
        raise ValueError("unverified external stages: " + ", ".join(rejected))
    curve = solved.curves[case_id]
    if column not in curve or column == "phase_deg" or not column.endswith("_" + trace.unit):
        raise ValueError("unknown reference column or mismatched measurement unit")
    if trace.unit not in ("mm", "deg"):
        raise ValueError("unsupported trace unit")
    limit = normalize({"tol": tolerance}, {"tol": trace.unit})["tol"]
    if limit < 0:
        raise ValueError("negative tolerance")
    for q in trace.phase_deg:
        finite(q, "phase_deg")
    for x in trace.values:
        finite(x, "observed")
    if tuple(trace.phase_deg) != curve["phase_deg"]:
        raise ValueError("trace phase mismatch")
    _, peak = worst_error(trace.values, curve[column], curve["phase_deg"], trace.unit,
                          "max_abs_error", "外部轨迹最大绝对误差")
    check = compare(vars(peak), Criterion("tolerance", trace.unit, "<="), limit)
    return dict(check, stages=stages, source=trace.source, case_id=case_id,
                input_sha256=trace.input_sha256, reference_column=column)
