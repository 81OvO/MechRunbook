"""Relocated references, occurrence identity and parts-only bill checks."""
from collections import Counter
from pathlib import PureWindowsPath
import re

from ..sw.package import _valid_name
from ..sw.validation import fields, require, number
from ..verification.inputs import rows


def text(value):
    require(type(value) is str and value.strip() and len(value) <= 512 and value.isprintable(),
            "expected a nonempty printable string")
    return value


def integer(n, low=1, high=2**32-1):
    require(type(n) is int and low <= n <= high, "expected an integer in range")
    return n


def flag(value):
    require(type(value) is bool, "expected a boolean flag")
    return value


def name(value, suffix):
    require(_valid_name(value) and value.lower().endswith(suffix), "invalid document name")
    return value


def path(value):
    # Match recorded local paths lexically. Never dereference a request path.
    raw = text(value).replace("/",chr(92))
    p = PureWindowsPath(raw)
    require(re.fullmatch(r"[A-Za-z]:",p.drive) and p.is_absolute() and str(p) == raw
            and len(p.parts) > 1 and all(_valid_name(k) for k in p.parts[1:]),
            "expected an absolute canonical local Windows path")
    return p


def refs(pair):
    a,b = rows(pair,"references",2,2)
    require(text(a) != text(b), "expected two different occurrences")
    return tuple(sorted((a,b)))


def intent(plan):
    fields(plan,"assembly","drawing","pdf","ground","drivers","dof","pins","edit","tolerance_mm",
           "tolerance_deg","min_motion_deg",*(["auxiliary"] if type(plan) is dict and "auxiliary" in plan else []))
    name(plan["assembly"],".sldasm")
    name(plan["drawing"],".slddrw")
    name(plan["pdf"],".pdf")
    aux = rows(plan.get("auxiliary",[]),"auxiliary",0,32)
    for file in aux:
        name(file,(".sldasm",".sldprt",".slddrw",".pdf"))
    require(len(set(aux)) == len(aux) and not set(aux).intersection([plan[k] for k in ("assembly","drawing","pdf")]),
            "auxiliary files must be distinct")
    text(plan["ground"])
    expected = plan["edit"]
    fields(expected,"file","feature","nominal_mm","trial_mm")
    name(expected["file"],".sldprt")
    text(expected["feature"])
    for key in ("nominal_mm","trial_mm"):
        number(expected[key],key,1e-8,1e6)
    dof = integer(plan["dof"],1,12)
    drivers = rows(plan["drivers"],"drivers",dof,dof)
    require(len({text(d) for d in drivers}) == dof and plan["ground"] not in drivers,"invalid drive axes")
    number(plan["tolerance_mm"],"position tolerance",1e-9,1)
    tol = number(plan["tolerance_deg"],"angular tolerance",1e-9,1)
    require(number(plan["min_motion_deg"],"minimum travel",1e-8,170) > tol,"travel must exceed tolerance")
    pins = {}
    for pin in rows(plan["pins"],"pins",1,64):
        fields(pin,"mate","refs","xy_mm")
        k = text(pin["mate"])
        require(k not in pins,"duplicate pin name")
        pins[k] = refs(pin["refs"])
        for xy in rows(pin["xy_mm"],"xy_mm",2,2):
            for value in rows(xy,"coordinates",2,2):
                number(value,"pin coordinate",-1e6,1e6)
    return pins


def _bill(stage, leaves, add):
    add(flag(stage["native_bom"]),"native_bom")
    observed,items,parts = Counter(),set(),set()
    for row in rows(stage["bom"],"bom",0,128):
        fields(row,"item","part","quantity","role","instances")
        item = integer(row["item"])
        part,role = name(row["part"],".sldprt"),text(row["role"])
        ids = [text(i) for i in rows(row["instances"],"instances",0,128)]
        add(item not in items and part not in parts,"duplicate_row")
        add(integer(row["quantity"],0) == len(ids) > 0,"quantity")
        for key in ids:
            add(leaves.get(key) == (part,role),"bom_identity")
        observed.update(ids)
        items.add(item)
        parts.add(part)
    add(observed == Counter(leaves.keys()),"bom_occurrences")
    return sorted((r["item"],r["part"],r["role"],r["quantity"],sorted(r["instances"])) for r in stage["bom"])


