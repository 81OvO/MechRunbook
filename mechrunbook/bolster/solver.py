"""Small-strain assembly statics, interface force recovery and consistent-mass modes."""

from types import SimpleNamespace

from ..fem3d.contact import Factor
from ..fem3d.solver import _modes
from ..structural.numerics import require
from .mesh import apply_pressure, mesh
from .solid import Assembly


PARTS = ("plate", "left", "right")


def _wrench(x, forces):
    import numpy as np

    return dict(force_N=forces.sum(axis=0).tolist(), moment_N_mm=np.cross(x, forces).sum(axis=0).tolist())


def _interface(x, pair, f, name, d):
    """Positive normal force on plate corresponds to compression."""
    import numpy as np

    pos = x[pair["plate"]]
    area = pair["area"]
    pressure = f[:, 2]/area
    shear = np.linalg.norm(f[:, :2], axis=1)/area
    tension = np.maximum(-f[:, 2], 0.)
    compression = np.maximum(f[:, 2], 0.)
    out = dict(support=name, area_mm2=float(area.sum()),
               force_on_plate_N=f.sum(axis=0).tolist(),
               moment_on_plate_N_mm=np.cross(pos, f).sum(axis=0).tolist(),
               moment_about_patch_center_N_mm=np.cross(pos-pos.mean(axis=0), f).sum(axis=0).tolist(),
               compression_N=float(compression.sum()), tension_N=float(tension.sum()),
               tensile_area_fraction=float(area[pressure < 0].sum()/area.sum()),
               peak_tension_MPa=float(np.max(-pressure, initial=0.)),
               peak_compression_MPa=float(np.max(pressure, initial=0.)),
               peak_shear_MPa=float(shear.max()),
               max_abs_normal_jump_mm=float(abs(d[:, 2]).max()),
               max_tangential_jump_mm=float(np.linalg.norm(d[:, :2], axis=1).max()))
    raw = dict(support=name, plate_nodes=pair["plate"].tolist(), support_nodes=pair["support"].tolist(),
               base_nodes=pair["base"].tolist(), tributary_mm2=area.tolist(),
               force_on_plate_N=f.tolist())
    return out, raw


def _recover(solid, model, forces, u, recovered):
    import numpy as np

    x, cells = solid.x, solid.cells
    internal, body = [], []
    start = 0
    for name, count, exact in zip(PARTS, model["sizes"], model["volume_exact"], strict=True):
        region = slice(start, start+count)
        nodal = np.zeros_like(x)
        np.add.at(nodal, cells[region], recovered["internal"][region])
        internal.append(nodal)
        volume = float(solid.volumes[region].sum())
        vm = recovered["vm"][region]
        i, q = np.unravel_index(np.argmax(vm), vm.shape)
        body.append(dict(name=name, first_element=start, elements=count, volume_mm3=volume,
                         exact_volume_mm3=exact, volume_error_fraction=(volume-exact)/exact,
                         mass_kg=float(solid.mass_kg[region].sum()),
                         energy_N_mm=float(recovered["energy"][region].sum()),
                         peak_MPa=float(vm[i, q]), peak_element=int(start+i), peak_gauss=int(q)))
        start += count

    reactions = np.zeros_like(x)
    interface_info, patches, bases = [], [], []
    applied = [forces.copy(), np.zeros_like(x), np.zeros_like(x)]
    joint_energy = 0.
    for j, pair in enumerate(model["interfaces"], 1):
        p, s, base = pair["plate"], pair["support"], pair["base"]
        d = u[s]-u[p]
        if solid.springs:
            f = solid.springs[j-1][1]*d
            joint_energy += .5*float(np.sum(f*d))
        else:
            # Integrate only the support elements at the tied nodes. The plate
            # receives the opposite wrench. Check its own internal forces below.
            f = -internal[j][s]
        info, raw = _interface(x, pair, f, PARTS[j], d)
        interface_info.append(info)
        patches.append(raw)
        reactions[base] = internal[j][base]
        bases.append(dict(support=PARTS[j], **_wrench(x[base], reactions[base])))
        applied[0][p] += f
        applied[j][s] -= f
        applied[j][base] = reactions[base]

    scale = float(np.linalg.norm(forces, axis=1).sum())
    arm = float(np.linalg.norm(x, axis=1).max())
    worst = 0.
    for part, external, needed in zip(body, applied, internal, strict=True):
        imbalance = _wrench(x, external)
        residual = float(np.linalg.norm(external-needed)/scale)
        worst = max(worst, residual, np.linalg.norm(imbalance["force_N"])/scale,
                    np.linalg.norm(imbalance["moment_N_mm"])/(arm*scale))
        part.update(imbalance=imbalance, nodal_residual=residual)
    balance = _wrench(x, reactions+forces)
    total = float(recovered["energy"].sum()) + joint_energy
    work = float((u*forces).sum())
    require(work > 0, "non-positive pressure work")
    energy_error = abs(work-2*total)/work
    worst = max(worst, np.linalg.norm(balance["force_N"])/scale,
                np.linalg.norm(balance["moment_N_mm"])/(arm*scale), energy_error)
    require(worst <= 1e-7, "body equilibrium or work-energy check failed")
    checks = dict(imbalance=balance, max_relative_residual=float(worst), energy_residual=energy_error,
                  force_displacement_N_mm=work, total_energy_N_mm=total,
                  joint_energy_N_mm=joint_energy)
    return dict(bodies=body, interfaces=interface_info, bases=bases, checks=checks), patches, reactions


