"""Quasistatic preload, proportional loading and unloading on three HEX8 bodies."""

from ..bolster.mesh import apply_pressure, mesh
from ..bolster.solid import Assembly
from ..bolster.solver import PARTS, _wrench
from .law import Condensed
from .life import screen


def _recover(model, solver, solid, u, external, force, recovered):
    """Independent element integration and nodal, body, force and moment checks."""
    import numpy as np

    x = solid.x
    internal = np.zeros_like(x)
    np.add.at(internal, solid.cells, recovered["internal"])
    joint = -(solver.b.T @ force).reshape(-1, 3)
    base = solver.base
    reactions = (internal-external-joint)[base]
    net = external+joint
    net[base] += reactions
    norm = np.linalg.norm
    scale = max(1., norm(joint, axis=1).sum(), norm(external, axis=1).sum())
    arm = norm(x, axis=1).max()
    bodies, bases = [], []
    work = float((net*u).sum())
    energy = float(recovered["energy"].sum())
    work_error = abs(work-2*energy)/max(abs(work), abs(2*energy), 1e-14)
    global_load = external.copy()
    global_load[base] += reactions
    global_error = _wrench(x, global_load)

    def error(entry):
        return max(norm(entry["force_N"]), norm(entry["moment_N_mm"])/arm)/scale

    worst = max(error(global_error), error(_wrench(x, joint)), work_error)
    start = 0
    for name, count in zip(PARTS, model["sizes"], strict=True):
        region = slice(start, start+count)
        nodes = np.unique(solid.cells[region])
        imbalance = _wrench(x[nodes], net[nodes])
        residual = norm((net-internal)[nodes])/scale
        worst = max(worst, residual, error(imbalance))
        vm = recovered["vm"][region]
        e, q = np.unravel_index(vm.argmax(), vm.shape)
        bodies.append(dict(name=name, imbalance=imbalance, nodal_residual=float(residual),
                           peak_MPa=float(vm[e, q]), element=int(start+e), gauss=int(q)))
        start += count
    for ids in np.split(base, 2):
        bases.append(_wrench(x[ids], internal[ids]))
    checks = dict(max_relative_residual=float(worst), imbalance=global_error, joint=_wrench(x, joint),
                  solid_work_N_mm=work, strain_energy_N_mm=energy, energy_residual=work_error)
    return dict(bodies=bodies, bases=bases, checks=checks), reactions


def _contacts(solver, g, memory, force, path):
    """Reset the trial shear offset on separation. No open travel is counted as slip."""
    import numpy as np

    m = 3*solver.count
    gap = g[:m].reshape(-1, 3)
    traction = force[:m].reshape(-1, 3)
    normal = -traction[:, 2]
    closed = normal > 0.
    shear = np.linalg.norm(traction[:, :2], axis=1)
    updated = gap[:, :2]-traction[:, :2]/solver.kt[:, None]
    slip = np.where(closed, np.linalg.norm(updated-memory, axis=1), 0.)
    slip[slip < 1e-14] = 0.
    path = path+slip
    work = float(slip @ shear)
    sides = []
    for i, idx in enumerate(np.split(np.arange(solver.count), 2)):
        area = solver.areas[idx]
        sides.append(dict(support=PARTS[i+1], force_on_plate_N=(-traction[idx].sum(axis=0)).tolist(),
                          closed_nodes=int(closed[idx].sum()), open_nodes=int((~closed[idx]).sum()),
                          slip_nodes=int((slip[idx] > 1e-12).sum()),
                          open_area_fraction=float(area[~closed[idx]].sum()/area.sum()),
                          peak_pressure_MPa=float(np.max(normal[idx]/area)),
                          peak_shear_MPa=float(np.max(shear[idx]/area)),
                          peak_opening_mm=float(gap[idx, 2].max(initial=0.)),
                          peak_compression_mm=float((-gap[idx, 2]).max(initial=0.))))
    vals = dict(max_slip_mm=float(path.max()), max_opening_mm=float(gap[:, 2].max(initial=0.)),
                max_tangential_jump_mm=float(np.linalg.norm(gap[:, :2], axis=1).max()),
                peak_contact_MPa=max(a["peak_pressure_MPa"] for a in sides))
    info = dict(interfaces=sides, friction_work_N_mm=work,
                friction_excess_N=float((shear-solver.mu*normal).max(initial=0.)))
    data = dict(force_on_plate_N=(-traction).tolist(), jump_mm=gap.tolist(),
                shear_offset_mm=updated.tolist(), sliding_increment_mm=slip.tolist())
    return vals, info, data, updated, path


def _stats(steps):
    if not steps:
        return {}
    return {key: float((min if key == "min_bolt_N" else max)(r["values"][key] for r in steps))
            for key in steps[0]["values"]}


def _closure(stresses, tensions, offsets, area):
    """Use the final block, including its start. Check stress and hidden shear state."""
    import numpy as np

    def metric(seq, floor):
        delta = float(np.max(abs(seq[-1]-seq[0])))
        span = max(float(np.max(abs(s-seq[0]))) for s in seq)
        return delta, span, delta/max(span, floor)

    sx, sr, se = metric(stresses, 1e-4)
    tx, tr, te = metric(tensions, area*1e-4)
    ox, orng, oe = metric(offsets, 1e-8)
    return dict(stress_drift_MPa=sx, stress_excursion_MPa=sr, tension_drift_N=tx,
                tension_excursion_N=tr, offset_drift_mm=ox, offset_excursion_mm=orng,
                relative_errors=[se, te, oe], tolerance=.005, stable=max(se, te, oe) <= .005)


