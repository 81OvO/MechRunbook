"""Single-stage, unshifted spur gears. No tooth strength or procurement claims."""
from copy import deepcopy
from fractions import Fraction
from itertools import product
from math import cos, pi, radians, sin, sqrt

from ..verification.inputs import rational


def _mesh(module, pinion, wheel, efficiency, axis, bounds, i):
    m = rational(module)
    ratio = Fraction(wheel, pinion)
    center = m*(pinion+wheel)/2
    capacity = rational(axis["motor_Nm"])*ratio*rational(efficiency)
    low, high = map(rational, axis["center_mm"])
    angle = radians(20)
    contact = (sum(sqrt((z+2)**2-(z*cos(angle))**2) for z in (pinion, wheel))
               - (pinion+wheel)*sin(angle))/(2*pi*cos(angle))
    checks = dict(undercut=min(pinion, wheel) >= 2/sin(angle)**2,
                  contact_ratio=contact >= 1, center_mm=low <= center <= high,
                  required_Nm=capacity >= rational(axis["required_Nm"]))
    result = dict(module_mm=module, pinion=pinion, wheel=wheel, ratio=float(ratio),
                  center_mm=float(center), wheel_tip_mm=float(m*(wheel+2)),
                  pinion_tip_mm=float(m*(pinion+2)), contact_ratio=contact, available_Nm=float(capacity))
    for metric in ("peak_rpm", "travel_deg"):
        key = "motor_rpm" if metric == "peak_rpm" else "motor_travel_deg"
        sample = rational(bounds["sample_"+metric][i])*ratio
        upper = rational(bounds["q_"+metric][i])*ratio
        limit = rational(axis[key])
        checks[key] = True if upper <= limit else (False if sample > limit else None)
        result[key] = float(upper)
        result["sample_"+key] = float(sample)
    failed = [k for k,v in checks.items() if v is False]
    unresolved = [k for k,v in checks.items() if v is None]
    result.update(failed=failed, unresolved=unresolved,
                  status="FAIL" if failed else ("UNVERIFIED" if unresolved else "PASS"))
    return result


def _key(left, right):
    shared = all(left[k] == right[k] for k in ("pinion", "wheel", "module_mm"))
    return (1 if shared else 2, sum(d[k] for d in (left,right) for k in ("pinion","wheel")),
            *(d[k] for d in (left,right) for k in ("module_mm","pinion","wheel")))


def design(spec, row):
    gears = spec["gears"]
    base = rational(row["geometry"]["base_mm"])
    meshes = list(product(gears["module_mm"], gears["pinion"], gears["wheel"]))
    options = [[_mesh(*parts, gears["efficiency"], axis, row["bounds"], i)
                for parts in meshes] for i,axis in enumerate(spec["axes"])]
    row.update(options=options, feasible_pairs=0, unresolved_pairs=0, wheel_conflicts=0)
    # Pinions lie outboard on the line of centers. Require strictly disjoint
    # wheel tip circles across the two trains, including asymmetric choices.
    best, score = None, None
    diameters = [rational(m)*(wheel+2) for m,_,wheel in meshes]
    viable = [[(d,tip) for d,tip in zip(axis,diameters) if d["status"] != "FAIL"] for axis in options]
    for (left,dl),(right,dr) in product(*viable):
        if dl+dr >= 2*base:
            row["wheel_conflicts"] += 1
        elif left["unresolved"] or right["unresolved"]:
            row["unresolved_pairs"] += 1
        else:
            row["feasible_pairs"] += 1
            key = _key(left, right)
            if best is None or key < score:
                best, score = (left, right), key
    if not best:
        if row["unresolved_pairs"]:
            row.update(status="UNVERIFIED", unresolved=["drive_limits"])
        else:
            row.update(status="FAIL", failed=[f"axis_{i}" for i,v in enumerate(viable) if not v]
                       or ["wheel_clearance"])
        return
    row.update(status="PASS", drives=deepcopy(list(best)), distinct_trains=score[0], total_teeth=score[1])
    initial = row["frames"][0]["q_deg"]
    for frame in row["frames"]:
        frame["motor_deg"] = [-d["ratio"]*(q-start) for d,q,start in zip(best,frame["q_deg"],initial)]
        frame["motor_rpm"] = [-d["ratio"]*rpm for d,rpm in zip(best,frame["q_rpm"])]
