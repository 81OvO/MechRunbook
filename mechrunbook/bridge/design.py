"""Dimensional closure for an annular test piece and a bored bridge.

Derive the two plate blanks, the installed guide and the tolerance study
independently of CAD measurements. All model coordinates are in millimetres.
"""
from math import pi, isfinite
import re

from ..api import digest
from ..solid.spec import require

CHECKS = """minimum_reserve_mm proposed_travel_mm thickness_tol_mm ring_height_tol_mm
            assembly_tol_mm ram_diameter_tol_mm guide_diameter_tol_mm radial_runout_mm
            minimum_engagement_mm flatness_mm parallelism_mm roughness_um hole_tol_mm
            steel_kg_m3""".split()


RANGES = {
    "length_mm": (120, 180), "width_mm": (60, 90), "initial_mm": (4, 25), "gauge_mm": (4, 25),
    "hole_mm": (8, 30), "foot_width_mm": (12, 30), "foot_height_mm": (20, 55),
    "ring_od_mm": (34, 80), "ring_id_mm": (16, 62), "ring_height_mm": (15, 40),
    "ram_od_mm": (20, 72), "ram_height_mm": (40, 70), "stroke_mm": (15, 40),
    "cap_mm": (6, 18), "post_depth_mm": (12, 45), "sleeve_od_mm": (30, 84),
    "sleeve_clearance_mm": (.05, .8), "sleeve_length_mm": (25, 65),
}


def validate(d):
    require(type(d) is dict and set(d) == set(RANGES) | {"schema", "revision"} and
         type(d["schema"]) is int and d["schema"] == 1 and type(d["revision"]) is str and
         re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,23}", d["revision"]), "bridge schema or revision")
    for field, (lo, hi) in RANGES.items():
        require(type(d[field]) in (float, int) and lo <= d[field] <= hi, "bridge parameter " + field)
    require(abs(d["initial_mm"] - d["gauge_mm"]) >= .5 and
         d["hole_mm"] + 4 <= d["ring_id_mm"] and
         d["ring_id_mm"] + 4 <= d["ram_od_mm"] <= d["ring_od_mm"] - 4 and
         d["ram_od_mm"] + 4 <= d["sleeve_od_mm"] and
         max(d["ring_od_mm"], d["sleeve_od_mm"]) + 6 <=
         min(d["width_mm"], d["length_mm"] - 2 * d["foot_width_mm"]) and
         d["post_depth_mm"] + 6 <= d["width_mm"] and
         d["stroke_mm"] + 5 <= d["sleeve_length_mm"] <= d["ram_height_mm"] - 5 and
         sum(d[k + "_mm"] for k in ("foot_height", "gauge", "ring_height", "stroke",
                                      "ram_height", "cap")) <= 210,
         "incompatible contact, support, stroke or drawing envelope")
    return {k[:-3]:d[k] for k in RANGES}


def annulus(od, bore=0):
    return pi * (od**2 - bore**2) / 4


def geometry(p):
    """Final part volumes and local origins in world coordinates at home."""
    L, W, t = p["length"], p["width"], p["gauge"]
    a, h = p["foot_width"], p["foot_height"]
    seated = h+t+p["ring_height"]
    home = seated+p["stroke"]
    crown = home+p["ram_height"]
    offset = (L-a)/2
    guide = (L*W*p["cap"] + 2*a*p["post_depth"]*(crown-h-t) +
             p["sleeve_length"] * annulus(p["sleeve_od"], p["ram_od"]+p["sleeve_clearance"]))
    def part(volume, *origins):
        return {"volume_mm3": volume, "origins_mm": list(origins), "qty": len(origins)}
    return {"Foot": part(a*W*h, [-offset,0,0], [offset,0,0]),
            "Bridge": part((L*W-annulus(p["hole"]))*t, [0,0,h]),
            "Ring": part(annulus(p["ring_od"],p["ring_id"])*p["ring_height"], [0,0,h+t]),
            "Ram": part(annulus(p["ram_od"])*p["ram_height"], [0,0,home]),
            "Guide": part(guide, [0,0,crown])}


