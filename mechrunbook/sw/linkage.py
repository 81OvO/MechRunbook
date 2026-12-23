"""Plan one planar linkage and evaluate arbitrary crank angles. No CAD dependencies."""
from math import asin, atan2, cos, degrees, dist, hypot, radians, remainder, sin, sqrt

from ..api import digest
from ..mechanisms.common import resolution
from ..units import finite, normalize
from .validation import fields, identifier, require


_LENGTHS = {"slider_crank": ("crank", "rod"),
            "four_bar": ("ground", "crank", "coupler", "rocker")}


def _joint(name, first, second, x1=0, x2=0):
    guide = name == "Guide"
    return dict(name=name, kind="prismatic" if guide else "revolute",
                first=first, second=second, first_mm=[x1, 0], second_mm=[x2, 0],
                axis=[1, 0, 0] if guide else [0, 0, 1])


def _joints(p):
    joints = [dict(name="Ground", kind="fixed", part="Base"),
              _joint("O", "Base", "Crank"), _joint("A", "Crank", "Rod", p["crank"])]
    if "rod" in p:
        joints.extend((_joint("B", "Rod", "Slider", p["rod"]),
                       _joint("Guide", "Base", "Slider")))
    else:
        joints.extend((_joint("B", "Rod", "Rocker", p["coupler"], p["rocker"]),
                       _joint("D", "Base", "Rocker", p["ground"])))
    return joints


def plan(request):
    """Validate full rotation, then specify one fixed base and four planar lower pairs."""
    fields(request, "schema", "name", "mechanism", "parameters", "angle_tol_deg", "length_tol_mm")
    require(type(request["schema"]) is int and request["schema"] == 1, "expected schema 1")
    name = identifier(request["name"])
    require(not name.lower().endswith("_snapshot"), "a linkage needs a movable assembly name")
    key = request["mechanism"]
    require(type(key) is str and key in _LENGTHS, "expected slider_crank or four_bar")
    try:
        p = normalize(request["parameters"], {k: "mm" for k in _LENGTHS[key]})
        angle = finite(request["angle_tol_deg"], "angle_tol_deg")
        length = finite(request["length_tol_mm"], "length_tol_mm")
    except OverflowError as exc:
        raise ValueError("parameter outside numerical range") from exc
    guard = resolution(p.values())
    a = p["crank"]
    require(0 < angle < 90 and 0 < length < a, "tolerances must resolve crank motion")
    if key == "slider_crank":
        require(p["rod"] - a > guard, "rod must exceed crank with clearance from singularity")
    else:
        d, b, c = p["ground"], p["coupler"], p["rocker"]
        # |DA| varies between d-a and d+a. The assembly branch must stay strict.
        require(min(d-a-abs(b-c), b+c-d-a) > guard, "four-bar cannot rotate fully without a toggle")
    spec = dict(schema=1, tool="sw linkage-plan", operation="linkage-plan", status="PLANNED",
                mode="movable", name=name, mechanism=key, dimensions_mm=p, angle_tol_deg=angle,
                length_tol_mm=length, design_dof=1, joints=_joints(p), native_status="NOT_RUN",
                motion_verified=False, engineering_release=False)
    spec["plan_sha256"] = digest(spec)
    return spec


def _verify(spec):
    require(type(spec) is dict and type(spec.get("dimensions_mm")) is dict, "expected a linkage plan")
    params = {k: [v, "mm"] for k, v in spec["dimensions_mm"].items()}
    expected = plan(dict(schema=spec.get("schema"), name=spec.get("name"),
                         mechanism=spec.get("mechanism"), parameters=params,
                         angle_tol_deg=spec.get("angle_tol_deg"),
                         length_tol_mm=spec.get("length_tol_mm")))
    # Rebuild the joints too, so editing a plan and recomputing its hash does
    # not silently substitute a different set of constraints.
    require(spec == expected and digest(spec) == digest(expected), "changed or incomplete linkage plan")
    return expected["dimensions_mm"]


def _triangle(s, b, c):
    """Independent triangle solution using Heron's area and two directed angles."""
    x, y, z = sorted((s, b, c), reverse=True)
    require(z > x-y, "singular closure triangle")
    area4 = sqrt((x+(y+z)) * (z-(x-y)) * (z+(x-y)) * (x+(y-z)))
    # Both angles measured from ray A->D to the member's positive local x axis.
    return atan2(area4, (s-c)*(s+c) + b*b), atan2(area4, (b-s)*(b+s) - c*c)


def sample(spec, phase_deg):
    """Return poses as [x_mm, y_mm, ccw_deg]. Phase is unwrapped in the output."""
    p = _verify(spec)
    try:
        phase = finite(phase_deg, "phase_deg")
    except OverflowError as exc:
        raise ValueError("phase outside numerical range") from exc
    theta = radians(remainder(phase, 360))
    a = p["crank"]
    ax, ay = a*cos(theta), a*sin(theta)
    points = {"O": [0, 0], "A": [ax, ay]}
    bodies = {"Base": [0, 0, 0], "Crank": [0, 0, phase]}
    if "rod" in p:
        b = p["rod"]
        beta = asin(-ay/b)
        bx, by = ax+b*cos(beta), 0.0
        require(bx > ax, "lost right slider branch")
        # Evaluating 1-cos via half angles avoids cancellation near outer dead centre.
        output = 2*a*sin(theta/2)**2 + 2*b*sin(beta/2)**2
        bodies["Slider"] = [bx, 0, 0]
    else:
        d, b, c = p["ground"], p["coupler"], p["rocker"]
        s = hypot(d-ax, ay)
        direction = atan2(-ay, d-ax)
        rod_angle, rocker_angle = _triangle(s, b, c)
        beta = direction + rod_angle
        phi = direction + rocker_angle
        bx, by = d+c*cos(phi), c*sin(phi)
        require(by > 0 and 0 < degrees(phi) < 180, "lost upper linkage branch")
        points["D"] = [d, 0]
        output = degrees(phi)
        bodies["Rocker"] = [d, 0, output]
    points["B"] = [bx, by]
    bodies["Rod"] = [ax, ay, degrees(beta)]
    # B computed from the supported output must also match the free rod tip.
    error = dist((bx, by), (ax+b*cos(beta), ay+b*sin(beta)))
    require(error <= min(spec["length_tol_mm"], 1e-10*max(p.values())),
            "closure residual exceeds numerical or specified tolerance")
    return dict(phase_deg=phase, output=output, points_mm=points, bodies=bodies)
