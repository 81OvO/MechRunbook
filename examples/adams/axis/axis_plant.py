"""Create a reduced screw plant from one reviewed, reopened SW mechanism."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path, PureWindowsPath
import sys


CASES = {"closed": (.001, True), "cut": (.001, False),
         "closedfine": (.0005, True), "cutfine": (.0005, False)}


def require(test, message):
    if not test:
        raise ValueError(message)


def read(path, limit=8 << 20):
    with Path(path).open("rb") as f:
        data = f.read(limit + 1)
    require(0 < len(data) <= limit, "Empty or oversized file")
    return data


def digest(data):
    return sha256(data).hexdigest()


def duplicate_check(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs), "Duplicate JSON key")
    return value


def decode(data):
    def invalid(s):
        raise ValueError(f"Invalid JSON number {s}")
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=duplicate_check, parse_constant=invalid)


def encode(value):
    return (json.dumps(value, allow_nan=False, indent=2, sort_keys=True) + "\n").encode("ascii")


def number(item, name):
    x = item.get(name)
    require(type(x) in (int, float) and math.isfinite(x), f"Missing or invalid {name}")
    return float(x)


def label(item, name):
    s = item.get(name)
    require(isinstance(s, str) and s.strip() and len(s) <= 512, f"Missing or invalid {name}")
    return s


def vector(p, name, minimum):
    v = p.get(name)
    require(isinstance(v, list) and len(v) >= minimum and
            all(type(n) in (int, float) and math.isfinite(n) for n in v), f"Invalid {name}")
    return v


def crosscheck(record, m):
    """Tie the reduction to the native screw pair, joint readbacks and poses."""
    parts = m["parts"]
    mates = m.get("mates")
    require(isinstance(mates, list) and all(isinstance(a, dict) for a in mates),
            "Missing reopened mates")
    screw = [a for a in mates if a.get("type") == 17]
    owners = {p["id"] for p in parts if p["file"].casefold() in ("ballscrew.sldprt", "ballnut.sldprt")}
    require(len(screw) == 1 and screw[0].get("name") == m["pitch_mate"]
            and isinstance(screw[0].get("refs"), list) and len(screw[0]["refs"]) == 2
            and all(isinstance(v, str) for v in screw[0]["refs"])
            and set(screw[0]["refs"]) == owners and len(owners) == 2,
            "Wrong screw pair or lead mate")
    require(any(a.get("type") == 5 for a in mates) and any(a.get("type") == 3 for a in mates),
            "Missing travel or anti-rotation mate")
    rows = record.get(m["assembly"] + "_motion")
    require(isinstance(rows, list) and rows and all(isinstance(a, dict) for a in rows),
            "Missing native Z-axis motion")
    starts = [a for a in rows if a.get("step") == "initial"]
    ends = [a for a in rows if a.get("step") == "rebuilt" and a.get("segment") == 1]
    require(len(starts) == len(ends) == 1, "Need a before and rebuilt pose")
    def measure(a):
        p = vector(a, "input_pose", 16)
        q = vector(a, "output_pose", 16)
        require(abs(math.atan2(q[1], q[0])) < 2e-5, "Nut rotation")
        return math.degrees(math.atan2(p[1], p[0])), q[11]*1000
    a, x = measure(starts[0])
    b, y = measure(ends[0])
    require(abs(b-a-m["angle_deg"]) < 1e-6 and abs(y-x-m["travel_mm"]) < 1e-6,
            "Transforms disagree with the reported angle or travel")
    for part in parts:
        raw = vector(part, "body_properties_si", 9)
        spans = vector(part, "dimensions_mm", 3)
        changed_rotor = (record.get("operation") in ("retrofit", "retrofit-draw", "retrofit-verify")
                         and part["file"].casefold() in ("driverotor.sldprt", "coupling.sldprt"))
        polar = raw[8] + (raw[5]*(raw[0]**2+raw[1]**2) if changed_rotor else 0.)
        require(math.isclose(number(part, "mass_kg"), raw[5], rel_tol=1e-9)
                and math.isclose(number(part, "inertia_kg_m2"), polar, rel_tol=1e-9)
                and math.isclose(number(part, "density_kg_m3") * raw[3], raw[5], rel_tol=1e-8)
                and math.isclose(number(part, "length_mm"), spans[2], rel_tol=1e-9),
                "Body properties, dimensions or units disagree")
        if part["motion"] == "rotary":
            pose = vector(part, "pose", 16)
            limit = part["diameter_mm"]/2000 if changed_rotor else 1e-7
            outer = max(spans[:2]) if changed_rotor else min(spans[:2])
            require(math.hypot(*raw[:2]) < limit and max(abs(pose[9]), abs(pose[10]), abs(pose[8]-1)) < 1e-7
                    and part["diameter_mm"] <= outer + 1e-6,
                    "Expected concentric Z-axis rotating bodies")


def reduce_mechanism(data):
    record = decode(data)
    require(isinstance(record, dict) and isinstance(record.get("mechanism"), dict), "Expected mechanism")
    m = record["mechanism"]
    lead = number(m, "lead_mm_rev")
    theta = number(m, "angle_deg")
    dx = number(m, "travel_mm")
    lo, hi = number(m, "min_mm"), number(m, "max_mm")
    require(.1 <= abs(lead) <= 50 and abs(theta) >= 1 and dx * lead * theta > 0
            and abs(dx - theta * lead / 360) <= min(.002, abs(dx) * .01),
            "Signed SW travel disagrees with angle and pitch")
    require(lo <= min(-5, dx) and hi >= max(4, dx), "Insufficient measured travel")
    require(label(m, "axis") == "Z", "Expected SW Z axis")
    require(PureWindowsPath(label(m, "assembly")).suffix.lower() == ".sldasm", "Expected SW assembly")
    label(m, "pitch_mate")
    parts = m.get("parts")
    require(isinstance(parts, list) and all(isinstance(p, dict) for p in parts), "Expected part instances")
    ids = [label(p, "id").casefold() for p in parts]
    require(len(set(ids)) == len(ids), "Repeated instance")
    motion = {"linear": [], "rotary": [], "fixed": []}
    for p in parts:
        kind = label(p, "motion")
        require(kind in motion, "Unknown part motion")
        filename = PureWindowsPath(label(p, "file"))
        require(filename.suffix.lower() == ".sldprt", "Expected a leaf part")
        motion[kind].append(filename.stem.casefold())
        if kind == "fixed":
            continue
        mass = number(p, "mass_kg")
        require(0 < mass <= 500, "Out of range mass")
        if kind == "rotary":
            radius = number(p, "diameter_mm") / 2000
            length = number(p, "length_mm") / 1000
            inertia = number(p, "inertia_kg_m2")
            require(0 < length < 10 and 0 < radius < 1 and 0 < inertia <= 1.001 * mass * radius**2,
                    "Check SI inertia about the rotation axis and diameter")
    # The example is specific to the axis assembly. Do not silently lose a
    # slider, interchange fixed and moving parts, or double count a subassembly.
    changed = record.get("operation") in ("retrofit", "retrofit-draw", "retrofit-verify")
    if changed:
        require(motion["fixed"].count("drivehousing") == 1 and "servomotor" not in motion["fixed"]
                and len(parts) == 13, "Expected a replaced drive on the original axis")
    require(Counter(motion["linear"]) == Counter(["ballnut", "table", "slider", "slider"])
            and Counter(motion["rotary"]) == Counter(["ballscrew", "driverotor" if changed else "motorshaft", "coupling"]),
            "Wrong moving component inventory")
    crosscheck(record, m)
    mass = math.fsum(p["mass_kg"] for p in parts if p["motion"] == "linear")
    inertia = math.fsum(p["inertia_kg_m2"] for p in parts if p["motion"] == "rotary")
    ratio = lead * .001 / math.tau
    return dict(sw_sha256=digest(data), mechanism=m, linear_kg=mass, rotary_kg_m2=inertia,
                m_per_rad=ratio, equivalent_kg=mass + inertia / ratio**2,
                measured_mm_rev=dx * 360 / theta, adams_axis="Z")


def render(data, case):
    plant = reduce_mechanism(data)
    dt, closed = CASES[case]
    cfg = dict(model="screw_axis", pin=17, pout=0, step_s=dt, steps=round(.9/dt),
               inputs=[dict(id=31, name="ShaftTorque"), dict(id=32, name="Load")],
               outputs=[dict(id=42, name="Travel"), dict(id=43, name="DriveZ"), dict(id=44, name="LoadZ")])
    plant.update(case=case, closed=closed)
    deck = f"""! screw_axis
