"""Dimensioned drive components, defined independently of a CAD kernel."""
from copy import deepcopy
from math import acos, atan, cos, degrees, hypot, pi, radians, sin, sqrt, tan

from .. import __version__
from ..api import digest
from ..solid.spec import fields, require

RINGS = ("bearing", "washer", "shim", "seal")
SIZES = {
    **{kind: {"bore_mm", "outer_mm", "width_mm"} for kind in RINGS},
    "key": {"width_mm", "height_mm", "length_mm"},
    "nut": {"across_flats_mm", "bore_mm", "width_mm"},
    "bolt": {"across_flats_mm", "diameter_mm", "length_mm", "head_height_mm"},
    "support": {"bore_mm", "width_mm", "span_mm", "height_mm", "pitch_mm", "hole_mm"},
}
KINDS = ("gear", "shaft", *SIZES)
FRAME = dict(origin_mm=[0, 0, 0], axis=[0, 0, 1], radial_zero=[1, 0, 0])


def number(x, name, lo=0.01, hi=5000):
    require(type(x) in (float, int) and lo <= x <= hi,
            f"{name} must be a finite number in [{lo}, {hi}]")
    return x


def _slot(row):
    width = number(row["width_mm"], "slot width")
    depth = number(row["depth_mm"], "slot depth")
    return width, depth


def _gear(d, a, detailed):
    fields(d, {"teeth", "normal_module_mm", "helix_deg", "hand", "width_mm", "bore_mm"},
           {"pressure_deg", "phase_deg", "backlash_mm", "keyway"})
    n = d["teeth"]
    require(type(n) is int and 12 <= n <= 160, "teeth must be an integer in [12, 160]")
    m = number(d["normal_module_mm"], "normal module", .2, 20)
    w = number(d["width_mm"], "face width", .1, 1000)
    bore = number(d["bore_mm"], "bore", 0)
    b = radians(number(d["helix_deg"], "helix angle", 0, 40))
    require(d["helix_deg"] == 0 or d["helix_deg"] >= .001, "helix too small, use zero or at least 0.001 degrees")
    require(d["hand"] in (("left", "right") if b else ("spur",)), "inconsistent hand and helix angle")
    alpha = radians(number(d.setdefault("pressure_deg", 20), "normal pressure angle", 14, 30))
    phase = number(d.setdefault("phase_deg", 0), "phase", -36000, 36000)
    backlash = number(d.setdefault("backlash_mm", .04), "backlash", 0, m)
    r = n * m / (2 * cos(b))
    at = atan(tan(alpha) / cos(b))
    base, root, tip = r*cos(at), r-1.25*m, r+m
    twist = (1 if d["hand"] == "right" else -1) * w*tan(b)/r if b else 0
    require(abs(twist) <= pi/2, "face twist exceeds 90 degrees")
    equivalent = n/cos(b)**3
    require(equivalent >= 2/sin(alpha)**2, "unshifted full-depth undercut screen")
    # Paired gears each give up half the specified transverse backlash.
    half = pi/(2*n) - backlash/(4*r)
    half_base = half + tan(at) - at
    tip_angle = acos(base/tip)
    half_tip = half_base - (tan(tip_angle)-tip_angle)
    # Stay clear of the involute singularity and avoid sliver faces at
    # root ~= base. The short straight transition has explicit dimensions.
    relief = max(.0002, 2e-6*base)
    start_radius = root if root >= base+relief else max(root, base)+relief
    start_angle = acos(base/start_radius)
    half_root = half_base - (tan(start_angle)-start_angle)
    require(2*tip*half_tip > .001*m and 2*root*(pi/n - half_root) > .001*m,
            "pointed tooth or closed root space")
    hole_radius = bore/2
    if "keyway" in d:
        row = d["keyway"]
        fields(row, {"width_mm", "depth_mm"})
        width, depth = _slot(row)
        require(bore-width >= .001, "keyway must be narrower than bore")
        hole_radius = hypot(width/2, bore/2+depth)
        a["keyway"] = dict(direction=[0, 1, 0], x_mm=[-width/2, width/2],
                           roof_y_mm=bore/2+depth, z_mm=[0, w])
    require((not bore or bore >= .1) and root-hole_radius >= .01, "bore or keyway breaks root")
    d.update(pitch_diameter_mm=2*r, base_diameter_mm=2*base, root_diameter_mm=2*root,
             tip_diameter_mm=2*tip, model_outer_mm=2*(tip if detailed else r),
             normal_pressure_deg=d["pressure_deg"], transverse_pressure_deg=degrees(at),
             transverse_module_mm=m/cos(b), transverse_pitch_mm=2*pi*r/n,
             pitch_thickness_mm=2*r*half, tip_thickness_mm=2*tip*half_tip,
             base_half_angle_rad=half_base, tip_half_angle_rad=half_tip,
             involute_start_diameter_mm=2*start_radius, root_transition_mm=start_radius-root,
             twist_deg=degrees(twist), lead_mm=2*pi*r/abs(tan(b)) if b else None,
             equivalent_teeth=equivalent, rim_mm=root-hole_radius)
    a["tooth_0"] = dict(z_mm=[0, w/2, w], angle_deg=[phase-degrees(twist)/2, phase, phase+degrees(twist)/2],
                        modeled=detailed)
    return (["Involute flanks with a radial transition where needed, no generated fillet, "
             "profile shift, relief or crowning."] if detailed else
            ["Pitch cylinder only. Do not infer tooth clearance, mass or contact from this envelope."])


