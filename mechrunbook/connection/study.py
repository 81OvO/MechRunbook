"""Study contract, convergence checks and conservative status reduction."""

from hashlib import sha256
from math import isclose
from pathlib import Path
import platform

from .. import __version__
from ..bolster.study import validate as validate_bolster
from ..bolster.solver import PARTS
from ..fem3d.study import UNITS, digest
from ..structural.numerics import fields, number, require, vector


BACKEND = "scipy_hex8_preloaded_coulomb"
LIMITATIONS = [
    "Three small-strain isotropic solids with fixed support bases and a polygonal bore.",
    "Compliant coincident-node contact, fixed normals and incremental Coulomb slip. No finite sliding.",
    "Force-controlled simultaneous pretension then locked axial springs on averaged square pads.",
    "No bolt holes, local threads, bearing, shank shear, torque scatter, joint wear or embedment.",
    "Proportional quasistatic cycles. No vibration, inertia, plasticity or thermal response.",
    "Last-block directional fatigue screen only. No proof of shakedown, initiation life or joint strength.",
    "Material, interface stiffness, friction and fatigue data require independent confirmation.",
    "Mesh trends cannot certify singular edge peaks or convergence in load increment size.",
    "No hardware, manufacturing, operational or safety release."
]


def validate(request):
    fields(request, "schema revision units frame geometry materials base joint bolt bolts load "
           "levels cycle fatigue limits", "connection")
    fields(request["load"], "inner_diameter_mm outer_diameter_mm down_N center_of_pressure_mm shear_N", "load")
    load = request["load"].copy()
    shear = vector(load.pop("shear_N"), 2, "shear_N")
    for value in shear:
        number(value, "shear_N", -1e9, 1e9)
    joint = request["joint"]
    fields(joint, "kind normal_N_mm3 shear_N_mm3 friction", "joint")
    require(joint["kind"] == "coulomb", "expected coulomb joint")
    number(joint["friction"], "friction", 0, 2)
    limits = request["limits"]
    fields(limits, "displacement_mm hole_stress_MPa relative_change opening_mm slip_mm minimum_bolt_N damage",
           "limits")
    for k, v in limits.items():
        if k == "relative_change":
            number(v, k, 1e-10, .25)
        elif v is not None:
            number(v, k, 1e-10 if k == "damage" else 0, 1 if k == "damage" else 1e12)
    # Delegate shared geometry, material and load validation. The numerical
    # assembly below uses separate meshes with no bilateral layer.
    validate_bolster(dict(
        {k: request[k] for k in ("schema", "revision", "units", "frame", "geometry", "materials",
                                 "base", "levels")}, load=load,
        joint=dict(kind="elastic", normal_N_mm3=joint["normal_N_mm3"], shear_N_mm3=joint["shear_N_mm3"]),
        limits=dict(displacement_mm=1, hole_stress_MPa=1, minimum_frequency_Hz=1,
                    relative_change=limits["relative_change"])),max_level=7)
    g, config, bolts = request["geometry"], request["bolt"], request["bolts"]
    extra = " head_depth_mm" if type(config) is dict and "head_depth_mm" in config else ""
    fields(config, "E_MPa area_mm2 elastic_MPa anchor_depth_mm pad_mm"+extra, "bolt")
    number(config.get("head_depth_mm", 0.), "head_depth_mm", 0, .999*g["thickness_mm"])
    number(config["E_MPa"], "bolt.E_MPa", 1, 1e7)
    number(config["elastic_MPa"], "bolt.elastic_MPa", 1e-6, config["E_MPa"])
    number(config["anchor_depth_mm"], "anchor_depth_mm", .001, g["support_height_mm"]*.999)
    pad = number(config["pad_mm"], "pad_mm", .001, min(g["support_length_mm"], g["width_mm"]))
    number(config["area_mm2"], "bolt.area_mm2", 1e-5, pad**2)
    require(type(bolts) is list and 1 <= len(bolts) <= 32, "expected one to 32 bolts")
    centers = []
    for bolt in bolts:
        fields(bolt, "xy_mm preload_N", "bolt entry")
        x, y = vector(bolt["xy_mm"], 2, "xy_mm")
        length = g["length_mm"]/2
        require(length-g["support_length_mm"]+pad/2 <= abs(x) <= length-pad/2 and
                abs(y) <= (g["width_mm"]-pad)/2, "bolt pad outside support")
        require(all(max(abs(x-a), abs(y-b)) >= pad for a, b in centers), "overlapping bolt pads")
        centers.append((x, y))
        number(bolt["preload_N"], "preload_N", 0, 1e9)
    require(sum(b["preload_N"] for b in bolts) >= 1e-6, "at least one bolt must be pretensioned")
    cycle = request["cycle"]
    fields(cycle, "increments blocks max_iterations", "cycle")
    for key, maximum in (("increments", 12), ("blocks", 30), ("max_iterations", 80)):
        require(type(cycle[key]) is int and 1 <= cycle[key] <= maximum, f"invalid {key}")
    samples = 1+2*cycle["increments"]*cycle["blocks"]
    require(samples <= 129 and samples*sum(88*n**3 for n in request["levels"]) <= 5600000,
            "cycle exceeds 129 steps or 5600000 element-frames")
    fatigue = request["fatigue"]
    if fatigue is not None:
        fields(fatigue, "repeats plate support bolt", "fatigue")
        require(type(fatigue["repeats"]) is int and 1 <= fatigue["repeats"] <= 10**12, "invalid repeats")
        for key in ("plate", "support", "bolt"):
            data = fatigue[key]
            fields(data, "ultimate_MPa amplitude_at_1e6_MPa slope", key)
            mat = config if key == "bolt" else request["materials"][key]
            number(data["ultimate_MPa"], "ultimate_MPa", mat["elastic_MPa"], mat["E_MPa"])
            number(data["amplitude_at_1e6_MPa"], "amplitude_at_1e6_MPa", 1e-5, data["ultimate_MPa"])
            number(data["slope"], "slope", 1, 12)


