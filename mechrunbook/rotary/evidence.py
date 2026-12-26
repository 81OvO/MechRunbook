"""Recompute poses, mate ownership, contact and declared parameter changes."""
from math import atan2, degrees
from pathlib import PureWindowsPath
import re

from ..api import digest
from ..sweep import fields, require, scalar, seq, vec
from .design import FRAME, OLD, LEVER, TOP, LINKS, ROLES, end_gap, pose, span


class Fault(ValueError):
    pass


def check(ok, message):
    if not ok:
        raise Fault(message)


def near(x,y,eps=1e-5):
    return abs(scalar(x,1e12)-y)<=eps


def vector(actual, expected, eps=1e-5):
    return type(actual) is list and len(actual)==len(expected) and all(
        near(x,y,eps) for x,y in zip(actual,expected))


def matrix(design, values, fixed=False):
    m = vec(values,16)
    angle = 0. if fixed else degrees(atan2(m[1],m[0]))
    check(vector(values,pose(design,angle,fixed),1e-6), "non-rigid or displaced pivot pose")
    return angle


def trial(design, item, phase, sign, back, snapshot=None):
    fields(item, "phase sign back begun ended samples source"+(" file links" if snapshot else ""))
    if snapshot:
        file=OLD if phase=="original" else LEVER
        parts={p["file"]:p for p in snapshot["components"]}
        check(item["file"]==file and digest(item["links"])==digest(snapshot["links"]),
              "changed occurrence or post-drag mates")
    require(item["source"]=="drag_api" and item["phase"]==phase and type(item["sign"]) is int and
            item["sign"]==sign and item["back"] is back, "drag class, phase or sequence mismatch")
    check(item["begun"] is True and item["ended"] is True, "drag lifecycle incomplete")
    rows = seq(item["samples"],5,100)
    check([x["step"] for x in rows] == ["initial"]+["held"]*(len(rows)-3)+["released","rebuilt"],
          "missing drag, release or rebuild")
    limit,saved = design["half_angle_deg"],design["saved_deg"]
    start,end = (sign*limit,saved) if back else (saved,sign*limit)
    direction = -sign if back else sign
    angles,commands,errors,gaps = [],[],[],[]
    for row in rows:
        extra=" phase file sign back arm_id frame_id arm_fixed frame_fixed gap_minus_mm gap_plus_mm span_mm"
        fields(row,"step command_deg reply pose ground angle_deg"+(extra if snapshot else ""))
        matrix(design,row["ground"],True)
        angle = matrix(design,row["pose"])
        command = scalar(row["command_deg"])
        expected = max(-limit,min(limit,command))
        check(near(row["angle_deg"],angle,1e-6) and abs(angle)<=limit+.02, "angle readback or stop violation")
        if snapshot:
            check(row["phase"]==phase and row["file"]==file and row["back"] is back and
                  type(row["sign"]) is int and row["sign"]==sign and row["arm_fixed"] is False and
                  row["frame_fixed"] is True and type(row["arm_id"]) is type(row["frame_id"]) is int and
                  row["arm_id"]==parts[file]["occurrence"] and row["frame_id"]==parts[FRAME]["occurrence"],
                  "wrong drag role, grounding or occurrence")
            check(near(row["span_mm"],span(design,angle),.0001) and
                  all(near(row[k],end_gap(design,angle,side),.002) and row[k]>=-.02
                      for k,side in (("gap_minus_mm",-1),("gap_plus_mm",1))),
                  "travel span or physical stop readback mismatch")
        if row["step"]=="held":
            check(0 < (command-commands[-1])*direction <= 3.00001, "missing or reversed drag increment")
            check(type(row["reply"]) is bool and (row["reply"] or abs(command)>=limit-1e-6),
                  "interior drag refused")
            prior=max(-limit,min(limit,commands[-1]))
            check((expected-prior)*direction<=.03 or (angle-angles[-1])*direction>0,
                  "missed directional progress")
        else:
            check(row["reply"] is None and (not commands or near(command,commands[-1])),
                  "unexpected drag response")
        gap = min(end_gap(design,angle,k) for k in (-1,1))
        check(gap>=-.02, "physical end stop penetrated")
        errors.append(abs(angle-expected))
        gaps.append(gap)
        angles.append(angle)
        commands.append(command)
    check(abs(angles[0]-start)<=.03 and near(commands[0],angles[0]) and max(errors)<=.03 and
          max(angles[-3:])-min(angles[-3:])<=.01 and abs(angles[-1]-end)<=.03,
          "missed motion, release drift or rebuild drift")
    if not back:
        held = commands[1:-2]
        check(any(near(q,end) for q in held) and sum(q*sign>limit+1e-6 for q in held)>=3
              and near(held[-1],end+6*sign) and abs(gaps[-1])<=.05, "insufficient stop or overtravel evidence")
        if snapshot:
            check(all(any(near(q,end+sign*step) for q in held) for step in (-1,-.25,.4,3,6))
                  and abs(end_gap(design,angles[-1],sign))<=.05, "wrong stop or missing staged overpush")
    return dict(phase=phase,sign=sign,back=back,begin_deg=angles[0],end_deg=angles[-1],
                held_count=len(rows)-3,max_error_deg=max(errors),minimum_stop_gap_mm=min(gaps),
                overpush_deg=max(0.,max(map(abs,commands))-limit))


