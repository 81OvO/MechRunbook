"""Check the native closed-loop trace. Caller must separately validate session identity and files."""
import math
from pathlib import Path
import runpy

kin = runpy.run_path(str(Path(__file__).with_name("kinematics.py")))
need, number, solve = (kin[k] for k in ("require","number","solve"))
PARTS = dict(sub="FiveDrive", base="FiveFrame", left="CrankL", right="CrankR",
             left_link="CouplerL", right_link="CouplerR")
PLAN = {"rigid": (("left",-16),("left",-8)),
        "flexible": (("left",-16),("left",16),("right",16),("right",-16),("left",-8))}
STEPS = ("held_5","held_10","held_15","held_20","released","rebuilt")
LENGTH_TOL = .001
ANGLE_TOL = .001


def pose(v):
    need(isinstance(v,list) and len(v) == 16, "expected a 16-value transform")
    v = [number(n) for n in v]
    a = math.atan2(v[1],v[0])
    c, s = math.cos(a), math.sin(a)
    ref = [c,s,0,-s,c,0,0,0,1] + v[9:12] + [1,0,0,0]
    need(all(abs(x-y)<1e-7 for x,y in zip(v,ref)), "tilt, scale or invalid rigid transform")
    return math.degrees(a), [x*1000 for x in v[9:12]]


def angle_delta(a, b):
    return math.remainder(a-b,360)


def frame(poses, g, *, prior=None):
    need(isinstance(poses,dict) and poses.keys() == PARTS.keys(), "missing component transform")
    p = {key:pose(v) for key,v in poses.items()}
    for k in ("base","sub"):
        a, xyz = p[k]
        need(abs(a)<ANGLE_TOL and math.dist(xyz,[0,0,0])<LENGTH_TOL, "ground or subassembly drift")
    aa, bb = p["left"][0], p["right"][0]
    result = solve(aa,bb,g)
    errors, predictions, elbows, joints, tips = [], [], [], [], []
    for i,(side,height) in enumerate((("left",14),("right",20))):
        _, pivot = p[side]
        link = side + "_link"
        _, joint = p[link]
        errors.append(math.dist(pivot, [*g[side],8]))
        errors.append(abs(joint[2]-height))
        # Independently transform both ends of both physical links. Neither
        # closure nor the upper-branch prediction uses a reported wrist value.
        elbow = [pivot[j]+g["ab"[i]]*poses[side][j] for j in range(2)]
        tip = [joint[j]+g["cd"[i]]*poses[link][j] for j in range(2)]
        errors.append(math.dist(elbow,result[side+"_elbow"]))
        predictions.append(math.dist(tip,result["tip"]))
        elbows.append(elbow)
        joints.append(joint[:2])
        tips.append(tip)
    closure = math.dist(*tips)
    gaps = [math.dist(e,j) for e,j in zip(elbows,joints)]
    max_component = max(abs(x-y) for a,b in [*zip(elbows,joints),tips] for x,y in zip(a,b))
    need(max(errors+[closure,gaps[1]]) < LENGTH_TOL, "pivot, layer or closure residual")
    delay = gaps[0] >= LENGTH_TOL
    if delay:
        # A separate nested-crank probe can expose stale upper links. Both links
        # must be exactly at the preceding solved pose. Rebuild is never exempt.
        need(prior is not None and not prior["delay"] and
             abs(angle_delta(bb,prior["angles"][1]))<ANGLE_TOL and
             all(math.dist(a,b)<LENGTH_TOL for a,b in zip(joints+tips,prior["joints"]+prior["tips"])),
             "unresolved cross-level motion")
    else:
        need(max(predictions)<LENGTH_TOL, "wrong assembly branch or prediction residual")
    need(min(map(abs,(*result["serial_sines"],result["parallel_sine"]))) > 1e-5,
         "near-singular measurement")
    return dict(angles=[aa,bb], links=[p["left_link"][0],p["right_link"][0]], elbows=elbows,
                joints=joints, tips=tips, tip=list(tips[0]), expected=result["tip"], closure_mm=closure,
                delay=delay, cross_level_mm=max(gaps), max_component_mm=max_component,
                pivot_mm=max(errors), prediction_mm=max(predictions), parallel=result["parallel_sine"],
                serial=result["serial_sines"], determinant=result["determinant_mm2_per_rad2"])


def movement(after, before):
    angular = [angle_delta(a,b) for a,b in zip(after["angles"],before["angles"])]
    wrist = kin["sub"](after["tip"],before["tip"])
    return angular, wrist