UNITS/FORCE=NEWTON, MASS=KILOGRAM, LENGTH=METER, TIME=SECOND
! Reduced ideal screw, locked rotation of carriage, SI units
! SW {plant['sw_sha256']}
PART/1, GROUND
PART/2, MASS={plant['equivalent_kg']:.17g}, CM=21, IP=0.01,0.01,0.01
MARKER/11, PART=1, QP=0,0,0
MARKER/12, PART=1, QP=0,0,-2
MARKER/21, PART=2, QP=0,0,0
JOINT/1, TRANSLATIONAL, I=21, J=11
SFORCE/1, TRANS, I=21, J=12, FUNCTION=VARVAL(31)*({1 / plant['m_per_rad']:.17g})
SFORCE/2, TRANS, I=21, J=12, FUNCTION=VARVAL(32)
! adams_view_name='ShaftTorque'
VARIABLE/31, FUNCTION=0
! adams_view_name='Load'
VARIABLE/32, FUNCTION=0
! adams_view_name='Travel'
VARIABLE/42, FUNCTION=DZ(21,11,11)
! adams_view_name='DriveZ'
VARIABLE/43, FUNCTION=SFORCE(1,0,4,0)
! adams_view_name='LoadZ'
VARIABLE/44, FUNCTION=SFORCE(2,0,4,0)
! adams_view_name='Commands'
PINPUT/17, VARIABLES=31,32
! adams_view_name='Sensors'
POUTPUT/23, VARIABLES=42,43,44
REQUEST/1, F2=DZ(21,11,11), F3=SFORCE(1,0,4,0), F4=SFORCE(2,0,4,0)
INTEGRATOR/SI2, GSTIFF, ERROR=1.0E-9, HINIT=1.0E-6, HMAX=5.0E-5
OUTPUT/REQSAVE
END
"""
    return {"plant.json": encode(plant), "config.json": encode(cfg), "model/screw_axis.adm": deck.encode("ascii")}


def prepare(data, folder, case):
    files = render(data, case)
    folder.mkdir()
    (folder / "model").mkdir()
    for name, payload in files.items():
        with (folder / name).open("xb") as stream:
            stream.write(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sw", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        data = read(args.sw)
        plant = reduce_mechanism(data)
        args.output.mkdir()
        for case in CASES:
            prepare(data, args.output / case, case)
        print(json.dumps(dict(status="PREPARED", solver="NOT_RUN", cases=list(CASES),
                              equivalent_kg=plant["equivalent_kg"], sw_sha256=plant["sw_sha256"])))
    except (OSError, ValueError, OverflowError) as exc:
        print("Rejected:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
