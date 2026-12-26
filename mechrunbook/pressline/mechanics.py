"""Force equilibrium and interface checks in the bridge frame."""
from math import hypot, pi, sqrt


def interfaces(spec, audit):
    g = spec["geometry"]
    length, width, thickness = g["bridge_mm"]
    sx, sy, sz = g["support_mm"]
    inner, outer, height = g["ring_mm"]
    pitch, lane = g["pitch_mm"], g["lane_mm"]
    span = g["spacing_mm"]
    seat = sz + thickness
    rotated = g["feed_axis"] == "Y"
    along = width if rotated else length
    edge = min((length - sx - span) / 2, (width - sy) / 2)
    land = (span - sx - g["bore_mm"]) / 2
    overhang = min(g["deck_overhang_mm"], g["deck_width_mm"] / 2 - lane, width / 2,
                   length / 2, pitch - along / 2) - outer / 2
    ram_land = (min(g["ram_mm"][0], outer) - inner) / 2
    if edge < 0 or land < 0:
        audit.add("unsupported_foot", edge_mm=edge, inner_land_mm=land)
    if g["guide_mm"]:
        gx, gy, _ = g["guide_mm"]
        if gx + span > length or gy > width or gx + g["bore_mm"] > span:
            audit.add("unsupported_guide")
    if inner < g["bore_mm"] or overhang < 0:
        audit.add("unsupported_ring", radial_land_mm=(inner - g["bore_mm"]) / 2, edge_mm=overhang)
    if ram_land <= 0:
        audit.add("no_ram_land", radial_land_mm=ram_land)
    if abs(g["deck_z_mm"] - seat) > 1e-8:
        audit.add("deck_step", mismatch_mm=g["deck_z_mm"] - seat)
    if g["opening_mm"] < spec["requirements"]["clearance_mm"]:
        audit.add("insufficient_release")
    if g["jaw_bottom_mm"] + g["jaw_mm"][2] > height:
        audit.add("jaw_above_ring")
    if lane * 2 - outer < spec["requirements"]["clearance_mm"]:
        audit.add("outlets_overlap")

    def local(x, y):
        return [-y, x, seat] if rotated else [x, y, seat]

    return dict(frame="fixture, midpoint between support feet, +Z up", seat_z_mm=seat,
                feed_axis=g["feed_axis"], transport_to_fixture_deg=90 if rotated else 0,
                inlet_mm=local(-pitch, 0), outlets_mm={"OK": local(pitch, lane), "NG": local(pitch, -lane)},
                guide_centers_mm=[[-span / 2, 0, seat], [span / 2, 0, seat]] if g["guide_mm"] else [],
                bearing_centers_mm=[[-span / 2, 0, sz], [span / 2, 0, sz]],
                foot_edge_mm=edge, foot_inner_land_mm=land, deck_edge_mm=overhang, ram_land_mm=ram_land,
                ram_contact_z_mm=seat + height, ring_base_z_mm=seat,
                support_span_mm=span, pressure_axis=[0, 0, -1])


def _annulus(ri, ro, force, eccentricity, capacity, audit, face):
    if ro <= ri:
        return dict(area_mm2=0, pressure_MPa=None, applicable=False)
    area = pi * (ro - ri) * (ro + ri)
    i_area = area * (ro ** 2 + ri ** 2) / 4
    kernel = i_area / (area * ro)
    mean = force / area
    variation = force * eccentricity * ro / i_area
    low, high = mean - variation, mean + variation
    if eccentricity > kernel:
        audit.add("annulus_lift", face=face, eccentricity_mm=eccentricity, kernel_mm=kernel)
    if high > capacity:
        audit.add("bearing_pressure", face=face, actual_MPa=high, limit_MPa=capacity)
    return dict(area_mm2=area, second_moment_mm4=i_area, kernel_mm=kernel,
                pressure_MPa=[low, high], applicable=eccentricity <= kernel)