def retained(after, before, angle_tol, length_tol):
    angular, wrist = movement(after,before)
    angular += [angle_delta(a,b) for a,b in zip(after["links"],before["links"])]
    need(max(map(abs,angular))<angle_tol and math.hypot(*wrist)<length_tol, "pose not retained")


def sine(a,b):
    norm = math.hypot(*a)*math.hypot(*b)
    need(norm>1e-8, "stationary segment")
    return abs(kin["cross"](a,b))/norm


def check_segment(phase, driver, command, start, rows, nested):
    last = rows[-1]
    changes, delta = movement(last,start)
    idx = int(driver=="right")
    if phase=="rigid":
        for row in rows:
            retained(row,start,ANGLE_TOL,LENGTH_TOL)
    else:
        direction = math.copysign(1.,command)
        for k,(a,b) in enumerate(zip([start]+rows[:3],rows[:4])):
            step = movement(b,a)[0]
            progress = step[idx]*direction
            # The initial 2° of the short direct drag can fall inside the
            # viewport's drag threshold. No later stall is accepted.
            if nested and k==0 and abs(progress)<ANGLE_TOL:
                retained(b,start,ANGLE_TOL,LENGTH_TOL)
            else:
                need(.15<progress<9,"drag stalled, reversed or jumped")
            need(abs(step[1-idx])<10,"passive input jumped")
            need(all(x*y>0 for x,y in zip(a["serial"],b["serial"])), "serial singularity crossed")
        need(not any(a["delay"] is False and b["delay"] is True and
                     abs(movement(a,start)[0][idx])>ANGLE_TOL for a,b in zip(rows,rows[1:])),
             "upper links reverted to a stale pose")
        for a,b,limit in ((rows[3],rows[4],.4),(rows[4],last,.01)):
            if a["delay"] and not b["delay"]:
                need(max(map(abs,movement(b,a)[0]))<limit,"input changed during deferred solve")
            else:
                retained(b,a,limit,limit)
        need(.5*abs(command)<changes[idx]*direction<1.5*abs(command) and math.hypot(*delta)>.1,
             "insufficient input or wrist travel")
    return dict(phase=phase, driver=driver, command_deg=command, measured_deg=changes,
                target="crank" if nested else "coupler", delayed_samples=sum(r["delay"] for r in rows),
                tip_delta_mm=list(delta), travel_mm=math.hypot(*delta))


def check_snap(snap, first, phase, final):
    need(snap["phase"]==phase and snap["file"]==("FiveRigid.SLDASM" if phase=="rigid" else "FiveBar.SLDASM")
         and type(snap["solving"]) is int and snap["solving"]==int(phase=="flexible"),"wrong solving mode")
    components = snap["components"]
    need(len(components)==6, "wrong component count")
    for key, stem in PARTS.items():
        name = stem + (".SLDASM" if key=="sub" else ".SLDPRT")
        item, = [c for c in components if c["file"]==name]
        nested = key in ("base","left","right")
        parent = "FiveDrive-1" if nested else None
        need(item["parent"] == parent and item["id"]==(("FiveDrive-1/" if nested else "")+stem+"-1")
             and type(item["grounded"]) is bool and item["suppression"] in (2,3)
             and item["status"] in (2,3) and (nested or item["grounded"] is (key=="sub")),
             "missing, suppressed or wrongly placed component")
        a,x = pose(item["pose"])
        b,y = pose(first["poses"][key])
        need(abs(angle_delta(a,b))<ANGLE_TOL and math.dist(x,y)<LENGTH_TOL, "snapshot and first frame disagree")
    expected = {"top_mates":{"Closure":{"CouplerL-1","CouplerR-1"}}, "sub_mates":{}}
    for side in ("L","R"):
        arm, link = "Crank"+side+"-1", "Coupler"+side+"-1"
        for label in ("Elbow","Depth"):
            expected["top_mates"][label+side] = {"FiveDrive-1/"+arm,link}
        for label in ("Pivot","Seat"):
            expected["sub_mates"][label+side] = {"FiveFrame-1",arm}
    need(final["phase"]==phase and type(final["solving"]) is int and final["solving"]==snap["solving"],
         "solving mode changed")
    for level, graph in expected.items():
        mates = snap[level]
        need(mates==final[level] and len(mates)==len(graph)==len({m["id"] for m in mates})
             and {m["name"] for m in mates}=={"MR_"+key for key in graph}, "mate graph changed")
        for mate in mates:
            label = mate["name"][3:]
            need(type(mate["id"]) is int and type(mate["type"]) is int
                 and len(mate["refs"])==2 and set(mate["refs"])==graph[label]
                 and mate["type"]==(0 if label.startswith(("Depth","Seat")) else 1),
                 "wrong cross-level mate references")


