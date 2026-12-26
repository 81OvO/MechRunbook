"""Closed lot, tooling and event vocabulary for a synchronous transfer cell."""
from ..cycle.spec import _different, _map, _name, parse as cycle_parse
from ..solid.spec import fields, require
from ..verification.inputs import number, rational, rows


def q(value,low=0):
    return rational(number(value,"physical quantity",low,1e9))


def positive(x):
    return q(x,1e-9)


def signed(x):
    return q(x,-1e9)


def names(keys,n=0,limit=128):
    _different(rows(keys,"names",n,limit))
    return keys


def permits(data,sensors,n=0):
    _map(data,"permits",n,64)
    require(all(key in sensors and type(state) is bool for key,state in data.items()),"invalid sensor permit")


def _channel(row):
    require(type(row) is dict,"expected measurement channel")
    if row.get("type")=="press":
        fields(row,{"type","low_mm","high_mm","uncertainty_mm","max_force_N","force_uncertainty_N",
                    "min_peak_N","max_gap_s"})
        require(0<=q(row["min_peak_N"])<positive(row["max_force_N"]),"invalid press force window")
        q(row["force_uncertainty_N"])
        positive(row["max_gap_s"])
        positive(row["low_mm"])
    else:
        fields(row,{"type","low_mm","high_mm","uncertainty_mm"})
        require(row["type"]=="measure","unknown inspection")
    require(signed(row["low_mm"])<signed(row["high_mm"]),"empty size window")
    q(row["uncertainty_mm"])


def _reading(kind,value):
    if value is None:
        return
    if kind=="measure":
        signed(value)
        return
    last=None
    for sample in rows(value,"press samples",2,2048):
        t,x,f=rows(sample,"time, displacement, force",3,3)
        if last is not None:
            require(q(t)>last,"non-increasing sample times")
        last=q(t)
        q(x)
        q(f)


def _tool(value,nominal=False):
    fields(value,{"part","offset_mm","tolerance_mm" if nominal else "uncertainty_mm"})
    _name(value["part"])
    if nominal or value["offset_mm"] is not None:
        signed(value["offset_mm"])
    if nominal:
        positive(value["tolerance_mm"])
    elif value["uncertainty_mm"] is not None:
        q(value["uncertainty_mm"])


def _lots(spec,channels):
    recipes=spec["requirements"]["recipes"]
    _map(recipes,"recipes",1,16)
    positions=None
    required=None
    for recipe in recipes.values():
        fields(recipe,{"tools","channels"})
        _map(recipe["tools"],"tools",1,32)
        for tool in recipe["tools"].values():
            _tool(tool,True)
        _map(recipe["channels"],"channels",1,16)
        for job,channel in recipe["channels"].items():
            require(job in channels,"inspect before the final station")
            _channel(channel)
        mapping={key:v["type"] for key,v in recipe["channels"].items()}
        if positions is None:
            positions=set(recipe["tools"])
            required=mapping
        require(positions==recipe["tools"].keys() and mapping==required,
                "all recipes must identify the same tool locations and channels")
    plan=spec["plan"]
    _map(plan["tooling"],"initial tools",0,32)
    require(plan["tooling"].keys()<=positions,"unknown initial tool")
    for tool in plan["tooling"].values():
        _tool(tool)
    lot_ids,part_ids=[],[]
    for batch in rows(spec["batches"],"batches",1,16):
        fields(batch,{"id","recipe","parts"})
        lot_ids.append(batch["id"])
        require(_name(batch["recipe"]) in recipes,"unknown recipe")
        for item in rows(batch["parts"],"parts",1,256):
            fields(item,{"id","readings"})
            part_ids.append(item["id"])
            fields(item["readings"],set(required))
            for job,value in item["readings"].items():
                _reading(required[job],value)
    names(lot_ids,1,16)
    names(part_ids,1,256)
    fields(plan["routes"],set(part_ids))
    require(all(value in ("OK","NG",None) for value in plan["routes"].values()),"unknown route")
    fields(plan["changeovers"],set(lot_ids[1:]))
    return set(lot_ids),set(part_ids),positions


