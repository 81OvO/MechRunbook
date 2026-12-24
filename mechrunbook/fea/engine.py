"""Independent beam finite elements and closed-form checks. SI dynamics, N/mm statics."""

from math import hypot, pi, sqrt

from .element import operators


def _fields(obj, name, *fields):
    if type(obj) is not dict or set(obj) != set(fields):
        raise ValueError(f"{name}: expected exactly {', '.join(fields)}")


def _number(obj, key, lo, hi):
    value = obj[key]
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError(f"{key}: expected a number in [{lo}, {hi}]")


def _validate(spec):
    _fields(spec, "request", "schema", "model", "boundary", "length_mm", "width_x_mm",
            "height_y_mm", "material", "tip_force_N", "compression_N", "elements")
    if type(spec["schema"]) is not int or spec["schema"] != 1:
        raise ValueError("schema must be integer 1")
    if spec["model"] != "cantilever_rect_z" or spec["boundary"] != "clamped_z0":
        raise ValueError("expected cantilever_rect_z and clamped_z0")
    n = spec["elements"]
    if type(n) is not int or n % 2 or not 8 <= n <= 64:
        raise ValueError("elements must be an even integer from 8 to 64")
    for key in ("length_mm", "width_x_mm", "height_y_mm"):
        _number(spec, key, 0.01, 1e6)
    mat = spec["material"]
    _fields(mat, "material", "E_MPa", "nu", "density_kg_m3")
    _number(mat, "E_MPa", 0.001, 1e7)
    _number(mat, "density_kg_m3", 0.01, 1e6)
    _number(mat, "nu", -1, 0.5)
    if not -1 < mat["nu"] < 0.5:
        raise ValueError("nu must be strictly between -1 and 0.5")
    tip = spec["tip_force_N"]
    _fields(tip, "tip_force_N", "x", "y")
    for key in ("x", "y"):
        _number(tip, key, -1e12, 1e12)
        if 0 < abs(tip[key]) < 1e-8:
            raise ValueError("nonzero tip force components must be at least 1e-8 N in magnitude")
    if not any(tip.values()):
        raise ValueError("set a nonzero transverse tip_force_N")
    _number(spec, "compression_N", 1e-8, 1e12)


def _static(spec, n, inertia, u, curvature):
    length, e = spec["length_mm"], spec["material"]["E_MPa"]
    fx, fy = (spec["tip_force_N"][k] for k in ("x", "y"))
    # For example, X motion bends about Y. At (+b/2,+h/2), sigma_z = sx + sy.
    ix, iy = inertia["y"], inertia["x"]
    ux, uy = fx*length**3/(e*iy), fy*length**3/(e*ix)
    sx = -fx*length*spec["width_x_mm"]/(2*iy)
    sy = -fy*length*spec["height_y_mm"]/(2*ix)
    for i, c in enumerate(curvature):
        disp, slope = u[2*i:2*i+2]
        yield {
            "node": i, "z_mm": length*i/n, "ux_mm": ux*disp, "uy_mm": uy*disp,
            "dux_dz": ux*slope/length, "duy_dz": uy*slope/length,
            "sigma_pp_MPa": c*(sx+sy), "sigma_pm_MPa": c*(sx-sy),
            "sigma_mp_MPa": c*(sy-sx), "sigma_mm_MPa": -c*(sx+sy),
            "max_abs_stress_MPa": abs(c)*(abs(sx)+abs(sy)),
        }


def _mesh(spec, n, inertia, mass):
    u, curvature, static_residual, modes, buckling = operators(n)
    nodes = list(_static(spec, n, inertia, u, curvature))
    length = spec["length_mm"]
    modal_rows, buckling_rows, stiffness = [], [], {}
    for axis, second_moment in inertia.items():
        # EI/L³ is in N/mm. Multiply by 1000 to obtain N/m before dividing by kg.
        k = spec["material"]["E_MPa"]*second_moment/length**3
        stiffness[axis] = k/u[-2]
        for kind, eigenpairs, rows in (("modal", modes, modal_rows),
                                       ("buckling", buckling, buckling_rows)):
            for order, (eigenvalue, shape, residual, steps) in enumerate(eigenpairs, 1):
                row = dict(axis=axis, order=order, shape=list(shape), iterations=steps,
                           relative_residual=residual)
                if kind == "modal":
                    row["frequency_Hz"] = sqrt(eigenvalue*k*1000/mass)/(2*pi)
                else:
                    row["critical_load_N"] = eigenvalue*k*length
                    row["factor"] = row["critical_load_N"]/spec["compression_N"]
                rows.append(row)
    modal_rows.sort(key=lambda row: (row["frequency_Hz"], row["axis"]))
    buckling_rows.sort(key=lambda row: (row["critical_load_N"], row["axis"]))
    tip = nodes[-1]
    return {
        "elements": n, "nodes": nodes, "modal": modal_rows, "buckling": buckling_rows,
        "static_relative_residual": static_residual,
        "summary": {
            "mass_kg": mass, "tip_x_mm": tip["ux_mm"], "tip_y_mm": tip["uy_mm"],
            "deflection_mm": hypot(tip["ux_mm"], tip["uy_mm"]),
            "max_abs_stress_MPa": max(row["max_abs_stress_MPa"] for row in nodes),
            "stiffness_x_N_mm": stiffness["x"], "stiffness_y_N_mm": stiffness["y"],
            "frequency_Hz": modal_rows[0]["frequency_Hz"],
            "critical_load_N": buckling_rows[0]["critical_load_N"],
            "buckling_factor": buckling_rows[0]["factor"],
        },
    }