def session(stage, plan, pins, add):
    fields(stage,"root","pid","job","strict","plugin","files","config","instances","mates","views",
           "native_bom","bom","reopened")
    root = path(stage["root"])
    integer(stage["pid"])
    text(stage["job"])
    flag(stage["strict"])
    add(not flag(stage["plugin"]),"plugin")
    files = stage["files"]
    require(type(files) is dict and len(files) <= 256,"expected a document manifest")
    for k,v in files.items():
        name(k,(".sldasm",".sldprt",".slddrw",".pdf"))
        require(re.fullmatch(r"[a-f0-9]{64}",text(v)),"expected lowercase SHA-256")
    require(len({k.casefold() for k in files}) == len(files),"ambiguous file name")
    instances = stage["instances"]
    require(type(instances) is dict and len(instances) <= 64,"expected an occurrence map")
    leaves,models = {},{}
    for key,row in instances.items():
        fields(row,"path","role")
        require(all(_valid_name(s) for s in text(key).split("/")),"invalid occurrence path")
        actual = path(row["path"])
        file = name(actual.name,(".sldasm",".sldprt"))
        add(actual.parent == root and file in files and file != plan["assembly"],"reference")
        if file.lower().endswith(".sldprt"):
            leaves[key] = file,text(row["role"])
        else:
            require(row["role"] is None,"assembly role must be null")
        models[key] = file
    require(len({k.casefold() for k in instances}) == len(instances),"ambiguous instance name")
    add(2 <= len(leaves) <= 24,"leaf_count")
    for key,file in models.items():
        parent = key.rpartition("/")[0]
        if parent:
            add(parent in models and parent not in leaves,"parent")
        if key not in leaves:
            add(any(k.startswith(key+"/") for k in models),"empty_subassembly")
            add(file not in [models.get("/".join(key.split("/")[:i])) for i in range(1,key.count("/")+1)],
                "recursive_subassembly")
    aux = set(plan.get("auxiliary",[]))
    main = {plan["assembly"],plan["drawing"],plan["pdf"]} | set(models.values())
    add(set(files) == main | aux and not main.intersection(aux),"inventory")
    add(plan["ground"] in leaves and set(plan["drivers"]) <= leaves.keys(),"intent")
    add({k for pair in pins.values() for k in pair} == leaves.keys(),"pin_coverage")

    mates,hinges = {},{}
    for m in rows(stage["mates"],"mates",0,256):
        fields(m,"name","kind","refs","healthy","locked")
        k,kind,pair = text(m["name"]),text(m["kind"]),refs(m["refs"])
        add(k not in mates,"duplicate_mate")
        add(set(pair) <= leaves.keys(),"mate_reference")
        add(kind in ("concentric","coincident"),"mate_kind")
        add(flag(m["healthy"]),"mate_health")
        add(not flag(m["locked"]),"locked")
        if kind == "concentric":
            hinges[k] = pair
        else:
            add(pair in pins.values(),"alignment")
        mates[k] = kind,pair
    add(hinges == pins,"pin_mates")

    config,views = text(stage["config"]),{}
    for view in rows(stage["views"],"views",0,128):
        fields(view,"name","path","config","visible","stale")
        k = text(view["name"])
        add(k not in views,"duplicate_view")
        add(path(view["path"]) == root/plan["assembly"] and text(view["config"]) == config,"drawing_reference")
        visible,stale = flag(view["visible"]),flag(view["stale"])
        add(visible and not stale,"view_state")
        views[k] = view["config"]
    add(bool(views),"missing_view")
    bill = _bill(stage,leaves,add)
    return dict(root=root,leaves=leaves,models=models,mates=mates,views=views,bill=bill)


def edit(record, leaves, plan, add):
    expected,tol = plan["edit"],plan["tolerance_mm"]
    fields(record,"file","feature","dimension","samples")
    part = name(record["file"],".sldprt")
    feature,dimension = text(record["feature"]),text(record["dimension"])
    add(any(f == part for f,role in leaves.values()),"edit.file")
    add((part,feature) == (expected["file"],expected["feature"]),"edit.target")
    add(dimension.count("@") == 1 and dimension.split("@")[1] == feature,"edit.dimension")
    samples = rows(record["samples"],"edit samples",3,5)
    for row in samples:
        fields(row,"mm","mm3","rebuilt")
        number(row["mm"],"depth",1e-8,1e6)
        number(row["mm3"],"volume",1e-8,1e15)
        add(flag(row["rebuilt"]),"edit.rebuild")
    nominal,trial = samples[:2]
    add(abs(nominal["mm"]-expected["nominal_mm"]) <= tol and
        abs(trial["mm"]-expected["trial_mm"]) <= tol,"edit.command")
    dv = trial["mm3"]-nominal["mm3"]
    dx = trial["mm"]-nominal["mm"]
    vtol = 1e-6*nominal["mm3"]
    add(abs(dx)>tol,"edit.unchanged")
    add(abs(dv)>vtol and dx*dv>0,"edit.solid_response")
    for v in samples[2:]:
        add(abs(v["mm"]-nominal["mm"]) <= tol and abs(v["mm3"]-nominal["mm3"]) <= vtol,"edit.restore")
    return dict(file=part,feature=feature,dimension=dimension,delta_mm=dx,delta_mm3=dv,
                states=len(samples),volume_tolerance_mm3=vtol)
