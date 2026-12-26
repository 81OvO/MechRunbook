"""Transfer station loads to the three-body analysis, preserving blocked trials."""
from copy import deepcopy

from ..solid.spec import require
from .design import design, validate


def transfer(request, station, settings, *, condition="nominal"):
    """Recompute the motion study. A failed station cannot export an admissible load."""
    from ..pressline import run
    from ..bolster.study import UNITS, validate as validate_solid

    require(condition in ("nominal","trip"), "select nominal or trip")
    d = design(request)
    p = validate(request["model"])
    c = request["checks"]
    r = run(station)
    g = station["geometry"]
    require(station["revision"]==d["revision"] and station["source_sha256"]==d["input_sha256"],
            "station revision or source pin mismatch")
    require(type(settings) is dict and set(settings)=={"joint","limits","levels","materials"},
            "supply only analysis settings, not independent geometry or loads")
    rise = p["ring_height"]+p["stroke"]+p["ram_height"]
    expected = dict(bridge_mm=[p["length"],p["width"],p["gauge"]],
                    support_mm=[p["foot_width"],p["width"],p["foot_height"]],
                    ram_mm=[p["ram_od"],p["ram_height"]], spacing_mm=p["length"]-p["foot_width"],
                    bore_mm=p["hole"], ring_mm=[p["ring_id"],p["ring_od"],p["ring_height"]],
                    home_mm=d["home_mm"], stroke_mm=c["proposed_travel_mm"],
                    deck_z_mm=p["foot_height"]+p["gauge"],
                    guide_mm=[p["foot_width"],p["post_depth"],rise])
    for k,v in expected.items():
        require(g.get(k)==v, "fixture interface mismatch: "+k)
    pressure = r["load_path"] if condition=="nominal" else r["faults"]["force_trip"]["load_path"]
    area = pressure["ring_base_area_mm2"]
    solid = dict(schema=1, revision=station["revision"], frame="world",units=UNITS.copy(),base="clamped",
                 geometry=dict(length_mm=p["length"],width_mm=p["width"],thickness_mm=p["gauge"],
                               hole_diameter_mm=p["hole"],support_length_mm=p["foot_width"],
                               support_height_mm=p["foot_height"]),
                 load=dict(inner_diameter_mm=p["ring_id"],outer_diameter_mm=p["ring_od"],
                           down_N=pressure["force_N"],center_of_pressure_mm=list(pressure["offset_mm"])),
                 **deepcopy(settings))
    # A failed bearing contact can place the resultant outside the annular
    # kernel. Check the remaining solver settings even when export is blocked.
    if r["issues"] or d["cases"]["proposed"]["issues"]:
        validate_solid(dict(solid,load=dict(solid["load"],center_of_pressure_mm=[0,0])))
    else:
        validate_solid(solid)
    require(station["capacity"]["density_kg_m3"]==c["steel_kg_m3"] and
            all(mat["density_kg_m3"]==c["steel_kg_m3"] for mat in solid["materials"].values()),
            "density mismatch")
    blocked = [item["code"] for item in r["issues"]] + list(d["cases"]["proposed"]["issues"])
    require(bool(blocked) == (r["screening_status"]!="PASS" or d["screening_status"]!="PASS"),
            "inconsistent station or drawing decision")
    grade = "FAIL" if "FAIL" in (r["screening_status"],d["screening_status"]) else r["screening_status"]
    return dict(status="FAIL" if grade=="FAIL" else "UNVERIFIED", screening_status=grade,
                revision=d["revision"], condition=condition,
                issues=blocked, design_sha256=d["input_sha256"], station_sha256=r["input_sha256"],
                period_s=r["cycle"]["period_s"], reserve_mm=d["cases"]["proposed"]["reserve_mm"],
                contact_area_mm2=area, mean_pressure_MPa=pressure["force_N"]/area,
                solid=None if blocked else solid, engineering_release=False, native_scope="design only",
                scope="Fixture coordinates, not conveyor coordinates. Nominal or trip pressure is a static case. "
                      "Proposed empty travel only. Resolve tensile restraint separately.")
