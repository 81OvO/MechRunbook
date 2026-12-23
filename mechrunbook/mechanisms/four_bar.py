"""Strict crank-rocker, fixed pivots O=(0,0), D=(d,0), joint B above OD."""

from math import acos, atan2, cos, degrees, hypot, radians, sin, sqrt

from ..model import Analysis, Criterion, Mechanism, Metric
from .common import resolution


def _sample(theta, d, a, b, c):
    # Intersect the two circles around D and the rotating crank pin A.
    vx, vy = a * cos(theta) - d, a * sin(theta)
    s = hypot(vx, vy)
    along = ((c - b) * (c + b) + s * s) / (2 * s)
    height = sqrt((c - along) * (c + along))
    x = (along * vx + height * vy) / s
    y = (along * vy - height * vx) / s
    if y <= 0:
        raise ValueError("lost upper assembly branch")
    return degrees(atan2(y, x))


def _extreme(distance, d, c, folded):
    # At d(phi)/d(theta)=0, OA and AB are collinear. OB is b+a or b-a.
    phi = acos(((distance - d) * (distance + d) - c * c) / (2 * d * c))
    direction = degrees(atan2(c * sin(phi), d + c * cos(phi)))
    return degrees(phi), (direction + (180 if folded else 0)) % 360


def evaluate(p, phases):
    d, a, b, c = (p[name] for name in ("ground", "crank", "coupler", "rocker"))
    guard = resolution((d, a, b, c))
    if min(d - a - abs(b - c), b + c - d - a) <= guard:
        raise ValueError("requires full rotation, fixed upper branch and no toggle")
    values = tuple(_sample(radians(q % 360), d, a, b, c) for q in phases)
    low, q1 = _extreme(b + a, d, c, False)
    high, q2 = _extreme(b - a, d, c, True)
    for angle, phase in ((low, q1), (high, q2)):
        if abs(_sample(radians(phase), d, a, b, c) - angle) > 1e-7:
            raise ValueError("unstable rocker geometry at extremum")
    if min(values) < low - 1e-7 or max(values) > high + 1e-7:
        raise ValueError("sample outside analytic rocker envelope")
    return Analysis(
        "四连杆", "取上方装配支路，摇杆自固定轴正向逆时针计角。曲线由两圆求交得到。"
        "判定采用曲柄与连杆共线时的解析极值，包含采样点之间的峰谷。",
        {"rocker_deg": values},
        (Metric("min_angle", "最小摇杆角", low, "deg", q1),
         Metric("max_angle", "最大摇杆角", high, "deg", q2)),
        "rocker_deg", "摇杆角 / °",
    )


def validate_limits(p):
    if not 0 <= p["min_angle"] <= p["max_angle"] <= 180:
        raise ValueError("expected 0 <= min_angle <= max_angle <= 180 deg")


FOUR_BAR = Mechanism(
    {"ground": "mm", "crank": "mm", "coupler": "mm", "rocker": "mm"}, evaluate,
    {"min_angle": Criterion("min_angle", "deg", ">="),
     "max_angle": Criterion("max_angle", "deg", "<=")},
    "四连杆上支。d,a,b,c 分别为 ground,crank,coupler,rocker。"
    "要求 d-a > |b-c| 且 d+a < b+c，0 ≤ min_angle ≤ max_angle ≤ 180°。",
    validate_limits,
)
