"""Independent checks on dimensions, section correspondence and body readback."""
import math
from pathlib import Path
import runpy

p = runpy.run_path(str(Path(__file__).resolve().with_name("package.py")))
need = p["need"]
number = p["common"]["base"]["fnum"]


def near(value, target, tol=.0001):
    need(abs(number(value) - number(target)) <= tol, f"{value} differs from {target} by more than {tol}")


def vector(row, values, tol=.0001):
    need(len(row) == len(values), "unexpected vector length")
    for x, y in zip(row, values):
        near(x, y, tol)


def bend(d, q):
    pred = p["predict"](q)
    near(d["diameter_mm"], q["bend_diameter"])
    near(d["bend_radius_mm"], q["bend_radius"])
    vector(d["line_lengths_mm"], sorted([q["bend_in"], q["bend_out"]]))
    near(d["path_length_mm"], pred["bend_path_mm"])
    vector(d["span_mm"], pred["bend_span_mm"], .002)
    near(d["expected_mm3"], pred["bend_volume_mm3"])
    near(d["volume_mm3"], pred["bend_volume_mm3"], pred["bend_volume_mm3"]*2e-5)


def thread(d, q, pitch):
    dia, length = q["thread_diameter"], 8*q["thread_pitch"]
    cutter = .8*q["thread_pitch"]
    h = d["helix"]
    near(h["radius_mm"], dia/2)
    near(h["height_mm"], 10*pitch)
    near(h["pitch_mm"], pitch)
    near(h["Revolution"], 10)
    need(h["DefinedBy"] == 0 and h["Taper"] is h["VariablePitch"] is False, "unexpected helix")
    near(d["cutter_mm"], cutter)
    vector(d["span_mm"], [dia,dia,length], .005)
    near(d["minor_mm"], dia-cutter, .01)
    near(d["measured_pitch_mm"], pitch, .005)
    a, b = d["roots_at_31_deg_mm"], d["roots_at_121_deg_mm"]
    for roots in (a, b):
        need(len(roots) >= 6 and q["thread_pitch"] < roots[0] < roots[-1] < 9*q["thread_pitch"], "missing roots")
        for x, y in zip(roots, roots[1:]):
            near(y-x, pitch, .005)
    measured = (a[-1]-a[0])/(len(a)-1)
    phase = math.remainder(b[0]-a[0], measured)
    near(d["measured_pitch_mm"], measured)
    near(d["quarter_turn_mm"], phase)
    near(abs(phase), measured/4, .005)
    need(d["hand"] == ("right" if phase > 0 else "left"), "hand inconsistent with flank phase")
    removed = math.pi*dia**2*length/4 - d["volume_mm3"]
    near(d["removed_mm3"], removed)
    # Integrate the half-width of the cylindrical intersection at each cutting radius.
    r, k, t = dia/2, pitch/(2*math.pi), cutter/2
    steps, v = 128, 0
    for j in range(steps):
        u = (j+.5)*math.pi/(2*steps)
        rho = r-t*math.cos(u)
        a0, a1 = 0, math.pi/2
        for _ in range(40):
            angle = (a0+a1)/2
            z = rho*r*math.sin(angle)/k
            if (rho-r)**2+4*rho*r*math.sin(angle/2)**2+z*z > t*t:
                a1 = angle
            else:
                a0 = angle
        v += 4*math.pi*rho*(k*angle+z)*t*math.sin(u)
    v *= math.pi/(2*steps)*length/pitch
    near(d["expected_removal_mm3"], v, .0001*v)
    near(removed, v, .002*v)


