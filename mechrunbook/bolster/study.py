"""Physical input contract and mesh-by-mesh assessment for a perforated bolster."""

from hashlib import sha256
from math import hypot
from pathlib import Path
import platform

from .. import __version__
from ..fem3d.study import UNITS, digest
from ..structural.numerics import fields, number, require, vector


BACKEND = "scipy_hex8_bolster"
LIMITATIONS = [
    "Three isotropic solids, small strain, fixed bases, static pressure and two unloaded modes.",
    "Bilateral ties or a massless bilateral spring layer. No opening, friction, fastening or preload model.",
    "Tensile transfer needs a physical load path. A compression-only seat cannot supply it.",
    "Polygonal bore and pressure patch. Full integration may stiffen thin or nearly incompressible solids.",
    "Gauss samples and tributary nodal tractions cannot bound singular edge stresses or joint strength.",
    "No plasticity, stability, thermal, fatigue, impact, hardware or safety qualification."
]


def validate(request, *, max_level=5):
    fields(request, "schema revision units frame geometry materials base joint load levels limits", "bolster")
    require(type(request["schema"]) is int and request["schema"] == 1, "expected schema 1")
    revision = request["revision"]
    require(type(revision) is str and 0 < len(revision) <= 128 and revision.strip() == revision
            and revision.isprintable(), "invalid revision")
    require(request["units"] == UNITS and request["frame"] == "world", "expected mm, N, MPa, kg/m3, s in world")
    require(request["base"] == "clamped", "both support bases must be clamped")
    levels = request["levels"]
    require(type(levels) is list and 1 <= len(levels) <= 5 and
            all(type(n) is int and 1 <= n <= max_level for n in levels) and levels == sorted(set(levels)),
            f"expected increasing levels in 1..{max_level}")
    g, p = request["geometry"], request["load"]
    fields(g, "length_mm width_mm thickness_mm hole_diameter_mm support_length_mm support_height_mm", "geometry")
    for name, value in g.items():
        number(value, name, .01, 1e4)
    fields(p, "inner_diameter_mm outer_diameter_mm down_N center_of_pressure_mm", "load")
    number(p["down_N"], "down_N", 1e-6, 1e9)
    d1 = number(p["inner_diameter_mm"], "inner_diameter_mm", .01, 1e4)
    d2 = number(p["outer_diameter_mm"], "outer_diameter_mm", .01, 1e4)
    length = g["length_mm"]-2*g["support_length_mm"]
    require(g["hole_diameter_mm"] < d1 < d2 < min(length, g["width_mm"]),
            "pressure annulus must clear bore, sides and supports")
    offset = vector(p["center_of_pressure_mm"], 2, "center_of_pressure_mm")
    require(8*d2*hypot(*offset) < d1*d1+d2*d2,
            "affine pressure would reach zero or tension on the exact annulus")
    fields(request["materials"], "plate support", "materials")
    for key, mat in request["materials"].items():
        fields(mat, "E_MPa nu density_kg_m3 elastic_MPa", key)
        number(mat["E_MPa"], "E_MPa", 1, 1e7)
        number(mat["nu"], "nu", -.9, .49)
        number(mat["density_kg_m3"], "density_kg_m3", .01, 1e6)
        number(mat["elastic_MPa"], "elastic_MPa", 1e-6, mat["E_MPa"])
    joint = request["joint"]
    require(type(joint) is dict and joint.get("kind") in ("tied", "elastic"), "expected tied or elastic joint")
    if joint["kind"] == "tied":
        fields(joint, "kind", "tied joint")
    else:
        fields(joint, "kind normal_N_mm3 shear_N_mm3", "elastic joint")
        for key in ("normal_N_mm3", "shear_N_mm3"):
            number(joint[key], key, 1e-4, 1e9)
    limits = request["limits"]
    fields(limits, "displacement_mm hole_stress_MPa minimum_frequency_Hz relative_change", "limits")
    for key, value in limits.items():
        number(value, key, 1e-10, .25 if key == "relative_change" else 1e12)