def _analytical(spec):
    """Separate SI reference including the closed-form tip and root quantities."""
    b, h, length = (spec[k]/1000 for k in ("width_x_mm", "height_y_mm", "length_mm"))
    mat = spec["material"]
    e, line_mass = mat["E_MPa"]*1e6, mat["density_kg_m3"]*b*h
    fx, fy = (spec["tip_force_N"][k] for k in ("x", "y"))
    values = {"max_abs_stress_MPa": 6*length*(abs(fx)/b + abs(fy)/h)/(b*h*1e6)}
    roots = (1.875104068711961, 4.694091132974174, 7.854757438237612)
    for axis, depth, force in (("x", b, fx), ("y", h, fy)):
        ei = e*b*h*depth**2/12
        values[f"tip_{axis}_mm"] = 1000*force*length**3/(3*ei)
        for order, beta in enumerate(roots, 1):
            values[f"frequency_{axis}{order}_Hz"] = beta**2*sqrt(ei/line_mass)/(2*pi*length**2)
            values[f"critical_{axis}{order}_N"] = ei*((order-0.5)*pi/length)**2
    return values


def _metrics(mesh):
    values = dict(mesh["summary"])
    for row in mesh["modal"]:
        values[f"frequency_{row['axis']}{row['order']}_Hz"] = row["frequency_Hz"]
    for row in mesh["buckling"]:
        values[f"critical_{row['axis']}{row['order']}_N"] = row["critical_load_N"]
    return values


def _checks(coarse, fine, reference):
    a, b = _metrics(coarse), _metrics(fine)
    for name, value in reference.items():
        # Zero analytical tip displacement must be exactly zero on both meshes.
        error = abs(b[name]-value)/abs(value) if value else 0.0
        limit = 1e-8 if name.endswith(("mm", "MPa")) else 0.002
        passed = error <= limit if value else a[name] == b[name] == 0
        yield dict(metric=name, coarse=a[name], fine=b[name], reference=value,
                   relative_change=abs(b[name]-a[name])/abs(value) if value else 0.0,
                   relative_error=error, limit=limit, passed=passed)


def solve(request: dict) -> dict:
    """Compute both meshes without file access. SOLVED covers numerical checks only."""
    _validate(request)
    b, h, length = (request[k] for k in ("width_x_mm", "height_y_mm", "length_mm"))
    inertia = {"x": h*b**3/12, "y": b*h**3/12}  # Indexed by displacement direction.
    mass = b*h*length*request["material"]["density_kg_m3"]*1e-9
    n = request["elements"]
    coarse, fine = (_mesh(request, size, inertia, mass) for size in (n//2, n))
    reference = _analytical(request)
    checks = list(_checks(coarse, fine, reference))
    worst = max(max(mesh["static_relative_residual"],
                    *(r["relative_residual"] for r in mesh["modal"] + mesh["buckling"]))
                for mesh in (coarse, fine))
    residual_limit = 1e-7
    ok = worst <= residual_limit and all(row["passed"] for row in checks)
    summary = fine["summary"]
    warnings = []
    if length < 10*max(b, h):
        warnings.append("short_beam")
    if summary["deflection_mm"] > 0.05*length:
        warnings.append("large_deflection")
    if summary["max_abs_stress_MPa"] > 0.01*request["material"]["E_MPa"]:
        warnings.append("high_nominal_strain")
    if request["compression_N"] >= min(reference["critical_x1_N"], reference["critical_y1_N"],
                                        summary["critical_load_N"]):
        warnings.append("compression_reaches_buckling")
    return {
        "schema": 1, "status": "SOLVED" if ok else "FAIL", "method": "Euler-Bernoulli",
        "section": {"area_mm2": b*h, "Ix_mm4": inertia["y"], "Iy_mm4": inertia["x"]},
        "warnings": warnings, "coarse_elements": n//2, "convergence": checks,
        "max_relative_residual": worst, "residual_limit": residual_limit, **fine,
    }