def level(request, n):
    import numpy as np

    model = mesh(request, n)
    forces, pressure = apply_pressure(model, request["load"])
    solid = Assembly(model, request["materials"], request["joint"])
    fixed = np.concatenate([p["base"] for p in model["interfaces"]])
    free = np.flatnonzero(np.repeat(~np.isin(np.arange(len(solid.x)), fixed), 3))
    k = solid.k[free][:, free].tocsc()
    factor = Factor(k)
    displacement = np.zeros_like(solid.x)
    displacement.ravel()[free] = factor.solve(forces.ravel()[free])
    recovered = solid.recover(displacement)
    row, patches, reactions = _recover(solid, model, forces, displacement, recovered)

    # Share the same shift-invert, first-eigenvalue lower bound, mass normalization
    # and eigenpair residual checks as fem3d. Bilateral joints never change state.
    system = SimpleNamespace(free=free, solid=solid, open_k=k, open_factor=factor)
    modes = _modes(system, 2)
    band = model["band"]
    local = recovered["vm"][band]
    weights = recovered["weights"][band]
    i, gp = np.unravel_index(local.argmax(), local.shape)
    magnitude = np.linalg.norm(displacement, axis=1)
    values = dict(displacement_mm=float(magnitude.max()),
                  load_displacement_mm=row["checks"]["force_displacement_N_mm"]/request["load"]["down_N"],
                  hole_stress_MPa=float(local[i, gp]),
                  hole_rms_MPa=float(np.sqrt((local**2*weights).sum()/weights.sum())),
                  mode_1_Hz=modes[0]["frequency_Hz"], mode_2_Hz=modes[1]["frequency_Hz"])
    row.update(level=n, nodes=len(solid.x), free_dof=len(free), elements=len(solid.cells),
               polygon_sides=model["sides"], pressure=pressure, values=values,
               mass_kg=float(solid.mass_kg.sum()), min_scaled_pivot=factor.min_pivot,
               min_quality=solid.quality, displacement_node=int(magnitude.argmax()),
               hole_elements=len(band), hole_peak_element=int(band[i]), hole_peak_gauss=int(gp),
               max_displacement_gradient=recovered["max_gradient"],
               modal_residuals=[m["relative_residual"] for m in modes])
    fields = dict(level=n, nodes_mm=solid.x.tolist(), hex8=solid.cells.tolist(),
                  band_elements=band.tolist(), pressure_faces=model["pressure"].tolist(),
                  interfaces=patches, forces_N=forces.tolist(), base_reactions_N=reactions.tolist(),
                  displacements_mm=displacement.tolist(), stress_Gauss_MPa=recovered["sigma"].tolist(),
                  modes=modes, probe_nodes=model["probes"].tolist())
    return row, fields