def motion(design, trials, phases, snapshots=None):
    order = [(phase,sign,back) for phase in phases for sign in (1,-1) for back in (False,True)]
    check(len(trials)==len(order),"missing direction, return or relocation trial")
    summary = [trial(design,item,*spec,snapshot=snapshots[spec[0]] if snapshots else None)
               for item,spec in zip(trials,order)]
    for i in range(1,len(summary)):
        if summary[i]["phase"]==summary[i-1]["phase"]:
            check(near(summary[i]["begin_deg"],summary[i-1]["end_deg"],1e-5),
                  "discontinuity between native drags")
    return summary


def local(path):
    require(type(path) is str and re.fullmatch(r"[A-Za-z]:\\[^\x00-\x1f]*",path), "absolute recorded path required")
    p=PureWindowsPath(path)
    require(str(p)==path and ".." not in p.parts and all(not re.search(r'[<>:"|?*]|[ .]$',s)
            for s in p.parts[1:]), "noncanonical recorded path")
    return p


def assembly(design, reference, row, phase):
    prior = phase in ("original","before_change")
    lever = OLD if prior else LEVER
    root = local(row["path"]).parent
    check(local(row["path"])==root/TOP and root.name==("relocated" if phase=="relocated" else "models")
          and root.parent.name=="lab" and row["read_only"] is (phase in ("original","saved","relocated"))
          and row["pending"]==0, "wrong assembly or pending rebuild")
    parts = {i["file"]:i for i in seq(row["components"],2,2)}
    check(set(parts)=={FRAME,lever} and parts[FRAME]["id"]!=parts[lever]["id"] and
          parts[FRAME]["occurrence"]!=parts[lever]["occurrence"], "wrong occurrence set")
    for key,part in parts.items():
        fixed=key==FRAME
        target=reference["bodies"][key]
        check(local(part["path"])==local(part["model"])==root/key and part["grounded"] is fixed and
              type(part["status"]) is int and part["status"] in ((3,) if fixed else (2,3)) and
              type(part["occurrence"]) is int and type(part["id"]) is str and part["id"] and
              all(part[k] is False for k in ("virtual_part","hidden","suppressed","nested")) and
              type(part["suppression"]) is int and part["suppression"] in (2,3) and part["config"]
              and part["role"]==ROLES[key] and part["revision"]==design["revision"] and
              near(part["volume_mm3"],target["volume_mm3"],.02), "reference, issue, volume or constraint mismatch")
        check(near(matrix(design,part["pose"],fixed),0 if fixed else design["saved_deg"],.0001),
              "nonzero saved pose changed")
        cylinders=part["cylinders_mm"]
        check(len(cylinders)==len(target["cylinders_mm"]) and
              all(sum(vector(v,c) for v in cylinders)==1 for c in target["cylinders_mm"]),
              "stop, journal or bore signature changed")
    links={i["name"]:i for i in seq(row["links"],3,3)}
    refs={i["name"]:i["entries"] for i in seq(row["refs"],3,3)}
    check(links.keys()==LINKS.keys()==refs.keys() and len({x["id"] for x in links.values()})==3,
          "mate identity mismatch")
    for name,link in links.items():
        check(link["assembly"]==TOP and link["type"]==LINKS[name] and link["locked"] is False
              and sorted(link["files"])==sorted(parts) and link["refs"]==[parts[f]["id"] for f in link["files"]]
              and refs[name]==[dict(owner=o,matched=True,type=t) for o,t in zip(link["refs"],link["entity_types"],strict=True)]
              and all(x["matched"] is True for x in refs[name]), "stale, re-locked or misbound mate")
    bounds=row["bound"]
    check(bounds["advanced"] is True and vector([bounds["min_mm"],bounds["max_mm"]],reference["span_mm"],.0001)
          and near(bounds["distance_mm"],reference["saved_span_mm"],.001), "distance mate limits or saved span changed")
    return root,links


