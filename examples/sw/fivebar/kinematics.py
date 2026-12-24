"""Position and velocity of a planar, two-input five-bar linkage. No CAD needed."""
import argparse
import json
import math
from pathlib import Path
import sys

DEFAULT = dict(left=[-60., 0.], right=[60., 0.], a=40., b=40., c=100., d=100.)
INITIAL = (30.,150.)
# Normalized angular margin, independent of the mechanism scale.
SIN_EPS = 1e-7
POSITION_MM = 1e-5


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(v):
    require(type(v) in (int, float) and abs(v) <= 1e7 and math.isfinite(v), "invalid number")
    return float(v)


def point(p):
    require(isinstance(p, (list,tuple)) and len(p) == 2, "expected an XY pair")
    return tuple(map(number, p))


def parameters(g):
    require(isinstance(g, dict) and set(g) == set(DEFAULT), "expected left, right, a, b, c, d")
    left, right = point(g["left"]), point(g["right"])
    require(math.dist(left, right) > POSITION_MM, "coincident ground pivots")
    lengths = [number(g[k]) for k in "abcd"]
    require(all(.01 <= n <= 1e5 for n in lengths), "length outside [0.01, 100000] mm")
    return left, right, *lengths


def sub(p, q):
    return p[0]-q[0], p[1]-q[1]


def cross(u, v):
    return u[0]*v[1] - u[1]*v[0]


def advance(p, angle, length):
    angle = math.radians(number(angle))
    return p[0]+length*math.cos(angle), p[1]+length*math.sin(angle)


def heading(v):
    return math.degrees(math.atan2(v[1], v[0]))


def solve(a_deg, b_deg, geometry=None, *, branch="upper", tip=None):
    """Ground pivots L/R, elbows B/D and common tip P. Angles are absolute CCW."""
    left, right, a, b, c, d = parameters(DEFAULT if geometry is None else geometry)
    require(branch in ("upper","lower"), "unknown intersection branch")
    B, D = advance(left, a_deg, a), advance(right, b_deg, b)
    dx, dy = sub(D, B)
    distance = math.hypot(dx, dy)
    tol = max(c,d) * 1e-12
    require(abs(c-d)-tol <= distance <= c+d+tol, "unreachable: coupler circles do not meet")
    require(distance > tol, "singular: coincident coupler centres")
    t = (distance + (c-d)*(c+d)/distance)/2
    # Heron's product avoids subtracting nearly equal squared lengths.
    product = ((c+d)-distance)*((c+d)+distance)*(distance-(c-d))*(distance+(c-d))
    h = math.sqrt(max(0.,product))/(2*distance)
    require(h*distance > SIN_EPS*c*d, "parallel singularity: couplers are collinear")
    if branch == "lower":
        h = -h
    P = B[0] + (dx*t-dy*h)/distance, B[1] + (dy*t+dx*h)/distance
    u, v = sub(P,B), sub(P,D)
    det = cross(u,v)
    e, f = cross(sub(B,left),u), cross(sub(D,right),v)
    sine = (e/(a*c), f/(b*d))
    require(min(map(abs, sine)) > SIN_EPS, "serial singularity: crank and coupler are collinear")
    # [u^T; v^T] @ dP = diag(e, f) @ [dalpha, dbeta]. Angles here are radians.
    jac = [[v[1]*e/det, -u[1]*f/det], [-v[0]*e/det, u[0]*f/det]]
    error = max(abs(math.dist(B,P)-c), abs(math.dist(D,P)-d))
    require(error < POSITION_MM, "inaccurate circle intersection")
    if tip is not None:
        require(math.dist(point(tip),P) <= POSITION_MM, "constraint conflict: imposed tip disagrees with inputs")
    return dict(left_elbow=B, right_elbow=D, tip=P, branch=branch, input_deg=(a_deg,b_deg),
                link_deg=(heading(u),heading(v)), parallel_sine=det/(c*d), serial_sines=sine,
                jacobian_mm_per_rad=jac, determinant_mm2_per_rad2=e*f/det, rank=2,
                max_residual_mm=error)


def reject_examples():
    """Use the default dimensions to exercise three independent failures."""
    theta = math.degrees(math.acos(60/140))
    trials = [("parallel",180.,0.,None), ("serial",theta,180-theta,None),
              ("constraint conflict",*INITIAL,[0.,0.])]
    reasons = {}
    for label, a, b, tip in trials:
        try:
            solve(a,b,tip=tip)
        except ValueError as exc:
            require(str(exc).startswith(label), "unexpected rejection")
            reasons[label] = str(exc)
        else:
            raise ValueError("expected rejection of " + label)
    return reasons


def unique(items):
    data = dict(items)
    require(len(items) == len(data), "duplicate JSON key")
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--angles", type=float, nargs=2, metavar=("ALPHA","BETA"), default=INITIAL)
    p.add_argument("--geometry", type=Path, help="JSON object with left, right, a, b, c, d in mm")
    p.add_argument("--branch", choices=("upper","lower"), default="upper")
    p.add_argument("--tip", type=float, nargs=2, metavar=("X","Y"), help="additional output constraint in mm")
    args = p.parse_args()
    try:
        g = DEFAULT if args.geometry is None else json.loads(
            args.geometry.read_text(encoding="utf-8-sig"),object_pairs_hook=unique)
        require(isinstance(g,dict), "geometry must be an object")
        result = solve(*args.angles, geometry=g, branch=args.branch, tip=args.tip)
        print(json.dumps(dict(status="SOLVED", geometry=g, cad_verified=False, **result),
                         allow_nan=False, indent=2))
    except (OSError, ValueError, OverflowError) as exc:
        print(json.dumps(dict(status="REJECTED", reason=str(exc), cad_verified=False)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