def design(request):
    require(type(request) is dict and set(request)=={"model","checks"}, "expected model and checks")
    model, c = request["model"], request["checks"]
    p = validate(model)
    require(type(c) is dict and set(c)==set(CHECKS), "incomplete checks")
    for k,x in c.items():
        require(type(x) in (float,int) and 0 < x <= 1e5 and isfinite(x), k)
    require(c["thickness_tol_mm"] < min(p["initial"],p["gauge"]) and
            c["hole_tol_mm"] < p["hole"] and c["ring_height_tol_mm"] < p["ring_height"] and
            c["ram_diameter_tol_mm"] < p["ram_od"] and
            c["guide_diameter_tol_mm"] < p["ram_od"]+p["sleeve_clearance"] and
            c["proposed_travel_mm"] >= p["stroke"], "inconsistent limits or travel")
    parts = geometry(p)
    for row in parts.values():
        row["subtotal_kg"] = row["qty"] * row["volume_mm3"] * c["steel_kg_m3"] * 1e-9
    home = parts["Ram"]["origins_mm"][0][2]
    stack = c["thickness_tol_mm"]+c["ring_height_tol_mm"]+c["assembly_tol_mm"]
    radial = ((p["sleeve_clearance"]-c["ram_diameter_tol_mm"]-c["guide_diameter_tol_mm"])/2 -
              c["radial_runout_mm"])
    area = p["length"]*p["width"] - annulus(p["hole"])
    rows = {}
    for name, t, travel in [("initial", p["initial"], p["stroke"]),
                             ("edited", p["gauge"], p["stroke"]),
                             ("proposed", p["gauge"], c["proposed_travel_mm"])]:
        reach = home-p["foot_height"]-t-p["ring_height"]
        reserve = travel-reach-stack
        overlap = p["sleeve_length"]-travel
        reasons = []
        if reach < stack:
            reasons.append("NO_HOME_CLEARANCE")
        if reserve < c["minimum_reserve_mm"]:
            reasons.append("TRAVEL")
        if overlap < c["minimum_engagement_mm"]:
            reasons.append("GUIDANCE")
        if radial <= 0:
            reasons.append("RADIAL_CLEARANCE")
        if p["hole"]+c["hole_tol_mm"] >= p["ring_id"]:
            reasons.append("BEARING_FACE")
        if p["ram_od"]-c["ram_diameter_tol_mm"] <= p["ring_id"]:
            reasons.append("RAM_FACE")
        if max(c["parallelism_mm"],c["flatness_mm"]) > 2*c["thickness_tol_mm"]:
            reasons.append("FORM_BUDGET")
        rows[name] = dict(thickness_mm=t, plate_kg=area*t*c["steel_kg_m3"]*1e-9,
                          travel_mm=travel, to_contact_mm=reach, reserve_mm=reserve,
                          radial_mm=radial, empty_overlap_mm=overlap, issues=reasons,
                          screening_status="FAIL" if reasons else "PASS")
    return dict(revision=model["revision"], input_sha256=digest(request), model_sha256=digest(model),
                home_mm=home, stack_mm=stack, cases=rows, parts=parts,
                total_kg=sum(x["subtotal_kg"] for x in parts.values()),
                delta_plate_kg=rows["edited"]["plate_kg"]-rows["initial"]["plate_kg"],
                evaluated_case="proposed", screening_status=rows["proposed"]["screening_status"],
                status="FAIL" if rows["proposed"]["issues"] else "UNVERIFIED",
                proposed_native=False, engineering_release=False, manufacturing_release=False,
                scope="Fixed ram home. Initial plate only. Final assembly at nominal travel. "
                      "Proposed travel is a separate empty-stroke budget. No elastic or load check.")