def load_path(spec, force, audit):
    """Nominal concentric surfaces. An eccentric resultant changes pressure, not the geometry."""
    g = spec["geometry"]
    cap = spec["capacity"]
    x, y = spec["requirements"]["offset_mm"]
    e = hypot(x, y)
    ri, ro = (diam / 2 for diam in g["ring_mm"][:2])
    top = _annulus(ri, min(ro, g["ram_mm"][0] / 2), force, e, cap["contact_MPa"], audit, "top")
    base = _annulus(max(ri, g["bore_mm"] / 2), ro, force, e, cap["contact_MPa"], audit, "base")
    span = g["spacing_mm"]
    sx, sy = g["support_mm"][:2]
    left = force * (0.5 - x / span)
    right = force * (0.5 + x / span)
    guide = force * e
    loads = dict(ram_N=force, frame_N=force, left_N=left, right_N=right, guide_Nmm=guide)
    margins = {name: cap[name] - value for name, value in loads.items()}
    for name, margin in margins.items():
        if margin < 0:
            audit.add("load_capacity", channel=name, demand=loads[name], capacity=cap[name])
    feet = {}
    for leg, reaction in (("left", left), ("right", right)):
        mean = reaction / (sx * sy)
        low, high = sorted(mean * (1 + sign * 6 * abs(y) / sy) for sign in (-1, 1))
        if reaction <= 0 or 6 * abs(y) > sy:
            audit.add("foot_lift", leg=leg, reaction_N=reaction, low_MPa=low)
        if high > cap["foot_MPa"]:
            audit.add("bearing_pressure", face=leg, actual_MPa=high, limit_MPa=cap["foot_MPa"])
        feet[leg] = dict(reaction_N=reaction, pressure_MPa=[low, high], kernel_y_mm=sy / 6)
    return dict(frame="fixture", force_N=force, offset_mm=[x, y], force_vector_N=[0, 0, -force],
                moment_Nmm=[-force * y, force * x, 0], guide_Nmm=guide, margins=margins,
                left_N=left, right_N=right, feet=feet, ring_top_area_mm2=top["area_mm2"],
                ring_base_area_mm2=base["area_mm2"], top=top, base=base,
                reaction_residual_N=left + right - force,
                moment_residual_Nmm=[(left + right) * y - force * y,
                                     (left - right) * span / 2 + force * x, 0],
                path=["ram", "ring", "bridge", ["left", "right"], "base", "frame"],
                model="Applied force only. Simple line supports, linear pressure on fully seated faces.")


def handling(spec, audit):
    cap = spec["capacity"]
    g = spec["geometry"]
    inner, outer, height = g["ring_mm"]
    mass = pi / 4 * (outer - inner) * (outer + inner) * height * 1e-9 * cap["density_kg_m3"]
    drag = mass * 9.80665 * cap["slide_mu"]
    axes = spec["drives"]
    acc = {k: max(axes[k]["accel_mm_s2"], axes[k]["brake_mm_s2"]) for k in ("x", "y")}
    demand = {k: drag + mass * acc[k] / 1000 for k in ("x", "y")}
    # An X slide uses tangential grip. A Y slide redistributes normal preload between jaws.
    grip = 2 * cap["jaw_N"] * cap["grip_mu"]
    peak_normal = cap["jaw_N"] + demand["y"] / 2
    min_normal = cap["jaw_N"] - demand["y"] / 2
    if grip < demand["x"] or min_normal <= 0:
        audit.add("grip_loss", tangential_N=grip, required_x_N=demand["x"], min_normal_N=min_normal)
    if peak_normal > cap["jaw_limit_N"] or max(demand.values()) > cap["carriage_N"]:
        audit.add("handling_capacity", jaw_N=peak_normal, carriage_N=max(demand.values()))
    # A bore of radius r can remove at most a 2 asin(r/R) arc of the
    # payload's outer bearing edge. The remaining convex hull contains
    # the concentric disk of radius sqrt(R^2 - r^2).
    support_radius = sqrt(max(0, outer ** 2 - g["bore_mm"] ** 2)) / 2
    contact_h = g["jaw_bottom_mm"] + g["jaw_mm"][2] / 2
    tip = abs(contact_h - height / 2) * max(acc.values()) / 9806.65 + cap["slide_mu"] * contact_h
    if tip >= support_radius:
        audit.add("tipping_bound", required_mm=tip, available_mm=support_radius)
    return dict(ring_mass_kg=mass, drag_N=drag, required_N=demand, tangential_N=grip,
                normal_range_N=[min_normal, peak_normal], vertical_reaction_from_jaws_N=0,
                support_radius_bound_mm=support_radius, tipping_offset_bound_mm=tip)