def _changes(old, new, limit, *, include_fatigue=True):
    relative = {}
    complete = old["converged"] and new["converged"]
    if complete:
        for key, value in old["values"].items():
            if key == "fatigue_damage" and not include_fatigue:
                continue
            other = new["values"][key]
            if value is None or other is None:
                relative[key] = None
            else:
                relative[key] = abs(other-value)/max(abs(value), abs(other), 1e-12)
        for i, name in enumerate(("left", "right")):
            a, b = ([s["interfaces"][i] for s in row["steps"]] for row in (old, new))
            relative[name+"_open_area"] = max(abs(x["open_area_fraction"]-y["open_area_fraction"])
                                                 for x, y in zip(a, b, strict=True))
            scale = max(abs(s["force_on_plate_N"][2]) for s in a+b) or 1.
            relative[name+"_transfer"] = max(abs(x-y)/scale for p, q in zip(a, b, strict=True)
                                               for x, y in zip(p["force_on_plate_N"], q["force_on_plate_N"]))
        for i in range(len(old["steps"][0]["bolt_N"])):
            a, b = ([s["bolt_N"][i] for s in row["steps"]] for row in (old, new))
            relative[f"bolt_{i}_force"] = max(abs(x-y) for x, y in zip(a, b, strict=True))/(max(a+b) or 1.)
    stable = complete and all(v is not None and v <= limit for v in relative.values())
    return dict(from_level=old["level"], to_level=new["level"], complete=complete,
                relative_changes=relative, stable=stable)


