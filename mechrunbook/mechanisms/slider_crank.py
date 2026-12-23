"""In-line slider on the positive side of the crank pin. Inward travel is positive."""

from math import cos, radians, sin, sqrt

from ..model import Analysis, Criterion, Mechanism, worst_error
from .common import resolution


def _bisect(r, length, theta):
    # Locate the slider along its guide. The squared rod length is monotonic
    # to the right of the crank pin. No analytic square root is used here.
    cx, cy = r * cos(theta), r * sin(theta)
    left, right = cx, cx + length
    for _ in range(64):
        x = (left + right) / 2
        if x == left or x == right:
            break
        if (x - cx) ** 2 + cy ** 2 < length ** 2:
            left = x
        else:
            right = x
    return r + length - (left + right) / 2


def _reference(r, length, theta):
    # Rationalized expression avoids loss of precision near zero travel.
    h2 = (r * sin(theta)) ** 2
    return 2 * r * sin(theta / 2) ** 2 + h2 / (length + sqrt(length ** 2 - h2))


def evaluate(p, phases):
    r, length = p["crank"], p["rod"]
    if length - r <= resolution((r, length)):
        raise ValueError("rod must be longer than crank, away from toggle")
    angles = tuple(radians(q % 360) for q in phases)
    solved = tuple(_bisect(r, length, t) for t in angles)
    biased = tuple(x + p["bias"] for x in solved)
    reference = tuple(_reference(r, length, t) for t in angles)
    errors, metric = worst_error(biased, reference, phases,
                               "mm", "max_abs_error", "最大绝对误差")
    return Analysis(
        "曲柄滑块", "从外止点向内计位移。逐相位二分求解杆长约束，再将给定偏差加至数值解，"
        "与解析位移逐点比较。仅校核采样点。",
        {"solved_mm": solved, "observed_mm": biased, "reference_mm": reference,
         "abs_error_mm": errors},
        (metric,), "abs_error_mm", "绝对误差 / mm",
    )


def validate_limits(p):
    if p["tolerance"] < 0:
        raise ValueError("negative tolerance")


SLIDER_CRANK = Mechanism(
    {"crank": "mm", "rod": "mm", "bias": "mm"}, evaluate,
    {"max_abs_error": Criterion("tolerance", "mm", "<=")},
    "曲柄滑块。连杆须长于曲柄，bias 是可选恒定位移偏差。tolerance 不得为负。",
    validate_limits, (("bias", 0.0),),
)
