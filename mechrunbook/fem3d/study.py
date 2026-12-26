"""Rebuild each mesh and solve every load sample on that mesh."""

from hashlib import sha256
import json
import math
from pathlib import Path
import platform
import re

from .. import __version__
from ..structural import _material
from ..structural.numerics import fields, number, require, vector


BACKEND = "scipy_tet4"
UNITS = dict(length="mm", force="N", stress="MPa", density="kg/m3", time="s")
LIMITATIONS = [
    "One homogeneous, isotropic small-strain elastic solid model in a fixed world pose.",
    "TET4 centroid stresses. Check sharp corners, mesh sensitivity, supports and pressure separately.",
    "Quasi-static load samples only. No body forces, dynamic amplification or interpolation of missing peaks.",
    "Directional elastic links and unilateral compliant gaps only. No sliding, friction or general surface contact.",
    "Unloaded open-contact modes. No prestress, damping, buckling, plasticity or geometric nonlinearity.",
    "Closed-block fatigue screen on discrete projections only. Material data and load origin need independent review.",
    "No hardware, manufacturing, operational or safety release."
]


def encoded(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def digest(data):
    return sha256(encoded(data)).hexdigest()


def _implementation():
    here = Path(__file__).resolve().parent
    files = [*here.glob("*.py"), *(here.parent/"structural").glob("*.py")]
    return digest({p.relative_to(here.parent).as_posix(): sha256(p.read_bytes()).hexdigest()
                   for p in files})


def _validate(request, step_bytes):
    keys = ("schema revision solver units frame geometry material meshes supports connections "
            "interfaces loads modes repeats limits")
    require(type(request) is dict, "expected a study object")
    for name in ("motion_input_sha256", "watch_mm"):
        if name in request:
            keys += " " + name
    fields(request, keys, "fem3d")
    revision = request["revision"]
    require(type(revision) is str and 0 < len(revision) <= 128 and revision.strip() == revision
            and revision.isprintable(), "expected a revision label")
    require(type(request["schema"]) is int and request["schema"] == 1
            and request["solver"] == BACKEND, "invalid schema or unknown solver")
    require(request["units"] == UNITS and request["frame"] == "world",
            "expected mm, N, MPa, kg/m3, s and a fixed world pose")
    geometry = request["geometry"]
    require(type(geometry) is dict, "invalid geometry")
    if geometry.get("kind") == "step":
        require(type(step_bytes) is bytes and 0 < len(step_bytes) <= 64*1024**2 and
                sha256(step_bytes).hexdigest() == geometry.get("sha256"),
                "missing, oversized or stale STEP bytes")
    else:
        require(step_bytes is None, "unexpected STEP file")
    meshes = request["meshes"]
    require(type(meshes) is list and 1 <= len(meshes) <= 6 and
            all(type(m) is dict for m in meshes), "expected 1 to 6 meshes")
    material = request["material"]
    fields(material, "id E_MPa nu density_kg_m3 elastic_MPa ultimate_MPa sn", "material")
    number(material["density_kg_m3"], "density", .01, 1e6)
    _material({k: v for k, v in material.items() if k != "density_kg_m3"})
    modes = request["modes"]
    require(type(modes) is int and 0 <= modes <= 12, "expected 0 to 12 modes")
    limits = request["limits"]
    fields(limits, "displacement_mm stress_MPa minimum_frequency_Hz relative_change", "limits")
    for key, value in limits.items():
        if key == "relative_change":
            number(value, key, 1e-10, .5)
        elif value is not None:
            number(value, key, 1e-12)
    require(modes or limits["minimum_frequency_Hz"] is None,
            "frequency requirement needs at least one mode")
    if "watch_mm" in request:
        watch = request["watch_mm"]
        require(type(watch) is list and len(watch) == 2 and all(
            x < y for x, y in zip(*(vector(row, 3, "watch_mm") for row in watch))),
            "expected opposite ordered corners for watch_mm")
    loads = request["loads"]
    require(type(loads) is list and 0 < len(loads) <= 10000 and
            all(type(r) is dict for r in loads), "invalid load rows")
    if "motion_input_sha256" in request or any("input_sha256" in r for r in loads):
        pin = request.get("motion_input_sha256")
        require(type(pin) is str and re.fullmatch("[a-f0-9]{64}", pin) and
                all(row.get("input_sha256") == pin for row in loads), "motion input binding mismatch")
    repeats = request["repeats"]
    if repeats is not None:
        require(type(repeats) is int and 1 <= repeats <= 10**12 and material["sn"] is not None,
                "repeated block requires a positive integer and S-N data")
        require(len(material["sn"]) <= 512, "S-N table exceeds 512 rows")


def _cycle(loads, times):
    require(len(times) >= 3, "fatigue needs at least three frames")
    def endpoint(t):
        return {(row["body"], row["interface"]): {k: v for k, v in row.items() if k != "time_s"}
                for row in loads if row["time_s"] == t}
    require(endpoint(times[0]) == endpoint(times[-1]), "load history does not close")


def _responses(result, times):
    """Keep the changing branch visible even when an open step governs the envelope."""
    import numpy as np

    rows = []
    fixed = np.array(result["fixed"])
    for step, force, t in zip(result["solution"]["steps"], result["forces_N"], times, strict=True):
        links = step["links"]
        supports = []
        for group in result["mapping"]["connections"]:
            start = group["first_link"]
            indices = range(start, start+group["nodes"])
            # A nodal spring has the same fraction of patch stiffness as tributary area.
            traction = [abs(links[i]["axial_N"])*group["k_N_mm"] /
                        (result["links"][i]["k_N_mm"]*group["area_mm2"]) for i in indices]
            supports.append(dict(active_nodes=sum(links[i]["active"] for i in indices),
                                 axial_N=math.fsum(links[i]["axial_N"] for i in indices),
                                 peak_axial_traction_MPa=max(traction)))
        forces = np.array(force)
        reaction = np.array(step["reactions_N"])
        rows.append(dict(time_s=t, displacement_mm=step["peak_displacement_mm"],
                         stress_MPa=step["peak_von_mises_MPa"], connections=supports,
                         force_N=forces.sum(axis=0).tolist(), reaction_N=reaction.sum(axis=0).tolist(),
                         direct_support_fraction=float(np.linalg.norm(forces[fixed]) /
                                                       (np.linalg.norm(forces) or 1.)),
                         residuals={k: step[k+"_residual"] for k in ("free", "force", "moment", "energy")}))
    return rows


def _level_summary(request, nodes, tets, result, fatigue):
    import numpy as np

    solved, mesh_info = result["solution"], result["mesh"]
    times = result["mapping"]["time_s"]
    frames = _responses(result, times)
    steps = solved["steps"]
    values = np.array([s["von_mises_MPa"] for s in steps])
    step, elem = (int(i) for i in np.unravel_index(values.argmax(), values.shape))
    disps = np.array([s["peak_displacement_mm"] for s in steps])
    worst = int(disps.argmax())
    centers = nodes[tets].mean(axis=1)
    peaks = dict(displacement_mm=float(disps[worst]), stress_MPa=float(values[step, elem]))
    for i in range(len(request["connections"])):
        peaks[f"connection_{i}_traction_MPa"] = max(
            f["connections"][i]["peak_axial_traction_MPa"] for f in frames)
    location = dict(stress_element=elem, stress_time_s=times[step], centroid_mm=centers[elem].tolist(),
                    displacement_node=steps[worst]["peak_node"], displacement_time_s=times[worst])
    watched = None
    if "watch_mm" in request:
        lo, hi = request["watch_mm"]
        subset = np.where(((centers >= lo) & (centers <= hi)).all(axis=1))[0]
        require(len(subset), "no element centroids in watch_mm")
        i, j = np.unravel_index(values[:, subset].argmax(), (len(steps), len(subset)))
        n = int(subset[j])
        peaks["local_stress_MPa"] = float(values[i, n])
        watched = dict(elements=len(subset), element=n, time_s=times[i], centroid_mm=centers[n].tolist())
    frequencies = [mode["frequency_Hz"] for mode in solved["modes"]]
    for i, f in enumerate(frequencies, 1):
        peaks[f"mode_{i}_Hz"] = f
    if fatigue is not None:
        for method in ("goodman", "max_mean"):
            for bound in ("lower", "upper"):
                peaks[f"{method}_{bound}"] = fatigue[method][bound]
    areas = {}
    for name in ("supports", "interfaces", "connections"):
        for i, patch in enumerate(result["mapping"][name]):
            areas[f"{name}_{i}"] = patch["area_mm2"]
            if patch.get("other") is not None:
                areas[f"{name}_{i}_other"] = patch["other"]["area_mm2"]
    return dict(nodes=len(nodes), elements=len(tets), mass_kg=solved["mass_kg"], patch_areas_mm2=areas,
                volume_mm3=solved["volume_mm3"], min_mean_ratio=solved["min_mean_ratio"],
                volume_error_fraction=mesh_info.get("volume_error_fraction"), frames=frames,
                refinement=mesh_info["refinement"], gmsh_version=mesh_info.get("gmsh_version"),
                step_length_unit_mm=mesh_info.get("step_length_unit_mm"),
                values=peaks, location=location, watch=watched, frequencies_Hz=frequencies,
                max_displacement_gradient=max(s["max_displacement_gradient"] for s in steps),
                fatigue=fatigue)


def _change(x, y):
    if x is None or y is None:
        return None
    return abs(x-y)/max(abs(x), abs(y)) if x or y else 0.


def _refines(a, b):
    """A larger count alone can hide coarsening along a critical direction."""
    if "divisions" in a and any(i > j for i, j in zip(a["divisions"], b["divisions"])):
        return False
    if "size_mm" in a and b["size_mm"] > a["size_mm"]:
        return False
    if "refine" not in a:
        return True
    old, new = a["refine"], b.get("refine", {})
    if "axis" in old:
        return (old["axis"] == new.get("axis") and old["range_mm"] == new.get("range_mm")
                and old["factor"] <= new.get("factor", 0))
    return (old["center_mm"] == new.get("center_mm") and old["radius_mm"] == new.get("radius_mm")
            and old["size_mm"] >= new.get("size_mm", math.inf))


def _screen(request, rows):
    failures, pending, changes = [], [], []
    limits = request["limits"]
    for i, (coarse, fine) in enumerate(zip(rows, rows[1:]), 1):
        require(fine["elements"] > coarse["elements"], "mesh element counts must increase")
        require(_refines(request["meshes"][i-1], request["meshes"][i]),
                "mesh coarsened or changed the refinement region")
        local_growth = fine["watch"] is None or fine["watch"]["elements"] > coarse["watch"]["elements"]
        deltas = {k: _change(x, fine["values"][k]) for k, x in coarse["values"].items()}
        area_changes = {k: _change(x, fine["patch_areas_mm2"][k])
                        for k, x in coarse["patch_areas_mm2"].items()}
        histories = {}
        for key in ("displacement_mm", "stress_MPa"):
            scale = max(coarse["values"][key], fine["values"][key]) or 1.
            histories[key] = max(abs(a[key]-b[key])/scale
                                 for a, b in zip(coarse["frames"], fine["frames"], strict=True))
        for j in range(len(request["connections"])):
            for key in ("axial_N", "peak_axial_traction_MPa"):
                x, y = ([r["connections"][j][key] for r in mesh["frames"]] for mesh in (coarse, fine))
                scale = max(map(abs, x+y)) or 1.
                histories[f"connection_{j}_{key}"] = max(abs(a-b)/scale for a, b in zip(x, y))
        stable = (local_growth and max(area_changes.values()) <= min(.02, limits["relative_change"])
                  and all(v is not None and v <= limits["relative_change"]
                          for v in (*deltas.values(), *histories.values())))
        changes.append(dict(level=i, relative_changes=deltas, history_changes=histories,
                            area_changes=area_changes, local_growth=local_growth, stable=stable))
    if len(changes) < 2 or not all(r["stable"] for r in changes[-2:]):
        pending.append("mesh_convergence")
    if request["material"]["nu"] > .45:
        pending.append("possible_volumetric_locking")
    for i, row in enumerate(rows):
        if any(f["direct_support_fraction"] >= 1-1e-12 for f in row["frames"]):
            pending.append(f"level_{i}.load_bypasses_solid")
        if row["max_displacement_gradient"] > .05:
            pending.append(f"level_{i}.small_displacement_assumption")
        error = row["volume_error_fraction"]
        if error is not None and abs(error) > .02:
            pending.append(f"level_{i}.geometry_volume")
        vals = row["values"]
        if vals["stress_MPa"] >= request["material"]["elastic_MPa"]:
            failures.append(f"level_{i}.elastic_limit")
        elif math.isclose(vals["stress_MPa"], request["material"]["elastic_MPa"], rel_tol=1e-10):
            pending.append(f"level_{i}.elastic_boundary")
        for key in ("displacement_mm", "stress_MPa"):
            if limits[key] is not None and vals[key] > limits[key]:
                failures.append(f"level_{i}.{key}")
        if request["modes"] and limits["minimum_frequency_Hz"] is not None:
            if vals["mode_1_Hz"] < limits["minimum_frequency_Hz"]:
                failures.append(f"level_{i}.minimum_frequency_Hz")
        if row["fatigue"] is not None:
            for method in ("goodman", "max_mean"):
                if vals[method+"_lower"] >= 1:
                    failures.append(f"level_{i}.{method}")
                elif vals[method+"_upper"] is None or vals[method+"_upper"] >= 1-1e-10:
                    pending.append(f"level_{i}.{method}")
    for key in ("displacement_mm", "stress_MPa", "minimum_frequency_Hz"):
        if limits[key] is None and (key != "minimum_frequency_Hz" or request["modes"]):
            pending.append("missing_limit."+key)
    return dict(status="FAIL" if failures else "UNVERIFIED" if pending else "SOLVED",
                failed=failures, pending=pending, convergence=changes)


def solve(request, *, step_bytes=None):
    """Return summary and all mesh/step fields. The caller owns any file access."""
    try:
        return _solve(request, step_bytes)
    except ImportError as exc:
        raise ValueError("fem3d requires NumPy and SciPy, plus Gmsh for CAD meshes") from exc
    except (RecursionError, TypeError, AttributeError, KeyError, IndexError, ArithmeticError) as exc:
        raise ValueError(f"invalid study or numerical data: {exc}") from exc


def _solve(request, step_bytes):
    from . import mesh, mapping, solver, life
    import numpy as np
    import scipy

    input_sha = digest(request)
    _validate(request, step_bytes)
    summaries, results = [], []
    samples = node_samples = link_samples = 0
    for specification in request["meshes"]:
        nodes, tets, info = mesh.generate(request["geometry"], specification, step_bytes)
        fixed, links, forces, mapping_info = mapping.map_model(
            nodes, tets, request["supports"], request["connections"], request["interfaces"], request["loads"])
        times = mapping_info["time_s"]
        samples += len(tets)*len(times)
        node_samples += len(nodes)*len(times)
        link_samples += len(links)*len(times)
        require(samples <= 300000, "study exceeds 300000 element-frames")
        require(max(node_samples, link_samples) <= 1000000, "study exceeds node or link history budget")
        if request["repeats"] is not None:
            _cycle(request["loads"], times)
        solved = solver.solve(nodes, tets, request["material"], fixed, links, forces, request["modes"])
        require(math.isclose(solved["volume_mm3"], info["volume_mm3"], rel_tol=1e-9),
                "inconsistent mesh and solver volumes")
        fatigue = None
        if request["repeats"] is not None:
            fatigue = life.evaluate(solved["steps"], request["material"], request["repeats"])
        results.append(dict(mesh=info, nodes_mm=nodes.tolist(), tets=tets.tolist(), fixed=fixed.tolist(),
                            links=links, mapping=mapping_info, forces_N=forces.tolist(), solution=solved))
        summaries.append(_level_summary(request, nodes, tets, results[-1], fatigue))
    summary = _screen(request, summaries)
    summary.update(schema=1, version=__version__, revision=request["revision"], solver=BACKEND,
                   geometry_properties=results[-1]["mesh"]["geometry_properties"],
                   solver_sha256=_implementation(), input_sha256=input_sha,
                   geometry_sha256=digest(request["geometry"]), loads_sha256=digest(request["loads"]),
                   motion_input_sha256=request.get("motion_input_sha256"), levels=summaries,
                   environment=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__),
                   native_status="NOT_RUN", engineering_release=False, safety_release=False,
                   limitations=LIMITATIONS.copy())
    return dict(**summary, fields=results)
