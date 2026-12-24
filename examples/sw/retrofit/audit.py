"""Replay a drive migration. A functional verdict is never a strict source receipt."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path, PureWindowsPath
import runpy

here = Path(__file__).resolve().parent
ch = runpy.run_path(str(here/"change_set.py"))
ax = ch["base"]
need, digest, decode, scan = (ch[k] for k in ("need","digest","decode","scan"))
close, original, AX, AF = (ax[k] for k in ("close","original","AX","FRAME"))
plate, hub = "BasePlate.SLDPRT", "Coupling.SLDPRT"
rotor, casing = "DriveRotor.SLDPRT", "DriveHousing.SLDPRT"
changes = {plate,hub,AF,AX}
edit, draw, verify = ch["MODES"]


class Package:
    @staticmethod
    def output(mode, folder):
        need(mode in ch["MODES"], "not a drive change")
        return scan(folder, ch["OUTPUTS"][mode])

    @staticmethod
    def inputs(root, data, before, checks, select):
        mode = data["operation"]
        names = ch["INPUTS"][mode]
        old = before["source_sha256"]
        files = data["sha256"]
        entry, = select("retrofit_input")
        expected = ch["encoded"](mode, float(data["requested_lead_mm_rev"]), old)
        index = root/"reviewed-index.json"
        need(old == entry["input"] == scan(root/"reviewed-copy", names) and entry["mode"] == mode
             and index.read_bytes() == expected and digest(index) == before["change_sha256"]
             and original(entry["source"]) == ax["model_folder"](select).parents[1]/"reviewed-copy"
             and all(checks[k] is True for k in ("copy_unchanged","source_unchanged","approval_unchanged"))
             and data["fit_sha256"] == old["fit.json"], "unsealed inputs")
        if mode == edit:
            fit = decode((root/"reviewed-copy/fit.json").read_bytes())
            for stem in ("rotor","housing"):
                need(fit[stem+"_sha256"] == old[stem+".step"] == digest(root/"lab/neutral"/(stem+".step")),
                     "wrong neutral body")
            need({f for f in old.keys() & files.keys() if old[f] != files[f]} == changes,
                 "wrong modified components")
            roll = data["rollback"]
            parts = {f: old[f] for f in ax["MODELS"] | ax["DRAWINGS"]}
            bad = digest(root/"lab/removed"/AF)
            failure, = select("retrofit_rejected")
            need(roll["before"] == roll["restored"] == old[AF] != bad == failure["bad"] == roll["rejected"]
                 and roll["restored_hashes"] == parts and roll["mates"] == 15 and roll["reason"] == "missing_mount"
                 and failure["removed"]["name"] == "MR_MotorMount" and select("retrofit_rollback") == [roll],
                 "rejected edit or restoration mismatch")
            m = data["migration"]
            first = {f["name"]: f for f in m["original"]}
            last = {f["name"]: f for f in m["current"]}
            kept = first.keys() - {"MR_InputHub","MR_MotorMount"}
            need(m["before"] == parts and set(m["changed"]) == changes and set(m["removed"]) == ch["OLD"]
                 and set(m["added"]) == ch["NEW"] and all(digest(root/"lab/removed"/f) == old[f] for f in ch["OLD"])
                 and len(first) == len(m["original"]) == 15 and len(kept) == 13 and set(m["preserved"]) == kept
                 and m["current"] == data["drive_fit"]["graph"] and len(last) == len(m["current"]) == 16
                 and set(m["rebuilt"]) == last.keys()-kept == {"MR_InputHub","MR_MotorRegister","MR_MotorSeat"}
                 and all(first[k] == last[k] for k in kept) and select("retrofit_migration") == [m],
                 "migration did not preserve the unaffected graph")
            need([r["file"] for r in select("axis_save_edit")] == [AF,plate,hub,AF,AX]
                 and all(r["ok"] and r["e"] == r["w"] == 0 for r in select("axis_save_edit"))
                 and Counter(r["file"] for r in select("retrofit_remove_occurrence")) == Counter(ch["OLD"])
                 and Counter(r["name"] for r in select("retrofit_remove_mate")) ==
                     Counter(["MR_MotorMount", "MR_MotorMount", "MR_InputHub"]), "incomplete native edits")
        else:
            need(all(files[f] == old[f] for f in ch["MODELS"]), "sheet work changed a model")
            need(not any(select(k) for k in ("axis_open_edit","axis_save_edit","save_request","retrofit_migration")),
                 "unexpected model edit")
            updates = select("axis_drawing_update")
            if mode == verify:
                need(all(files[f] == old[f] for f in ch["FULL"]) and not updates and
                     not any(select(k) for k in ("axis_publish","axis_drawing_open_copy","drive_rebind","axis_property"))
                     and select("open_request") == ["BallScrew.SLDDRW","ServoAxis.SLDDRW",AX],
                     "relocation must read the sealed drawings first")
            else:
                need(len(updates)==2 and {u["drw"] for u in updates}==ax["DRAWINGS"]
                     and all(u["saved"] is True and u["e"]==u["w"]==0 and
                             u["original"]==old[u["drw"]]!=files[u["drw"]] for u in updates), "drawings not updated")

def drive(data, select, fit):
    m = data["mechanism"]
    g = data["drive_fit"]
    parts = m["parts"]
    expected = {k.replace("ServoMotor","DriveHousing").replace("MotorShaft","DriveRotor"):
                v.replace("ServoMotor","DriveHousing").replace("MotorShaft","DriveRotor")
                for k,v in ax["OCCURRENCES"].items()}
    need(len(parts) == 13 and {p["id"]:p["file"] for p in parts} ==
         {k:v for k,v in expected.items() if v != AF} and select("axis_part")[-13:] == parts,
         "wrong readback of instances")
    folder = ax["model_folder"](select)
    for phase in ("reopened","after_motion"):
        rows = [p for p in select("axis_instance") if p["phase"] == phase]
        need(len(rows)==14 and {p["id"] for p in rows} == set(expected)
             and all(original(p["file"]) == original(p["model"]) == folder/expected[p["id"]]
                     and p["suppression"] in (2,3) and
                     p["parent"] == ("AxisFrame-1" if "/" in p["id"] else None) for p in rows),
             "wrong loaded paths")
    for p in parts:
        a = p["body_properties_si"]
        polar = a[8] + (a[5]*(a[0]**2+a[1]**2) if p["motion"]=="rotary" else 0.)
        need(close(p["document_density_kg_m3"],p["density_kg_m3"]) and close(a[3]*1e9,p["volume_mm3"],.001)
             and close(p["density_kg_m3"]*a[3],p["mass_kg"]) and close(p["mass_kg"],a[5])
             and close(polar,p["inertia_kg_m2"],1e-12), "wrong mass or polar inertia")
    code = {p["file"]:p for p in parts}
    for f,k in ((rotor,"rotor"),(casing,"housing")):
        need(close(code[f]["volume_mm3"],fit[k+"_volume_mm3"],.05)
             and close(code[f]["pose"][11]*1000,g["FaceZ"],.0001), "imported part mismatch")
    links = select("retrofit_links")
    need({p["file"] for p in links} == ch["NEW"] and all(p["refs"]==[] and p["auxiliary"]==p["external"]==0
         for p in links), "unresolved imported body")
    top = dict(ax["AXIS_MATES"], MR_InputHub=(16,"Coupling-1","DriveRotor-1"))
    sub = dict(ax["FRAME_MATES"])
    del sub["MR_MotorMount"]
    sub.update(MR_MotorRegister=(1,"BasePlate-1","DriveHousing-1"), MR_MotorSeat=(0,"BasePlate-1","DriveHousing-1"))
    for mates, intent, assembly in ((m["mates"], top, AX),(m["frame_mates"], sub, AF)):
        ax["mate_links"](mates,intent)
        graph = [l for l in g["graph"] if l["assembly"]==assembly]
        ax["mate_links"](graph,intent)
        need(all(l in select("retrofit_link") and l["files"] == [expected[r if assembly==AX else "AxisFrame-1/"+r]
                 for r in l["refs"]] for l in graph), "wrong mate references")
    need(len(g["graph"])==16 and next(l["locked"] for l in g["graph"] if l["name"]=="MR_MotorRegister") is True
         and g["step_origin_sha256"]==fit["source_sha256"] and close(g["FaceZ"],-14.2-fit["shaft_end"])
         and close(g["tip_gap_mm"],.2) and close(g["Pitch"],fit["hole_pitch"])
         and close(g["Shaft"],fit["shaft_radius"]) and close(g["Bore"],g["Shaft"]+.02)
         and close(g["Flat"],fit["shaft_flat_x"]) and close(g["Key"],g["Flat"]+.02)
         and close(g["Boss"],fit["boss_radius"]) and close(g["Register"],g["Boss"]+.05), "interface mismatch")
    for k,rows,radius in zip(("housingHoles","plateHoles"),select("retrofit_native_holes"),
                             (fit["hole_radius"],fit["hole_radius"]+.2)):
        need(rows["holes"] == g[k] and len(g[k]) == 4 and all(close(h["r"],radius,.0001) for h in g[k])
             and all(sum(close(h["x"],x,.0001) and close(h["y"],y,.0001) for h in g[k])==1
                     for x,y in fit["holes_xy"]), "wrong bolt circle")
    need(len(select("retrofit_native_holes")) == 2, "mounting holes not inspected")
    constraints = data["constraints"]
    phases = (["source","restored"] if data["operation"] == edit else []) + ["reopened","after_motion"]
    need(constraints == select("retrofit_constraint") and [p["phase"] for p in constraints] ==
         [phase for phase in phases for _ in range(14)], "incomplete constraint trace")
    for p in constraints:
        fixed = p["assembly"]==AF or p["file"]==AF
        need(p["grounded"] is (p["file"] in (AF,plate)) and
             (p["status"]==3 or (not fixed and p["status"]==2)), "invalid solver or fixture state")
    return expected


def raw_evidence(data, select, fit):
    """Reconcile every original, restored and reopened mechanical observation."""
    editing = data["operation"] == edit
    g, model = data["drive_fit"], data["mechanism"]
    source = select("retrofit_input")[0]["input"]
    opens = ([AX, AF, AX, casing, rotor, casing, rotor, AX, AX] if editing else
             ["BallScrew.SLDDRW", "ServoAxis.SLDDRW", AX])
    need(select("open_request") == opens == [r["file"] for r in select("open")] and
         all(r["e"] == 0 and r["w"] & ~34 == 0 for r in select("open")), "missing or failed native open")
    lead = select("axis_lead")
    need([p["phase"] for p in lead] == (["retrofit_source"] if editing else []) + ["reopened", "after_motion"]
         and all(len(p["dims"]) == 1 and p["dims"][0]["FullName"].startswith("D1@MR_Lead@")
                 and close(p["dims"][0]["SystemValue"], p["RevolutionVal"]) for p in lead),
         "missing pitch read or inconsistent native dimension")
    old = ax["OCCURRENCES"]
    new = {k.replace("ServoMotor", "DriveHousing").replace("MotorShaft", "DriveRotor"):
           v.replace("ServoMotor", "DriveHousing").replace("MotorShaft", "DriveRotor") for k, v in old.items()}
    phases = (["source", "restored", "edited", "after_migration"] if editing else []) + ["reopened", "after_motion"]
    instances = select("axis_instance")
    folder = ax["model_folder"](select)
    need([r["phase"] for r in instances] == [p for p in phases for _ in range(14)], "missing occurrence trace")
    placements = {}
    for phase in phases:
        table = old if phase in ("source", "restored") else new
        rows = [r for r in instances if r["phase"] == phase]
        need({r["id"] for r in rows} == table.keys(), "instance identity mismatch")
        for r in rows:
            key = r["id"]
            need(original(r["file"]) == original(r["model"]) == folder / table[key] and
                 r["parent"] == ("AxisFrame-1" if "/" in key else None) and r["suppression"] in (2, 3)
                 and r["config"] and ("/" in key or r["fixed_to_parent"] is (table[key] == AF)),
                 "unresolved assembly member")
            ax["pose"](r["pose"])
            placements[phase, key] = r["pose"]
        if phase in ("edited", "after_migration"):
            continue
        constraints = [r for r in select("retrofit_constraint") if r["phase"] == phase]
        expected = {(AF if "/" in k else AX, k.split("/")[-1], v) for k, v in table.items()}
        need({(r["assembly"], r["id"], r["file"]) for r in constraints} == expected,
             "constraint status associated with wrong component")
    parts = select("axis_part")
    need(len(parts) == (26 if editing else 13), "missing part evidence")
    features = dict(DriveBearing="Bearing", EndBearing="Bearing", BallScrew="Shoulder Spindle Journal",
                    BallNut="Nut", BasePlate="BasePlate", GuideRail="Guide", ServoMotor="ServoHousing",
                    MotorShaft="Rotor", Coupling="RigidCoupling", Table="Table", Slider="Saddle",
                    DriveHousing="ImportedSolid", DriveRotor="ImportedSolid")
    for phase, group in ([("source", parts[:13])] if editing else []) + [("reopened", parts[-13:])]:
        table = old if phase == "source" else new
        need({p["id"]:p["file"] for p in group} == {k:v for k,v in table.items() if v != AF}, "part binding")
        for p in group:
            stem = PureWindowsPath(p["file"]).stem
            role = ("rotary" if stem in ("BallScrew", "MotorShaft", "DriveRotor", "Coupling") else
                    "linear" if stem in ("Table", "Slider", "BallNut") else "fixed")
            names = features[stem].split()
            if phase == "reopened" and p["file"] in (plate, hub):
                names.append("Mount" if p["file"] == plate else "SplitBore")
            a = p["body_properties_si"]
            need(p["motion"] == role and p["features"] == ["MR_" + f for f in names] and
                 p["pose"] == placements[phase, p["id"]] and len(a) == 12 and
                 close(a[3]*1e9, p["volume_mm3"], .001) and close(a[5], p["mass_kg"]) and
                 close(a[3]*p["density_kg_m3"], a[5]) and close(p["length_mm"], p["dimensions_mm"][2]),
                 "wrong part feature, motion, pose or mass")
    checks = select("axis_read_mate")
    top, frame = model["mates"], model["frame_mates"]
    if editing:
        ax["mate_links"](checks[:10], ax["AXIS_MATES"])
        ax["mate_links"](checks[10:15], ax["FRAME_MATES"])
        ax["mate_links"](checks[15:19], {k:v for k,v in ax["FRAME_MATES"].items() if k != "MR_MotorMount"})
        checks = checks[19:]
    need(checks == ((frame + top) if editing else []) + top + frame + top, "incomplete per-stage mate trace")
    need(Counter(r["file"] for r in select("retrofit_links")) == Counter([casing,rotor]*(2 if editing else 1)),
         "missing external reference check")
    need(close(g["End"], fit["shaft_end"]) and close(g["Hole"], fit["hole_radius"])
         and close(g["ClearanceHole"], g["Hole"]+.2) and close(g["wall_mm"], 6)
         and close(g["engagement_mm"], 9.7) and close(-14-(g["FaceZ"]+g["End"]), g["tip_gap_mm"])
         and g["End"]-fit["shaft_flat_start"] >= g["engagement_mm"], "engagement or flange dimensions")
    station = g["FaceZ"]+86
    mount = "AxisFrame-1/DriveHousing-1"
    base = "AxisFrame-1/BasePlate-1"
    for row, key, z, depth, rad in zip(select("retrofit_native_holes"), (mount, base),
            (-fit["hole_depth"], station), (fit["hole_depth"], 6), (g["Hole"], g["ClearanceHole"])):
        need(row["instance"] == key and close(row["z"],z) and close(row["depth"],depth)
             and close(row["radius"],rad) and all(close(h["z0"],z,.001) and close(h["z1"],z+depth,.001)
             for h in row["holes"]), "wrong physical hole extent")
    probes = select("axis_locate")
    need(len(probes) == (21 if editing else 10) and all(r["count"] == 1 for r in probes),
         "missing or ambiguous geometry match")
    pilot, driven, sleeve = fit["boss_height"]/2, "DriveRotor-1", "Coupling-1"
    locations = [(mount,2,0,0), (base,2,station,0), (mount,2,pilot,g["Boss"]),
                 (base,2,station+3,g["Register"]), (driven,2,g["End"]-5,g["Shaft"]),
                 (driven,0,g["Flat"],0), (driven,2,g["End"],0), (sleeve,2,5,g["Bore"]),
                 (sleeve,0,g["Key"],0), (sleeve,2,15,8)]
    if editing:
        locations = [("MotorShaft-1",2,64,8), ("AxisFrame-1/ServoMotor-1",2,30,8),
                     ("AxisFrame-1/ServoMotor-1",2,60,0), (sleeve,2,5,8), (base,1,-33,0),
                     ("BasePlate-1",2,station+3,g["Register"]), ("DriveHousing-1",2,pilot,g["Boss"]),
                     ("BasePlate-1",2,station,0), ("DriveHousing-1",2,0,0), locations[4], locations[7]] + locations
    need(all(p["instance"] == key and p["axis"] == axis and close(p["location"],z) and close(p["radius"],radius)
             for p,(key,axis,z,radius) in zip(probes,locations)), "wrong geometric datum")
    if not editing:
        need(not any(select(k) for k in ("retrofit_import_request","retrofit_import","retrofit_volume",
                 "retrofit_remove_mate","retrofit_remove_occurrence","insert","boss")), "unexpected model construction")
        return
    first = {r["name"]:r for r in data["migration"]["original"]}
    resolved, = select("retrofit_source_resolved")
    need(resolved["spindle"] == "BallScrew.SLDPRT" and resolved["coupling"] == hub
         and resolved["rotor"] == "MotorShaft.SLDPRT" and resolved["housing"] == "ServoMotor-1"
         and resolved["bed"] == "BasePlate-1" and resolved["mount"] == first["MR_MotorMount"]
         and resolved["input"] == first["MR_InputHub"] and resolved["output"] == first["MR_OutputHub"]
         and select("retrofit_remove_mate") == [resolved["mount"]]*2 + [resolved["input"]]
         and all(resolved[k] == placements["source", key] for k,key in
                 (("shaft","MotorShaft-1"),("hub",sleeve),("stator","AxisFrame-1/ServoMotor-1"))),
         "source references or rotor chain changed")
    need([r["file"] for r in select("axis_open_edit")] == [AF,plate,hub,AF,AX]
         and all(r["e"] == 0 and r["w"] & ~(34|8192) == 0 for r in select("axis_open_edit"))
         and all(r["original"] == source[r["file"]] for r in select("axis_save_edit")), "incorrect edit provenance")
    need(select("save_request") == [casing,rotor] and [r["file"] for r in select("save")] == [casing,rotor]
         and all(r["ok"] is True and r["e"] == r["w"] == 0 for r in select("save"))
         and select("boss") == select("sketch") == ["MR_Mount","MR_SplitBore"]
         and select("insert") == [dict(file=f,x=0,y=0,z=g["FaceZ"],ground=False) for f in (casing,rotor)],
         "missing imported part, adaptation or placement")
    requests, loads, volumes = (select(k) for k in ("retrofit_import_request","retrofit_import","retrofit_volume"))
    need(len(requests) == len(loads) == 2 and len(volumes) == 8, "missing STEP conversion evidence")
    for i, (stem, name) in enumerate((("housing",casing),("rotor",rotor))):
        req, load, step = requests[i], loads[i], stem+".step"
        need(req["file"] == load["file"] == step and req["hash"] == source[step] == fit[stem+"_sha256"]
             and type(req["interconnect"]) is bool and req["interconnect"] == requests[0]["interconnect"]
             and load["e"] == 0 and load["docs"] == 1 and
             (not load["model"] or original(load["model"]).parent == folder.parent/"neutral"), "bad neutral import")
        block = volumes[i*3:i*3+3]
        need(block[-1]["doc"] == name and all(v["faces"] == fit[stem+"_faces"] and
             close(v["target"],fit[stem+"_volume_mm3"]) and close(v["volume"],v["target"],.05)
             for v in block), "STEP body changed during conversion")
    indexed = {p["file"]:p for p in model["parts"]}
    need([v["doc"] for v in volumes[-2:]] == [plate,hub] and all(close(v["target"],v["volume"],.05)
         and close(v["volume"],indexed[v["doc"]]["volume_mm3"],.05) for v in volumes[-2:]),
         "adapter volumes do not match saved parts")


def audit(root, functional=False):
    root = Path(root).absolute()
    data, events, pid, report = ax["_session"](root,None,None,None,True,package=Package)
    need(functional or report["strict_receipt"], "use --functional for a non-strict verdict")
    select = lambda key: [e["details"] for e in events if e["stage"]==key]
    fit = decode((root/"reviewed-copy/fit.json").read_bytes())
    mode = data["operation"]
    m = data["mechanism"]
    lead = data["requested_lead_mm_rev"]
    instances = drive(data, select, fit)
    raw_evidence(data, select, fit)
    rows = data[AX+"_motion"]
    need(m["axis"]=="Z" and m["assembly"]==AX and m["pitch_mate"]=="MR_Lead" and
         close(m["lead_mm_rev"],lead) and close(m["min_mm"],-65) and close(m["max_mm"],65)
         and close(m["angle_deg"],rows[6]["theta"]) and close(m["travel_mm"],rows[6]["response"])
         and select("viewport_sample")==rows and select("rebuild") and
         all(r["ok"] is True and r["pending"]==0 for r in select("rebuild")), "bad mechanism readback")
    pitch = select("axis_lead")
    need([p["phase"] for p in pitch][-2:] == ["reopened","after_motion"] and
         all(p["RevolutionType"] == 1 and p["Reverse"] is False and close(p["RevolutionVal"]*1000, lead)
             for p in pitch), "pitch not retained")
    limits = select("axis_limits")
    need(len(limits)==(2 if mode==edit else 1) and all(v==limits[0] for v in limits), "travel limit mismatch")
    ax["travel_limits"]("verify",lambda key: limits[-1:] if key=="axis_limits" else select(key),m)
    ax["viewport_actions"](events,select,pid,"verify" if mode==verify else "update")
    report.update(operation=mode,host_pid=pid,manual_drag=False,continuous=False,
                  motion=ax["motion"](rows,lead),instances=len(m["parts"]),mates=len(data["drive_fit"]["graph"]),
                  total_kg=sum(p["mass_kg"] for p in m["parts"]),
                  rotary_kg_m2=sum(p["inertia_kg_m2"] for p in m["parts"] if p["motion"]=="rotary"))
    follower=("DriveRotor-1",data["drive_fit"]["FaceZ"])
    for r in rows:
        ax["train"](r["train"],r["theta"],r["response"],follower)
    checks = {"home":0,"after_rotation":rows[-1]["response"]}
    if mode==verify:
        samples = data["stop_samples"]
        need(select("axis_stop_sample")==samples,"travel trace mismatch")
        report["stops"] = ax["stops"](samples,lead,select("axis_stop_hit"),rows[-1]["response"],follower)
        checks.update(upper=65,lower=-65)
    tests = select("axis_interference")
    need(tests==m["interference"] and [r["stage"] for r in tests]==list(checks) and
         all(r["count"]==r["returned"]==0 and not r["TreatCoincidenceAsInterference"]
             and not r["TreatSubAssembliesAsComponents"] and close(r["travel_mm"],checks[r["stage"]],.001)
             for r in tests), "interference or missing sample")
    report["interference_samples"]=len(tests)
    if mode!=edit:
        hatches = [len(h["types"]) for h in select("axis_section_hatches") if h["file"]==AX]
        need(hatches and min(hatches)>=10 and len(set(hatches))==1, "invalid section")
        change=dict(mode="update" if mode==draw else "verify",instances=instances,
                    models=ch["MODELS"],hatches=hatches[0])
        report["sheets"]=ax["drawings"](data,lead,events,change)
        bill = data["axis_drawings_"+change["mode"]][1]["audit"]["bill"]
        if mode == draw:
            rebind, = select("drive_rebind")
            counts = select("axis_balloons_created")
            need(rebind == dict(feature=bill["name"],count=11,detached=2)
                 and [v["layout"] for v in counts]==[3,4] and sum(v["count"] for v in counts)==11
                 and all(v["count"]>=0 for v in counts), "missing balloon remap")
            refresh = select("drive_view_refresh")
            need(len(refresh)==4 and all(v["DisableAutoUpdate"] is False for v in refresh)
                 and {v["view"] for v in refresh}=={v["name"] for v in data["axis_drawings_update"][1]["audit"]["views"]},
                 "missing projected view update")
        elif select("drive_rebind") or select("axis_balloons_created"):
            raise ValueError("unexpected drawing edits")
        for name in ax["PDFS"]:
            need((root/"lab/models"/name).read_bytes().startswith(b"%PDF-"),"missing PDF header")
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("run",type=Path)
    p.add_argument("--functional",action="store_true")
    a=p.parse_args()
    print(json.dumps(audit(a.run,a.functional),indent=2,allow_nan=False))