def loft(d, q, sheet, factor=1):
    prefix = "skin_" if sheet else "loft_"
    length, offset = q[prefix+"length"], q[prefix+"offset"]
    need(d["sheet"] is sheet and d["faults"] == 0 and d["free_edges"] == (14 if sheet else 0)
         and d["feature"] == ("BlendRefSurface" if sheet else "Blend"), "invalid loft topology")
    vector(d["caps_mm2"], [] if sheet else [2295,653.5], .1)
    near(d["middle_mm"], length/2)
    near(d["offset_mm"], offset, .001)
    for key in ("outlet_mm", "length_mm"):
        near(d[key], length*factor, .001)
    stations = [
        [(-32,-18),(20,-18),(32,-6),(32,10),(15,22),(-19,22),(-32,8)],
        [(-24,-13),(16,-13),(23,-7),(27,8),(16,16),(-14,18),(-24,6)],
        [(-16,-10),(10,-10),(17,-3),(17,6),(8,12),(-10,12),(-16,5)]]
    corners = d["corners_mm"]
    need(len(corners) == 7 and all(len(c) == 3 for c in corners), "missing connectors")
    for i, (dx,dy,z) in enumerate(((0,0,0),(offset/4,2,length/2),(offset,5,length*factor))):
        for j, (x,y) in enumerate(stations[i]):
            vector(corners[j][i], [x+dx, y+dy, z], .02 if i == 1 else .001)
    need(100*length*factor < d["side_area_mm2"] < 200*length*factor and
         (d["volume_mm3"] == 0 if sheet else 1100*length*factor < d["volume_mm3"] < 1650*length*factor),
         "unexpected loft area or volume")