def level(request, n):
    import numpy as np

    model = mesh(request, n)
    load = request["load"]
    f, pressure = apply_pressure(model, load)
    f[:, :2] = -f[:, 2, None] * np.asarray(load["shear_N"])[None, :]/load["down_N"]
    solid = Assembly(model, request["materials"], request["joint"])
    system = Condensed(model, solid, request, n, f)
    steps, data = [], []
    areas = request["bolt"]["area_mm2"]
    size = model["sizes"]
    metadata = []
    for i, count in enumerate(size):
        start = sum(size[:i])
        actual = float(solid.volumes[start:start+count].sum())
        exact = model["volume_exact"][i]
        metadata.append(dict(name=PARTS[i], first_element=start, elements=count, volume_mm3=actual,
                             exact_volume_mm3=exact, volume_error_fraction=actual/exact-1))
    row = dict(level=n, nodes=len(solid.x), elements=len(solid.cells), parts=metadata,
               mass_kg=float(solid.mass_kg.sum()), min_quality=solid.quality,
               min_reference_pivot=system.factor.min_pivot, polygon_sides=model["sides"],
               pressure=pressure, applied_peak=_wrench(solid.x, f), steps=steps, converged=False,
               fatigue=None, closure=None, stop=None, block_history=[])
    data_set = dict(level=n, nodes_mm=solid.x.tolist(), hex8=solid.cells.tolist(),
                    band_elements=model["band"].tolist(), pressure_faces=model["pressure"].tolist(),
                    peak_forces_N=f.tolist(), interfaces=[{k: v.tolist() for k, v in pair.items()}
                                                         for pair in model["interfaces"]],
                    bolts=system.bolt_info, steps=data)
    cycle = request["cycle"]
    ninc = cycle["increments"]
    blocks = cycle["blocks"]
    previous = np.zeros(len(system.k))
    memory = np.zeros((system.count, 2))
    stresses, tensions, offsets = [], [], []
    for j in range(1+2*ninc*blocks):
        block = 1+(j-1)//(2*ninc)
        t = j-2*ninc*(block-1) if block else 0
        factor = min(t, 2*ninc-t)/ninc
        solution, trace, reason = system.solve(previous, memory, factor, cycle["max_iterations"])
        if reason:
            row["stop"] = dict(step=j, block=block, fraction=factor, reason=reason, iterations=trace)
            break
        uf, g, force = solution
        u = np.zeros_like(solid.x)
        u.ravel()[system.free] = uf
        recovered = solid.recover(u)
        info, reactions = _recover(model, system, solid, u, factor*f, force, recovered)
        if info["checks"]["max_relative_residual"] > 1e-7:
            row["stop"] = dict(step=j, block=block, fraction=factor, reason="body_equilibrium",
                               iterations=trace, checks=info["checks"])
            break
        if j == 0:
            ref = u
            data_set["locked_extensions_mm"] = system.lock.tolist()
            data_set["effective_free_lengths_mm"] = [
                b["grip_mm"]+e-b["preload_N"]/b["k_N_mm"]
                for b, e in zip(system.bolt_info, system.lock.tolist(), strict=True)]
        if t <= 1:
            path = np.zeros(system.count)
        vals, contact, contact_data, memory, path = _contacts(system, g, memory, force, path)
        tension = force[3*system.count:]
        previous = g
        local = recovered["vm"][model["band"]]
        motion = np.linalg.norm(u, axis=1)
        incremental = np.linalg.norm(u-ref, axis=1)
        vals.update(displacement_mm=float(motion.max()), incremental_mm=float(incremental.max()),
                    hole_stress_MPa=float(local.max()), bolt_stress_MPa=float(tension.max()/areas),
                    min_bolt_N=float(tension.min()), max_bolt_N=float(tension.max()))
        step = dict(step=j, block=block, fraction=factor, values=vals, iterations=trace,
                    displacement_node=int(motion.argmax()), incremental_node=int(incremental.argmax()),
                    applied=_wrench(solid.x, factor*f), max_gradient=recovered["max_gradient"],
                    bolt_N=tension.tolist(), **info, **contact)
        steps.append(step)
        # Store the full displacement history of the first and last blocks.
        # Intermediate blocks keep all interface states and reaction witnesses.
        keep = block <= 1 or j >= 2*ninc*(blocks-1)
        data.append(dict(step=j, fraction=factor, displacements_mm=u.tolist() if keep else None,
                         base_reactions_N=reactions.tolist(), bolt_N=tension.tolist(), **contact_data))
        if j >= 2*ninc*(blocks-1):
            stresses.append(recovered["sigma"])
            tensions.append(tension)
            offsets.append(memory)
        if t == 2*ninc:
            row["block_history"].append(dict(
                block=block,
                stress_drift_MPa=float(np.max(abs(recovered["sigma"]-start_stress))),
                offset_drift_mm=float(np.max(abs(memory-start_memory))),
                tension_drift_N=float(np.max(abs(tension-start_tension))),
                friction_work_N_mm=sum(s["friction_work_N_mm"] for s in steps[-2*ninc:]),
                max_slip_mm=float(path.max())))
        if j == 0 or t == 2*ninc:
            start_stress, start_memory, start_tension = recovered["sigma"], memory, tension
        if block == blocks and t == ninc:
            data_set["peak_step"] = j
            data_set["stress_Gauss_MPa"] = recovered["sigma"].tolist()
    row["values"] = _stats(steps)
    row["values"]["fatigue_damage"] = None
    if row["stop"] is None:
        row["converged"] = True
        row["closure"] = _closure(stresses, tensions, offsets, areas)
        if request["fatigue"] is not None:
            fatigue = screen(stresses, tensions, size, request["fatigue"], areas, row["closure"]["stable"])
            row["fatigue"] = fatigue
            row["values"]["fatigue_damage"] = fatigue["damage"]
    return row, data_set
