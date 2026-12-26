"""Reference-cycle binding, periodic holds and empty-line tooling changes."""
from ..cycle.recovery import Recovery
from .quality import qualify
from .spec import q


class Audit:
    def __init__(self):
        self.issues=[]

    def add(self,code,status="FAIL",**detail):
        self.issues.append(dict(code=code,status=status,**detail))

    def grade(self):
        if any(row["status"]=="FAIL" for row in self.issues):
            return "FAIL"
        return "UNVERIFIED" if self.issues else "PASS"


def reserve(holds,windows,period):
    # For recurring [start,end) holds the peak always occurs at a start or at zero.
    intervals=[(windows[r["first"]][0],windows[r["last"]][1]+q(r["tail_s"])) for r in holds]
    phases={a%period for a,b in intervals}|{q(0)}
    peak,at=max((sum((t-a)//period-(t-b)//period for a,b in intervals),-t) for t in phases)
    return dict(peak=peak,phase_s=float(-at),intervals_s=[[float(a),float(b)] for a,b in intervals])


def reference(req,ref,cycle,audit):
    """Resolve exact times only when the complete single-cycle simulation succeeded."""
    raw=cycle["nominal"]
    if raw["screening_status"]!="PASS":
        for label,status in (("failed","FAIL"),("pending","UNVERIFIED")):
            for issue in raw[label]:
                audit.add("cycle_blocked",status,issue=issue)
        return {},{}
    t=ref["events"][-1]["at_s"]
    if t>q(req["takt_s"]):
        audit.add("takt_limit",actual_s=float(t),limit_s=req["takt_s"])
    position={name:axis["home_mm"] for name,axis in ref["axes"].items()}
    windows={}
    for event in ref["events"]:
        if event["op"] not in ("move","process"):
            continue
        key=event["id"]
        press_rules=[row["channels"][key] for row in req["recipes"].values()
                     if key in row["channels"] and row["channels"][key]["type"]=="press"]
        if event["op"]=="move":
            axis=event["axis"]
            travel=abs(position[axis]-event["target_mm"])
            dt=travel/event["speed_mm_s"]
            if any(not q(channel["low_mm"])<=travel<=q(channel["high_mm"]) for channel in press_rules):
                audit.add("stroke_window",job=key,travel_mm=float(travel))
            if any(q(channel["max_force_N"])>event["load_N"] for channel in press_rules):
                audit.add("uncovered_press_load",job=key)
            position[axis]=event["target_mm"]
        else:
            if press_rules:
                audit.add("press_requires_axis",job=key)
            dt=event["duration_s"]
        windows[key]=(event["at_s"],event["at_s"]+dt)
        for name,value in sorted((req["permits"]|req["interlocks"].get(key,{})).items()):
            if event["requires"].get(name) is not value:
                audit.add("unwatched_permit",job=key,sensor=name)
    for name,x in position.items():
        if x!=ref["axes"][name]["home_mm"]:
            audit.add("axis_not_repeatable",axis=name)
    def sequence(jobs):
        for first,last in zip(jobs,jobs[1:]):
            if windows[first][1]>windows[last][0]:
                audit.add("work_order",before=first,after=last)
    sequence(req["index"])
    sequence(req["barrier"])
    for station in req["stations"]:
        sequence([req["index"][-1],*station["jobs"],req["barrier"][0]])
    reservations={}
    for name,spec in sorted(req["resources"].items()):
        if any(any(a>b for a,b in zip(windows[r["first"]],windows[r["last"]])) for r in spec["holds"]):
            audit.add("reversed_reservation",resource=name)
            continue
        values=reserve(spec["holds"],windows,t)
        reservations[name]=dict(values,capacity=spec["capacity"])
        if values["peak"]>spec["capacity"]:
            audit.add("periodic_capacity",resource=name,**reservations[name])
    return windows,reservations


def interrupted_axes(ref,at,audit):
    """Evaluate an actual process interruption, independently of scripted maintenance drills."""
    branch=Recovery(ref,dict(kind="trip",at_s=at))
    moving=branch.prefix.velocity
    positions=branch.prefix.position
    axes={}
    for name,v in sorted(moving.items()):
        settings=ref["axes"][name]
        advance=v*(settings["delay_s"]+settings["stop_s"]/2)
        job=next(key for key,row in branch.prefix.active.items() if row["axis"]==name)
        target=next(event["target_mm"] for event in ref["events"] if event.get("id")==job)
        passed=(positions[name]+advance-target)*v>0
        axes[name]=dict(job=job,velocity_mm_s=float(v),at_interrupt_mm=float(positions[name]),
                        signed_coast_mm=float(advance),predicted_mm=float(positions[name]+advance),
                        programmed_mm=float(target),past_programmed_endpoint=passed)
        if passed:
            audit.add("unassessed_endpoint_overrun","UNVERIFIED",axis=name,job=job)
    if moving:
        branch.inject()
        if branch.stop_time is not None:
            branch.advance(branch.stop_time)
        for problem in branch.failed:
            audit.add("interruption_braking",issue=problem)
        for problem in branch.pending:
            audit.add("interruption_prefix","UNVERIFIED",issue=problem)
    else:
        branch.stop_time=at
    return dict(at_pitch_s=float(at),moving=axes,active_jobs=list(branch.prefix.active),
                stopped_at_pitch_s=float(branch.stop_time) if branch.stop_time is not None else None,
                initial_positions_mm={k:float(x) for k,x in positions.items()},
                events=branch.events,reset_verified=False,process_motion_verified=False,
                scope="Modeled linear axes only. Timed process envelopes have no braking model.")


def initial(tools,required,audit):
    for where,row in sorted(required.items()):
        status,reason=qualify(tools.get(where),row)
        if reason:
            audit.add(reason,status,location=where)


def changeover(ref,actions,installed,required,available_s,outlet_clear_s):
    """Reuse the isolation and reset state machine at the end of a completed, empty pitch."""
    check=Audit()
    start=ref["events"][-1]["at_s"]
    state=Recovery(ref,dict(kind="trip",at_s=start))
    if state.prefix.active or state.prefix.velocity or state.prefix.failed or state.prefix.pending:
        check.add("not_stationary")
    # This is a planned static stop. No counterfactual axis trip is injected.
    state.stop_time=start
    state.record("empty_line")
    current={k:v["part"] for k,v in installed.items()}
    checked={}
    last=q(0)
    for event in actions:
        last=q(event["at_s"])
        op=event["op"]
        if state.reset:
            check.add("reset_must_end_trace")
            break
        if last<available_s:
            check.add("residual_occupation",available_s=float(available_s))
            break
        if op in ("open_guard","service") and last<outlet_clear_s:
            check.add("outlet_not_empty",available_s=float(outlet_clear_s))
            break
        state.advance(start+last)
        if op in ("fit","check"):
            where=event["location"]
            if not state.in_service or not all(e["verified"] and e["isolated"] for e in state.energy.values()):
                check.add("tooling_without_isolation",location=where)
            elif op=="fit":
                current[where]=event["part"]
                checked.pop(where,None)
            else:
                tool=event["tool"]
                if tool["part"]!=current.get(where):
                    check.add("tool_not_installed",location=where)
                status,reason=qualify(tool,required[where])
                if reason:
                    check.add(reason,status,location=where)
                checked[where]=tool
            state.record(op,location=where,tool=current.get(where))
        else:
            item=dict(event,at_s=start+last)
            if op=="verify" and item["measured_J"] is not None:
                item["measured_J"]=q(item["measured_J"])
            state.act(item)
        if state.failed or state.pending or check.issues:
            break
    for issue in state.failed:
        check.add("unsafe_changeover",issue=issue)
    for issue in state.pending:
        check.add("changeover_unverified","UNVERIFIED",issue=issue)
    if not check.issues:
        if not state.reset or not state.serviced:
            check.add("missing_manual_reset")
        for where in sorted(required.keys()-checked.keys()):
            check.add("unqualified_tool","UNVERIFIED",location=where)
    return dict(status=check.grade(),issues=check.issues,duration_s=float(last),events=state.events,
                manual_reset=state.reset,automatic_restart=False,measured_tools=checked),last


def drills(spec,ref,cycle,windows,pitches,audit):
    plan,req=spec["plan"],spec["requirements"]
    results={}
    if not req["drills"]:
        audit.add("no_fault_drill","UNVERIFIED")
    for event in ref["faults"]:
        name=event["id"]
        rule=req["drills"][name]
        test=plan["containment"][name]
        history=cycle["faults"][name]
        local=Audit()
        t=event["at_s"]
        row=pitches.get((test["batch"],test["pitch"]))
        expected=None
        if rule["kind"]!=event["kind"]:
            local.add("wrong_fault_mode")
        if windows and not windows[rule["job"]][0]<t<windows[rule["job"]][1]:
            local.add("fault_misses_job")
        if row is None or not windows:
            local.add("no_reachable_pitch","UNVERIFIED")
        elif row["stop_time"] is not None and row["stop_time"]<=t:
            local.add("prefix_stopped","UNVERIFIED")
        else:
            owners={station["id"]:station["jobs"] for station in req["stations"]}
            members=row["members"]
            dispatched=row["routed_at"] is not None and row["routed_at"]<t
            if not any(rule["job"] in owners[station] for station in members):
                local.add("fault_misses_workpiece")
            expected=sorted(value for station,value in members.items()
                            if not (station==req["stations"][-1]["id"] and dispatched))
            if not expected or expected!=sorted(test["quarantine"]):
                local.add("containment_mismatch",expected=expected,actual=test["quarantine"])
        for key,status in (("failed","FAIL"),("pending","UNVERIFIED")):
            for item in history[key]:
                local.add("recovery",status,reason=item)
        if history["screening_status"]=="PASS" and not (history["manual_reset"] and
                history["service_completed"] and not history["automatic_restart"] and
                not history["production_resumed"] and history["ending"]=="READY"):
            local.add("restart_interlock")
        for item in local.issues:
            audit.add("drill",item["status"],id=name,issue=item)
        results[name]=dict(status=local.grade(),issues=local.issues,expected_quarantine=expected,
                           batch=test["batch"],pitch=test["pitch"],at_s=float(t),
                           absolute_s=None if row is None else float(row["start"]+t),
                           stop_positions_mm=history["stop_positions_mm"],ending=history["ending"])
    return results