def check_hit(hit, phase, segment, driver, command, view, start, nested):
    name = ("FiveDrive-1/"+PARTS[driver] if nested else PARTS[driver+"_link"])+"-1"
    index = int(driver=="right")
    need(hit["phase"]==phase and type(hit["segment"]) is int and hit["segment"]==segment and hit["driver"]==driver
         and hit["ok"] is True and hit["name"]==name and number(hit["command_deg"])==command
         and hit["file"]==name.split("/")[-1][:-2]+".SLDPRT"
         and abs(number(hit["start_deg"])-start["angles"][index])<1e-6,
         "unverified component pick")
    path, rect = hit["pixels"],view["rect"]
    need(len(path)==21 and path[0]==hit["xy"], "incomplete pointer path")
    u,v = [q*view["scale"] for q in view["c"][:2]]
    for k,xy in enumerate(path):
        need(len(xy)==2 and all(type(z) is int and 3<=z<limit-3 for z,limit in zip(xy,rect[2:])),
             "pointer outside viewport")
        angles = list(start["angles"])
        angles[index] += command*k/20
        if nested:
            x,y = kin["advance"](kin["DEFAULT"][driver],angles[index],24)
        else:
            q = solve(*angles)
            theta = q["link_deg"][index]
            rail = kin["advance"](q[driver+"_elbow"],theta,44)
            x,y = kin["advance"](rail,theta+90,-5 if index else 5)
        need(max(abs(xy[0]-u-x*view["px"]), abs(xy[1]-v+(y-60)*view["px"]))<=.50001,
             "pointer path does not project onto intended material")


def check_view(window,view,phase):
    rect = window["rect"]
    need(view["phase"]==phase and rect==view["rect"] and len(rect)==4 and rect[:2]==[0,0]
         and 320<=rect[2]<32768 and 240<=rect[3]<32768 and window["child"] is window["sized"] is True
         and window["pid"]==window["owner"]==window["ownFrame"]>0
         and window["tid"]==window["frameThread"]>0 and window["hwnd"] and window["frame"]
         and window["hwnd"]!=window["frame"], "wrong viewport")
    c, scale, px = view["c"],number(view["scale"]),number(view["px"])
    need(scale>0 and px>0 and abs(c[0]*scale-rect[2]/2)<1e-6 and abs(c[1]*scale-rect[3]/2)<5
         and abs((view["xAxis"][0]-c[0])*scale/10-px)<1e-6
         and abs(view["xAxis"][1]-c[1])<1e-6 and abs(view["yAxis"][0]-c[0])<1e-6
         and abs((c[1]-view["yAxis"][1])*scale/10-px)<1e-6, "invalid viewport scale")