def _changes(previous, current, old, new, limit, force):
    import numpy as np

    # Compare modal shapes at the same 32 physical landmarks on the top face.
    def sample(level):
        return np.array([np.array(m["shape"])[level["probe_nodes"]].ravel() for m in level["modes"]])

    a, b = sample(old), sample(new)
    mac = (a @ b.T)**2/np.outer((a*a).sum(axis=1), (b*b).sum(axis=1))
    relative = {}
    for key, value in previous["values"].items():
        other = current["values"][key]
        relative[key] = abs(other-value)/(max(abs(other), abs(value)) or 1.)
    for x, y in zip(previous["interfaces"], current["interfaces"], strict=True):
        side = x["support"]
        relative[side+"_tension_N"] = abs(y["tension_N"]-x["tension_N"])/max(
            x["tension_N"], y["tension_N"], force/2)
        relative[side+"_transfer_N"] = (
            hypot(*(i-j for i, j in zip(x["force_on_plate_N"], y["force_on_plate_N"])))/(force/2))
    stable = (max(relative.values()) <= limit and float(mac.diagonal().min()) >= .9
              and abs(current["pressure"]["area_error_fraction"]) <= min(.02, limit))
    return dict(from_level=previous["level"], to_level=current["level"],
                relative_changes=relative, probe_MAC=mac.tolist(), stable=stable)


def _implementation():
    here = Path(__file__).resolve().parent
    paths = [*here.glob("*.py"), *(here.parent/"fem3d").glob("*.py"), here.parent/"structural"/"numerics.py"]
    return digest({p.relative_to(here.parent).as_posix(): sha256(p.read_bytes()).hexdigest() for p in paths})


def solve(request):
    """Solve all specified levels. Return JSON-compatible summaries and recoverable fields."""
    from .solver import level

    validate(request)
    try:
        import numpy as np
        import scipy
    except ImportError as exc:
        raise ValueError("bolster solve requires NumPy and SciPy") from exc
    rows, data, changes, failed, pending = [], [], [], [], []
    limits = request["limits"]
    force = request["load"]["down_N"]
    if any(m["nu"] > .45 for m in request["materials"].values()):
        pending.append("possible_volumetric_locking")
    try:
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            for n in request["levels"]:
                row, field = level(request, n)
                if rows:
                    changes.append(_changes(rows[-1], row, data[-1], field, limits["relative_change"], force))
                rows.append(row)
                data.append(field)
                vals = row["values"]
                for key in ("displacement_mm", "hole_stress_MPa"):
                    if vals[key] > limits[key]:
                        failed.append(f"level_{n}.{key}")
                if vals["mode_1_Hz"] < limits["minimum_frequency_Hz"]:
                    failed.append(f"level_{n}.minimum_frequency_Hz")
                for part in row["bodies"]:
                    key = "plate" if part["name"] == "plate" else "support"
                    if part["peak_MPa"] >= request["materials"][key]["elastic_MPa"]:
                        failed.append(f"level_{n}.{part['name']}.elastic_limit")
                    if abs(part["volume_error_fraction"]) > .02:
                        pending.append(f"level_{n}.{part['name']}.volume")
                if row["max_displacement_gradient"] > .05:
                    pending.append(f"level_{n}.small_displacement_assumption")
    except (ArithmeticError, RuntimeError, np.linalg.LinAlgError) as exc:
        raise ValueError(f"failed HEX8 analysis, {exc}") from exc
    if len(changes) < 2 or not all(c["stable"] for c in changes[-2:]):
        pending.append("mesh_convergence")
    tension = any(p["tension_N"] > 1e-8*force for row in rows for p in row["interfaces"])
    return dict(schema=1, version=__version__, revision=request["revision"], solver=BACKEND,
                input_sha256=digest(request), solver_sha256=_implementation(),
                geometry_sha256=digest(request["geometry"]), load_sha256=digest(request["load"]),
                environment=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__),
                status="FAIL" if failed else "UNVERIFIED" if pending else "SOLVED",
                failed=failed, pending=pending, levels=rows, fields=data, convergence=changes,
                units=UNITS.copy(), frame="world", moment_reference_mm=[0, 0, 0],
                joint=request["joint"].copy(), joint_status="UNVERIFIED", tensile_transfer_required=tension,
                modes="unloaded_bilateral", mass="consistent_N_s2_per_mm", normalization="unit_modal_mass",
                limitations=LIMITATIONS.copy(), native_status="NOT_RUN", engineering_release=False, safety_release=False)
