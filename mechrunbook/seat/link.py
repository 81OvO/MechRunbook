"""Recalculate the station before deriving a connection model from its actual load path."""
from copy import deepcopy
from math import isclose, pi

from ..api import digest
from ..solid.spec import fields, require
from .model import layout


def link(request, line, settings, *, condition="rated"):
    from ..transferline import run, envelopes
    from ..cell.checks import Audit
    from ..connection.study import validate, UNITS

    require(condition in ("rated","trip"),"unknown load path")
    fields(settings, {"materials","bolt","levels","joint","cycle","limits","fatigue"})
    r = layout(request)
    m,c = request["model"],request["checks"]
    s = run(line)
    gate = line["station"]
    require(s["source_sha256"]==r["input_sha256"] and s["revision"]==r["revision"],"fixture source or revision")
    length,width,t,a,h = [m[k+"_mm"] for k in ("length","width","gauge","foot_width","foot_height")]
    z = h+t
    geo = dict(bridge_mm=[length,width,t], deck_z_mm=z, spacing_mm=length-a, bore_mm=m["hole_mm"],
               support_mm=[a,width,h], ram_mm=[m["ram_od_mm"],m["ram_height_mm"]],
               ring_mm=[m["ring_id_mm"],m["ring_od_mm"],m["ring_height_mm"]],
               guide_mm=[a,m["post_depth_mm"],m["home_mm"] + m["ram_height_mm"]-z],
               home_mm=m["home_mm"], stroke_mm=m["stroke_mm"])
    for key,val in geo.items():
        require(gate["geometry"].get(key)==val,"station geometry mismatch "+key)
    require(isclose(line["layout"]["tolerance_stack_mm"],
                    sum(c[k+"_tol_mm"] for k in ("thickness","ring_height","assembly")),abs_tol=1e-9)
            and line["requirements"]["minimum_reserve_mm"]==c["minimum_reserve_mm"], "travel tolerance mismatch")
    require(gate["requirements"]["force_N"]==request["force_N"] and
            gate["capacity"]["density_kg_m3"]==c["steel_kg_m3"] and
            all(p["density_kg_m3"]==c["steel_kg_m3"] for p in settings["materials"].values()),
            "incompatible force or material")
    require(settings["bolt"].get("head_depth_mm")==6.5 and settings["bolt"]["anchor_depth_mm"]<=r["engagement_mm"][0] and
            settings["bolt"]["area_mm2"]<=6**2*pi/4, "incompatible bolt equivalent")
    path = s["load_path"][condition]
    require(path["frame"]=="fixture","expected fixture frame")
    model = dict(schema=1,revision=r["revision"],units=UNITS.copy(),base="clamped",frame="world",
                 geometry=dict(length_mm=length,width_mm=width,thickness_mm=t,support_length_mm=a,
                               support_height_mm=h,hole_diameter_mm=m["hole_mm"]),
                 load=dict(inner_diameter_mm=m["ring_id_mm"],outer_diameter_mm=m["ring_od_mm"],
                           center_of_pressure_mm=path["offset_mm"],down_N=path["force_N"],shear_N=[0,0]),
                 bolts=[dict(xy_mm=xy,preload_N=request["preload_N"]) for xy in r["bolt_xy_mm"]],
                 **deepcopy(settings))
    extra = Audit()
    if line["motors"]["z"]["mass_kg"] < r["parts"]["Ram"]["subtotal_kg"]:
        extra.add("MISSING_RAM_MASS")
    sweep = envelopes.inspect(line,s["cycle"],s["stops"],extra,
                              upper=(m["cap_mm"],m["sleeve_length_mm"],m["sleeve_od_mm"]))
    grades = {s["screening_status"],r["screening_status"],extra.grade()}
    grade = "FAIL" if "FAIL" in grades else "UNVERIFIED" if "UNVERIFIED" in grades else "PASS"
    validate(model)
    return dict(status="FAIL" if grade=="FAIL" else "UNVERIFIED", screening_status=grade,
                revision=r["revision"], design_sha256=r["input_sha256"], line_sha256=s["input_sha256"],
                settings_sha256=digest(settings), condition=condition, load_path=path,
                assembly_sweep=sweep, added_issues=extra.issues,
                blocked=r["issues"]+[e["code"] for e in s["issues"]+extra.issues],
                connection=model if grade=="PASS" else None, native_status="NOT_RUN", engineering_release=False,
                scope="Recomputed nominal interfaces in the fixture frame. Contact model omits bolt holes. "
                      "Drawing and STEP verification remain separate. Trip is equivalent static load only.")