def assess(five,events,mode):
    need(mode in ("five-build","five-verify"), "motion is only recorded on build or verification")
    g = five["geometry"]
    kin["parameters"](g)
    need(g==kin["DEFAULT"],"trace dimensions differ from native design")
    def select(k):
        return [e["details"] for e in events if e["stage"]==k]
    for key,stage in (("samples","five_sample"),("snapshots","five_snapshot"),("interference","five_interference")):
        need(five[key]==select(stage), "summary disagrees with events: "+key)
    sample, snap, checks = (five[k] for k in ("samples","snapshots","interference"))
    views, windows, hits = (select(s) for s in ("five_viewport","view_window","five_hit"))
    count = sum(map(len,PLAN.values()))
    residuals = select("five_residual")
    need(len(sample)==len(residuals)==count*len(STEPS)+2 and len(snap)==len(views)==len(windows)==2
         and len(checks)==count+2 and len(hits)==count,
         "missing or duplicate motion evidence")
    need(windows[0]["pid"]==windows[1]["pid"] and windows[0]["frame"]==windows[1]["frame"], "changed host window")
    wanted = []
    for phase, plan in PLAN.items():
        wanted += ["five_snapshot","view_window","five_viewport","five_sample","five_residual","five_interference"]
        for _ in plan:
            wanted += ["five_hit"] + ["five_sample","five_residual"]*len(STEPS) + ["five_interference"]
        wanted.append("five_after_motion")
    stages = set(wanted)
    actual = [e["stage"] for e in events if e["stage"] in stages]
    need(actual==wanted, "misordered motion events")
    # No hidden solve or change of document inside a drag.
    for first,last in zip([i for i,e in enumerate(events) if e["stage"]=="five_snapshot"],
                          [i for i,e in enumerate(events) if e["stage"]=="five_after_motion"]):
        for i in range(first,last):
            e = events[i]
            if e["stage"]=="rebuild":
                doc = "FiveRigid" if events[first]["details"]["phase"]=="rigid" else "FiveBar"
                need(e["details"]["ok"] is True and type(e["details"]["pending"]) is int
                     and e["details"]["pending"]==0 and e["details"]["doc"] in (doc,doc+".SLDASM")
                     and events[i-1]["stage"]=="five_residual" and events[i-1]["details"]["step"]=="released"
                     and events[i+1]["stage"]=="five_sample" and events[i+1]["details"]["step"]=="rebuilt",
                     "unexpected rebuild")
            else:
                need(e["stage"] in stages, "unexpected action within motion capture")
                if e["stage"]=="five_residual" and e["details"]["step"]=="released":
                    need(events[i+1]["stage"]=="rebuild", "missing release rebuild")
    frames, segments = [], []
    si = ci = hi = 0
    for idx,(phase,plan) in enumerate(PLAN.items()):
        check_view(windows[idx],views[idx],phase)
        first = sample[si]
        check_snap(snap[idx],first,phase,select("five_after_motion")[idx])
        for seg,(driver,cmd) in enumerate((("none",0),)+plan):
            nested = cmd==-8
            start = frames[-1] if seg else None
            if seg:
                check_hit(hits[hi],phase,seg,driver,cmd,views[idx],start,nested)
                hi += 1
            for step in STEPS if seg else ("initial",):
                item = sample[si]
                si += 1
                target = cmd*int(step[5:])/20 if step.startswith("held_") else cmd
                need(item["phase"]==phase and item["flexible"] is (phase=="flexible")
                     and type(item["segment"]) is int and item["segment"]==seg
                     and item["driver"]==driver and item["step"]==step and number(item["command_deg"])==target,
                     "segment, driver or command mismatch")
                prior = start if nested and phase=="flexible" and step!="rebuilt" else None
                state = frame(item["poses"],g,prior=prior)
                r = residuals[si-1]
                need(r["phase"]==phase and type(r["segment"]) is int and r["segment"]==seg and r["step"]==step and
                     0<=number(r["max_mm"]) and abs(r["max_mm"]-state["max_component_mm"])<1e-9,
                     "reported residual differs from transformed joints")
                frames.append(state)
            if not seg:
                need(math.dist(frames[-1]["angles"],kin["INITIAL"])<ANGLE_TOL, "wrong reopened initial pose")
            else:
                segments.append(check_segment(phase,driver,cmd,start,frames[-6:],nested))
            q = checks[ci]
            ci += 1
            need(q["phase"]==phase and all(type(q[k]) is int for k in ("segment","count","returned"))
                 and q["segment"]==seg and q["count"]==q["returned"]==0
                 and q["coincidence"] is q["subassemblies"] is False,"interference or incomplete coverage")
    pair = [next(s for s in segments if s["phase"]=="flexible" and s["driver"]==d and s["target"]=="coupler")
            for d in ("left","right")]
    independent = [sine(pair[0][key],pair[1][key]) for key in ("measured_deg","tip_delta_mm")]
    need(min(independent)>.05,"dependent input or output directions")
    rigid = 1 + len(PLAN["rigid"])*len(STEPS)
    solved = [f for f in frames if not f["delay"]]
    delayed = [f for f in frames if f["delay"]]
    return dict(samples=len(sample), rigid_samples=rigid, flexible_samples=len(sample)-rigid,
                interference_samples=ci, hits=hi, solved_samples=len(solved), delayed_samples=len(delayed),
                segments=segments, max_closure_mm=max(f["closure_mm"] for f in frames),
                max_pivot_mm=max(f["pivot_mm"] for f in frames),
                max_prediction_mm=max(f["prediction_mm"] for f in frames),
                max_cross_level_mm=max(f["cross_level_mm"] for f in frames),
                max_solved_cross_level_mm=max(f["cross_level_mm"] for f in solved),
                max_solved_prediction_mm=max(f["prediction_mm"] for f in solved),
                rigid_drift_deg=max(math.dist(f["angles"],frames[0]["angles"]) for f in frames[:rigid]),
                min_abs_parallel_sine=min(abs(f["parallel"]) for f in solved),
                min_abs_serial_sine=min(abs(s) for f in solved for s in f["serial"]),
                min_abs_det_mm2_per_rad2=min(abs(f["determinant"]) for f in solved),
                input_span_sine=independent[0], output_span_sine=independent[1],
                input_rank=2, planar_mobility=2, analytical_rejections=kin["reject_examples"]())


def verify(five,events,mode):
    """Validate observations only. This function neither starts nor certifies a CAD session."""
    try:
        return assess(five,events,mode)
    except (TypeError,KeyError,IndexError,OverflowError,ZeroDivisionError,AttributeError) as exc:
        raise ValueError("invalid five-bar evidence") from exc