def _service(actions,energies,positions):
    before=q(0)
    for row in rows(actions,"maintenance actions",0,192):
        require(type(row) is dict,"expected maintenance record")
        t=q(row.get("at_s"))
        require(t>=before,"maintenance times must not decrease")
        before=t
        op=row.get("op")
        if op in ("isolate","drain","verify","restore"):
            fields(row,{"at_s","op","energy"}|({"measured_J"} if op=="verify" else set()))
            require(_name(row["energy"]) in energies,"unknown isolation source")
            if row.get("measured_J") is not None:
                q(row["measured_J"])
        elif op=="fit":
            fields(row,{"at_s","op","location","part"})
            require(_name(row["location"]) in positions,"unknown installed position")
            _name(row["part"])
        elif op=="check":
            fields(row,{"at_s","op","location","tool"})
            require(_name(row["location"]) in positions,"unknown qualified position")
            _tool(row["tool"])
        elif op=="reset":
            fields(row,{"at_s","op","manual"})
            require(type(row["manual"]) is bool,"expected manual flag")
        else:
            fields(row,{"at_s","op"})
            require(op in ("open_guard","close_guard","service","leave","clear","start"),"unknown action")


def parse(spec):
    fields(spec,{"schema","revision","requirements","batches","plan","pending"})
    require(type(spec["schema"]) is int and spec["schema"]==1,"expected cell schema 1")
    require(type(spec["revision"]) is str and 0<len(spec["revision"])<=64 and
            spec["revision"].isprintable() and spec["revision"].strip()==spec["revision"],"invalid revision")
    for text in rows(spec["pending"],"open items",0,64):
        require(type(text) is str and text.strip() and len(text)<=512,"invalid open item")
    plan=spec["plan"]
    fields(plan,{"cycle","tooling","changeovers","routes","containment"})
    ref=cycle_parse(plan["cycle"])
    req=spec["requirements"]
    fields(req,{"takt_s","index","stations","barrier","permits","interlocks","resources",
                "lanes","recipes","drills"})
    positive(req["takt_s"])
    index=names(req["index"],1)
    barrier=names(req["barrier"],1)
    jobs=[]
    for step in rows(req["stations"],"stations",2,16):
        fields(step,{"id","jobs"})
        jobs.extend(names(step["jobs"],1))
    names([s["id"] for s in req["stations"]],2,16)
    all_jobs=names(index+jobs+barrier,1,256)
    require(set(all_jobs)=={event["id"] for event in ref["events"] if "id" in event},
            "assign each scheduled job exactly once")
    permits(req["permits"],ref["sensors"],1)
    _map(req["interlocks"],"interlocks",0,256)
    for job,signals in req["interlocks"].items():
        require(job in all_jobs,"unknown interlock job")
        permits(signals,ref["sensors"],1)
        require(all(k not in req["permits"] or state==req["permits"][k] for k,state in signals.items()),
                "contradictory permits")
    _map(req["resources"],"periodic reservations",1,64)
    for resource in req["resources"].values():
        fields(resource,{"capacity","holds"})
        number(resource["capacity"],"resource capacity",1,256,integer=True)
        for entry in rows(resource["holds"],"holds",1,64):
            fields(entry,{"first","last","tail_s"})
            require(entry["first"] in all_jobs and entry["last"] in all_jobs,"unknown reserved job")
            q(entry["tail_s"])
    fields(req["lanes"],{"OK","NG"})
    for row in req["lanes"].values():
        fields(row,{"capacity","hold_s"})
        number(row["capacity"],"lane capacity",1,256,integer=True)
        positive(row["hold_s"])
    lot_ids,parts,positions=_lots(spec,set(jobs)-set(req["stations"][-1]["jobs"]))
    for trace in plan["changeovers"].values():
        _service(trace,ref["energies"],positions)
    _map(req["drills"],"drills",0,32)
    fields(plan["containment"],set(req["drills"]))
    require(set(req["drills"])=={row["id"] for row in ref["faults"]},"name every fault branch")
    for name,rule in req["drills"].items():
        fields(rule,{"job","kind"})
        require(rule["kind"] in ("estop","guard_open","trip") and rule["job"] in jobs,
                "expected fault during station operation")
        branch=plan["containment"][name]
        fields(branch,{"batch","pitch","quarantine"})
        require(_name(branch["batch"]) in lot_ids,"unknown fault batch")
        number(branch["pitch"],"fault pitch",1,512,integer=True)
        require(set(names(branch["quarantine"],0,256))<=parts,"unknown quarantined ID")
    return ref