def _assess(row, request, failed, pending):
    prefix = f"level_{row['level']}."
    limits = request["limits"]
    if not row["converged"]:
        pending.append(prefix+row["stop"]["reason"])
    elif not row["closure"]["stable"]:
        pending.append(prefix+"periodic_closure")
    if abs(row["pressure"]["area_error_fraction"]) > min(.02, limits["relative_change"]):
        pending.append(prefix+"pressure_area")
    if any(abs(part["volume_error_fraction"]) > .02 for part in row["parts"]):
        pending.append(prefix+"volume")
    if not row["steps"]:
        return
    vals = row["values"]
    for tag, key in (("displacement_mm", "displacement_mm"), ("hole_stress_MPa", "hole_stress_MPa"),
                     ("max_opening_mm", "opening_mm"), ("max_slip_mm", "slip_mm"),
                     ("min_bolt_N", "minimum_bolt_N")):
        if limits[key] is None:
            continue
        limit = limits[key]
        if (vals[tag] < limit if tag == "min_bolt_N" else vals[tag] > limit):
            failed.append(prefix+key)
        elif isclose(vals[tag], limit, rel_tol=1e-9) and limit:
            pending.append(prefix+key+"_boundary")
    if vals["bolt_stress_MPa"] >= request["bolt"]["elastic_MPa"]:
        failed.append(prefix+"bolt.elastic_limit")
    for i, part in enumerate(PARTS):
        mat = request["materials"]["plate" if i == 0 else "support"]
        if max(s["bodies"][i]["peak_MPa"] for s in row["steps"]) >= mat["elastic_MPa"]:
            failed.append(prefix+part+".elastic_limit")
    if max(s["max_gradient"] for s in row["steps"]) > .05:
        pending.append(prefix+"small_displacement_assumption")
    if max(vals["max_tangential_jump_mm"], vals["max_opening_mm"]) > .01*request["bolt"]["pad_mm"]:
        pending.append(prefix+"small_sliding_assumption")
    life = row["fatigue"]
    if life:
        if life["damage"] is None:
            failed.append(prefix+"fatigue_mean_limit")
        elif life["damage"] >= (limits["damage"] or 1.):
            if row["closure"]["stable"]:
                failed.append(prefix+"damage")
            else:
                pending.append(prefix+"trial_damage")


def _implementation():
    here = Path(__file__).resolve().parent
    sources = [p for folder in (here, here.parent/"bolster", here.parent/"fem3d", here.parent/"structural")
               for p in folder.glob("*.py")]
    return digest({p.relative_to(here.parent).as_posix(): sha256(p.read_bytes()).hexdigest()
                   for p in sources})


def solve(request):
    """Return summaries and fields. No file I/O apart from implementation provenance."""
    from .solver import level

    validate(request)
    try:
        import numpy as np
        import scipy
    except ImportError as exc:
        raise ValueError("connection solve requires NumPy and SciPy") from exc
    rows, data, failed, pending, changes = [], [], [], [], []
    if request["fatigue"] is None:
        pending.append("missing_fatigue")
    pending.extend("missing_limit."+key for key, v in sorted(request["limits"].items()) if v is None)
    if any(mat["nu"] > .45 for mat in request["materials"].values()):
        pending.append("possible_volumetric_locking")
    try:
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            for n in request["levels"]:
                row, field = level(request, n)
                _assess(row, request, failed, pending)
                if rows:
                    changes.append(_changes(rows[-1], row, request["limits"]["relative_change"],
                                            include_fatigue=request["fatigue"] is not None))
                rows.append(row)
                data.append(field)
    except (ArithmeticError, RuntimeError, np.linalg.LinAlgError) as exc:
        raise ValueError(f"failed HEX8 analysis, {exc}") from exc
    if len(changes) < 2 or not all(c["stable"] for c in changes[-2:]):
        pending.append("mesh_convergence")
    return dict(schema=1, version=__version__, revision=request["revision"], solver=BACKEND,
                input_sha256=digest(request), solver_sha256=_implementation(),
                geometry_sha256=digest(request["geometry"]), load_sha256=digest(request["load"]),
                environment=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__),
                status="FAIL" if failed else "UNVERIFIED" if pending else "SOLVED",
                failed=failed, pending=pending, levels=rows, fields=data, convergence=changes,
                units=UNITS.copy(), frame="world", moment_reference_mm=[0, 0, 0],
                joint=request["joint"].copy(), joint_status="UNVERIFIED", fatigue_basis="assumed",
                limitations=LIMITATIONS.copy(), native_status="NOT_RUN", engineering_release=False,
                safety_release=False)