def check(forms, events, build):
    q, rows = forms["dimensions_mm"], forms["parts"]
    def select(stage):
        return [e["details"] for e in events if e["stage"] == stage]
    phases = ["created","reopened"] if build else ["reopened"]
    need([(d["file"],d["phase"]) for d in rows] == [(f,k) for f in p["PARTS"] for k in phases], "part order")
    expected = [
        [("MR_BendPath","ProfileFeature"), ("MR_Bend","Sweep")],
        [("MR_Blank_Profile","ProfileFeature"), ("MR_Blank","Extrusion"), ("MR_HelixCircle","ProfileFeature"),
         ("MR_LeadPath","Helix"), ("MR_RoundThread","SweepCut")]]
    for name, feature in [("MR_Transition","Blend"), ("MR_OpenSkin","BlendRefSurface")]:
        expected.append([("MR_MiddlePlane","RefPlane"), ("MR_OutletPlane","RefPlane"),
                         ("MR_Inlet","ProfileFeature"), ("MR_Waist","ProfileFeature"),
                         ("MR_Outlet","ProfileFeature"), (name,feature)])
    for row in rows:
        need([(f["label"],f["kind"]) for f in row["tree"]] == expected[p["PARTS"].index(row["file"])],
             "required native feature missing")
    observations = 5 if build else 1
    profiles = select("path_profile")
    need(len(profiles) == 2*observations and len(select("thread_section")) == 2*observations,
         "missing sweep observations")
    for i, r in enumerate(profiles):
        cut = i >= observations
        need(r["CircularProfile"] is True and r["SweepType"] == (18 if cut else 17)
             and r["type"] == ("SweepCut" if cut else "Sweep") and
             r["name"] == ("MR_RoundThread" if cut else "MR_Bend"), "wrong sweep definition")
        near(r["diameter"], .8*q["thread_pitch"] if cut else select("bend_geometry")[i]["diameter_mm"])
    for k, stage in enumerate(("bend","thread","loft","skin")):
        details = [r["detail"] for r in rows if r["file"] == p["PARTS"][k]]
        if k <= 1 and build:
            details = [select(stage+"_"+s)[0] for s in ("before","changed","restored")] + details
        if k == 0:
            need(details == select("bend_geometry"), "unlinked bend measurements")
        if k == 1:
            need([d["helix"] for d in details] == select("thread_definition") and
                 len(select("thread_solid")) == len(details), "unlinked thread definition")
            for j, (d, r) in enumerate(zip(details,select("thread_solid"))):
                need(r == dict(spans=d["span_mm"],volume=d["volume_mm3"],removed=d["removed_mm3"],
                               predicted=d["expected_removal_mm3"]), "unlinked solid volume")
                for a, deg in enumerate((31,121)):
                    section = select("thread_section")[2*j+a]
                    near(section["angle"], math.radians(deg))
                    near(section["rho"], q["thread_diameter"]/2-d["cutter_mm"]/4)
                    hits = section["hits"]
                    need(hits == sorted(hits), "unordered flank intersections")
                    flanks = [x for x in hits if q["thread_pitch"]+.001 < x < 9*q["thread_pitch"]-.001]
                    centers = [(x+y)/2 for x,y in zip(flanks,flanks[1:])
                               if abs(y-x-math.sqrt(3)*d["cutter_mm"]/2) < .02*d["cutter_mm"]]
                    vector(centers, d[f"roots_at_{deg}_deg_mm"])
        if k >= 2:
            sheet = k == 3
            checks = [r for r in select("form_loft_check") if r["sheet"] is sheet]
            need(len(checks) == observations and checks[-len(details):] == details, "unlinked loft measurements")
    checks, bodies, corners = map(select, ("form_loft_check","form_loft_body","form_loft_corner"))
    need(len(bodies) == len(checks) and len(corners) == 7*len(checks), "missing loft geometry")
    for j, (d, b) in enumerate(zip(checks,bodies)):
        need(b == dict(sheet=d["sheet"],waist=d["middle_mm"],end=d["outlet_mm"],
                       faults=0,faces=7 if d["sheet"] else 9,edges=21), "unlinked body check")
        loop = sorted(corners[j*7:j*7+7],key=lambda c:c["j"])
        need(loop == [dict(j=k,a=a,m=m,c=c) for k,(a,m,c) in enumerate(d["corners_mm"])],
             "unlinked corner measurements")
    moves = select("form_loft_dimension")
    need(len(moves) == (4 if build else 0), "unexpected dimension edit count")
    for i, move in enumerate(moves):
        length = q["loft_length" if i < 2 else "skin_length"]
        need(move["status"] == 0 and move["FullName"].startswith("D1@MR_OutletPlane@"), "outlet edit failed")
        near(move["from"], length*(1.1 if i%2 else 1))
        near(move["to"], length*(1 if i%2 else 1.1))
        near(move["SystemValue"]*1000, move["to"])
    by_file = {}
    for r in rows:
        file, d = r["file"], r["detail"]
        sheet = file == "Skin.SLDPRT"
        need(r["solids"] == int(not sheet) and r["sheets"] == int(sheet) and r["faces"] > 0 and
             r["area_mm2"] > 0 and r["tree"] and len(r["span_mm"]) == 3 and min(r["span_mm"]) > 0,
             "invalid body or feature count")
        near(r["volume_mm3"], d["volume_mm3"], .002)
        if file == "Bend.SLDPRT":
            bend(d, q)
            vector(r["span_mm"], d["span_mm"])
        elif file == "Thread.SLDPRT":
            thread(d, q, q["thread_pitch"])
            vector(r["span_mm"], d["span_mm"])
        else:
            loft(d, q, sheet)
            need(r["faces"] == (7 if sheet else 9), "loft face count")
            near(r["span_mm"][2], d["length_mm"], .001)
            near(r["area_mm2"], d["side_area_mm2"]+sum(d["caps_mm2"]), .002)
        if file in by_file:
            previous = by_file[file]
            for k in ("area_mm2","volume_mm3"):
                near(r[k], previous[k], .002)
            vector(r["span_mm"], previous["span_mm"], .002)
            need(r["tree"] == previous["tree"], "feature tree changed")
        by_file[file] = r
    if build:
        dia, pitch = q["bend_diameter"], q["thread_pitch"]
        for name in ("before","changed","restored"):
            test = name == "changed"
            b, = select("bend_"+name)
            t, = select("thread_"+name)
            bend(b, dict(q,bend_diameter=dia+((1 if dia<=13 else -1) if test else 0)))
            thread(t,q,pitch+((.1 if pitch<=3.9 else -.1) if test else 0))
        edits, measures = select("form_loft_edit"), select("form_loft_check")
        need(len(edits) == 2 and len(measures) == 10, "missing loft edit")
        for i, e in enumerate(edits):
            metric = "area_mm2" if i else "volume_mm3"
            need(e["sheet"] is bool(i) and e["metric"] == metric and
                 e["edited"] > 1.02*e["initial"], "loft edit ineffective")
            near(e["restored"], e["initial"], 1e-5*e["initial"])
            for j, key in enumerate(("initial","edited","restored","restored","restored")):
                d = measures[5*i+j]
                loft(d,q,bool(i),1.1 if j == 1 else 1)
                near(d["side_area_mm2" if i else metric], e[key], .002)
    else:
        need(not any(select(k) for k in ("form_loft_edit","form_loft_dimension","thread_changed","bend_changed")),
             "edit in read-only run")
    return {name:{k:r[k] for k in ("span_mm","area_mm2","volume_mm3","faces","tree")} for name,r in by_file.items()}