def part(design,reference,item):
    key=item["file"]
    target=reference["bodies"][key]
    t=design["thickness_mm"]
    depth=t+(.5 if item["phase"]=="trial" else 0)
    spans=list(target["spans_mm"])
    if key!=FRAME:
        spans[-1]=depth
    features=item["features"]
    check([x["name"] for x in features]==target["features"] and all(x["type"] for x in features) and
          len({x["id"] for x in features})==len(features) and item["role"]==ROLES[key] and
          item["revision"]==design["revision"] and vector(item["spans_mm"],spans) and
          near(item["volume_mm3"],target["volume_mm3"]*depth/t,.02), "part feature or trial geometry mismatch")
    equations=item["equations"]
    if key==FRAME:
        check(not equations and item["dimension"] is item["depth_mm"] is None,"unexpected base linkage")
        return
    check(len(equations)==2 and near(item["depth_mm"],depth),"missing linked thickness")
    for i,e in enumerate(equations):
        check(e["index"]==i==e["status"] and e["global"] is (i==0), "unresolved gauge equation")
        check(near(e["value"],depth),"equation value or millimetre unit mismatch")
    lhs="@".join(item["dimension"].split("@")[:2])
    global_expression=re.sub(r"\s+","",equations[0]["expression"])
    assignment=re.sub(r"\s+","",equations[1]["expression"])
    numeric=re.fullmatch(r'"MR_Gauge"=([0-9]+(?:[.,][0-9]+)?)mm',global_expression,re.IGNORECASE)
    check(lhs.endswith("@MR_Plate") and numeric and near(float(numeric[1].replace(",",".")),depth) and
          assignment=='"'+lhs+'"="MR_Gauge"', "unexpected gauge relationship")


def raw_trace(measured, events):
    """Reconcile ordered component, mate, limit and sample diagnostics before accepting a receipt."""
    stages={"rotary","rotary_sample","rotary_component","rotary_reference","rotary_bound"}
    expected=[]
    for entry in measured:
        row=entry["data"]
        if entry["kind"]=="assembly":
            phase=row["phase"]
            expected.extend(["rotary_component",dict(phase=phase,component=c)] for c in row["components"])
            expected.extend(["rotary_reference",dict(phase=phase,name=link["name"],**ref)]
                            for link in row["refs"] for ref in link["entries"])
            expected.append(["rotary_bound",dict(phase=phase,bound=row["bound"])])
        if entry["kind"]=="drag":
            expected.extend(["rotary_sample",sample] for sample in row["samples"])
        expected.append(["rotary",entry])
    actual=[[e["stage"],e["details"]] for e in events if e["stage"] in stages]
    check(digest(expected)==digest(actual),"rotary diagnostics or motion trace disagree")


def records(design,reference,events,issue):
    def rows(kind):
        return [r["data"] for r in events if r["kind"]==kind]
    expected = [(FRAME,"built"),(FRAME,"reopened")]
    expected.extend((file,phase) for file in (OLD,LEVER) for phase in ("linked","trial","restored","reopened"))
    expected = (expected if issue else [])+[(file,phase) for phase in ("saved","relocated") for file in (FRAME,LEVER)]
    check([(r["file"],r["phase"]) for r in rows("part")]==expected, "incomplete part or parameter history")
    sweep=["assembly","interference"]+["drag","interference"]*4
    order=(["part"]*10+sweep+["assembly"]+["invalidated"]*3+["assembly"] if issue else [])
    order+=2*(["part","part"]+sweep)
    check([e["kind"] for e in events]==order,"incomplete or reordered issue trace")
    feature_map={}
    for r in rows("part"):
        part(design,reference,r)
        check(r["features"]==feature_map.setdefault(r["file"],r["features"]),
              "feature identity changed across edit or reopening")
    phases=(["original","before_change","repaired"] if issue else [])+["saved","relocated"]
    snapshots=rows("assembly")
    check([a["phase"] for a in snapshots]==phases, "missing assembly history")
    stages={a["phase"]:assembly(design,reference,a,a["phase"]) for a in snapshots}
    root,links=stages["saved"]
    check(all(stages[s][0]==root for s in phases[:-1]) and stages["relocated"][0]==root.parent/"relocated" and
          links==stages["relocated"][1], "relocation or mate continuity mismatch")
    if issue:
        old=stages["original"][1]
        check(old==stages["before_change"][1] and stages["repaired"][1]==links and
              rows("invalidated")==[old[k] for k in ("MR_Travel","MR_AxialSeat","MR_AxisPin")],
              "missing invalidation, retained old link or inconsistent repair")
    else:
        check(not rows("invalidated"),"unexpected repair in read-only operation")
    tests=rows("interference")
    exercised=(["original"] if issue else [])+["saved","relocated"]
    check([i["phase"] for i in tests]==[phase for phase in exercised for _ in range(5)] and
          all(t["count"]==t["returned"]==0 and t["coincidence"] is False for t in tests),
          "missing or adverse native interference check")
    return dict(trials=motion(design,rows("drag"),exercised,{s["phase"]:s for s in snapshots}),
                measured_phases=exercised,
                constraint_reports={a["phase"]:{p["file"]:p["status"] for p in a["components"]} for a in snapshots},
                snapshots=len(snapshots),interference_checks=len(tests),
                replacement_rebound=issue,observed_invalidations=len(rows("invalidated")),
                parameter_trials=2 if issue else 0)