def _shaft(d, a):
    fields(d, {"segments"}, {"keyways"})
    sections = d["segments"]
    slots = d.setdefault("keyways", [])
    require(type(sections) is list and 1 <= len(sections) <= 64, "expected 1 to 64 shaft segments")
    require(type(slots) is list and len(slots) <= 32, "expected up to 32 keyways")
    z = 0
    journals = a["journals"] = []
    for row in sections:
        fields(row, {"length_mm", "diameter_mm"})
        stop = z + number(row["length_mm"], "journal length")
        dia = number(row["diameter_mm"], "journal diameter")
        require(stop <= 20000, "shaft too long")
        journals.append(dict(z_mm=[z, stop], diameter_mm=dia))
        z = stop
    d["length_mm"] = z
    a["keyways"] = []
    for row in slots:
        fields(row, {"z_mm", "length_mm", "width_mm", "depth_mm"})
        start = number(row["z_mm"], "keyway position", 0, z)
        stop = start + number(row["length_mm"], "keyway length")
        width, depth = _slot(row)
        seat = [v for v in journals if v["z_mm"][0]-1e-9 <= start and stop <= v["z_mm"][1]+1e-9]
        require(len(seat) == 1, "keyway must lie within one journal")
        r = seat[0]["diameter_mm"]/2
        require(depth < r and hypot(width/2, r-depth) < r-1e-5, "keyway floor fails to seat the key")
        for other in a["keyways"]:
            lo, hi = other["z_mm"]
            require(start-hi >= .001 or lo-stop >= .001, "touching or overlapping keyways")
        a["keyways"].append(dict(z_mm=[start, stop], x_mm=[-width/2, width/2],
                                 floor_y_mm=r-depth, journal_radius_mm=r, direction=[0, 1, 0]))
    return ["Cylindrical journals, sharp shoulders and square-ended slots. No bearing fits or fatigue rating."]


def _other(kind, d, a, detailed):
    fields(d, SIZES[kind])
    for field, value in d.items():
        number(value, field)
    if kind in RINGS:
        gap = (d["outer_mm"]-d["bore_mm"])/2
        require(gap >= .01, "ring must have positive radial stock")
        if kind == "bearing" and detailed:
            # Space the balls as a geometric example, without catalogue ratings.
            radius = min(.3*gap, .38*d["width_mm"])
            require(radius >= .02, "bearing too small")
            pitch = (d["bore_mm"]+d["outer_mm"])/4
            count = max(3, min(32, int(pi*pitch/(1.3*radius))))
            require(pitch*sin(pi/count) > radius, "balls would overlap")
            d.update(ball_radius_mm=radius, ball_count=count, ball_pitch_mm=2*pitch,
                     groove_radius_mm=1.04*radius, race_land_mm=gap/2-.45*radius,
                     groove_floor_mm=gap/2-1.04*radius, radial_clearance_per_race_mm=.04*radius)
            a["ball_plane_mm"] = d["width_mm"]/2
        if kind == "seal":
            a["lip_z_mm"] = [.38*d["width_mm"], .5*d["width_mm"]] if detailed else None
            return ["Nominal radial seal. No preload, spring, compliance or leakage model."]
        if kind == "bearing":
            return ["Geometric race and ball example with clearance. No cage or load rating." if detailed
                    else "Single annular bearing envelope. No internal geometry or load rating."]
        return ["Plain annulus, no edge breaks or surface treatment."]
    if kind == "key":
        a.update(bottom_y_mm=0, x_mm=[-d["width_mm"]/2, d["width_mm"]/2])
        return ["Parallel key with square ends. No fit or load rating."]
    if kind == "support":
        h, t, pitch, hole = (d[key+"_mm"] for key in ("height", "width", "pitch", "hole"))
        require(min(h-d["bore_mm"], t-hole, d["span_mm"]-pitch-hole,
                    pitch-hole-d["bore_mm"]) >= .02, "support holes intersect a bore or break an edge")
        a.update(base_y_mm=-h/2, mount_axes=[dict(origin_mm=[x, -h/2, t/2], axis=[0, 1, 0])
                                              for x in (-pitch/2, pitch/2)])
        return ["Rectangular bearing support with axial bore and two through mounting holes."]
    across = d["across_flats_mm"]
    require(across-d.get("diameter_mm", d.get("bore_mm")) >= .02, "hex head or nut too small")
    d["across_corners_mm"] = 2*across/sqrt(3)
    a["seating_z_mm"] = 0
    return ["Nominal fastener envelope without thread geometry, grade or preload."]


def describe(spec, *, detail):
    """Resolve and check a single local part without loading OCCT."""
    require(type(spec) is dict and spec.get("kind") in KINDS, "unknown part kind")
    require(detail in ("compact", "detailed"), "expected compact or detailed")
    d, a = deepcopy(spec), deepcopy(FRAME)
    kind = d.pop("kind")
    if kind == "gear":
        limits = _gear(d, a, detail == "detailed")
    elif kind == "shaft":
        limits = _shaft(d, a)
    else:
        limits = _other(kind, d, a, detail == "detailed")
    z0 = -d.get("head_height_mm", 0)
    z1 = d.get("length_mm", d.get("width_mm"))
    a.update(end_planes_z_mm=[z0, z1], center_plane_z_mm=(z0+z1)/2)
    if d.get("bore_mm"):
        a["bore"] = dict(axis=[0, 0, 1], origin_mm=[0, 0, 0], diameter_mm=d["bore_mm"])
    return dict(tool="driveparts describe", schema=1, version=__version__, status="OK", kind=kind,
                detail=detail, dimensions=d, datums=a, limits=limits, units="mm", angle_unit="deg",
                spec_sha256=digest(spec), native_status="NOT_RUN", engineering_release=False,
                manufacturing_release=False, safety_release=False)
