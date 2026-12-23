"""Patch declared mates on an immutable baseline and stage copies for the native host."""
from copy import deepcopy
from hashlib import sha256
import re

from .files import copy_set, read_set
from .mates import MATE_LIMIT, _encode, _read_local, _result, _validate, _digest
from .validation import fields, identifier, local, new_output, require

COMMANDS = {"mate-edit": "sw mate-edit SPEC --model DIR --names FILE --patch FILE --out NEW_DIR (offline staging)",
            "mate-patch": "sw mate-patch SPEC --patch FILE [--out NEW_DIR] (offline draft)"}


def mate_patch(request, patch):
    """Leave the source untouched. Replace operations keep their mate IDs."""
    _validate(request)
    require(request["operation"] == "assemble", "assembly baseline required")
    fields(patch,"schema","remove","replace","add")
    require(type(patch["schema"]) is int and patch["schema"] == 1, "expected patch schema 1")
    old = {m["id"]:m for m in request["mates"]}
    touched, changes = set(), {}
    for op in ("remove","replace","add"):
        rows = patch[op]
        require(type(rows) is list and len(rows)<=MATE_LIMIT, "expected operation list")
        for row in rows:
            require(op=="remove" or type(row) is dict, "expected complete mate")
            key = identifier(row if op=="remove" else row.get("id"))
            require(key.casefold() not in touched, "conflicting changes for "+key)
            require((key in old)==(op!="add"), "absent or duplicate mate "+key)
            require(op!="replace" or row!=old[key], "unchanged replacement "+key)
            touched.add(key.casefold())
            changes[key]=op
    require(touched, "empty patch")
    kept = [v for k,v in old.items() if k not in changes]
    result=deepcopy(dict(request, mates=kept+patch["replace"]+patch["add"]))
    _validate(result)
    _encode(result)
    # Surface intentional lock transitions separately from general replacement
    # operations. These are declarations, never evidence of a native lock.
    locks = {label:[m["id"] for m in recipe["mates"] if m["kind"]=="concentric_locked"]
             for label,recipe in (("before",request),("after",result))}
    return _result("mate-patch","DRAFT",request=result,changes=changes,rotation_locks=locks,
                   retained=[r["id"] for r in kept],references_verified=False)


def validate_edit(job):
    """Return both recipe views. The edit description cannot introduce a filesystem path."""
    require(type(job) is dict and "edit" in job and job.get("operation")=="assemble","expected edit job")
    target={k:v for k,v in job.items() if k!="edit"}
    require("source_dir" not in target and target["operation"]=="assemble", "expected staged assembly")
    instances,_=_validate(target)
    e=job["edit"]
    fields(e,"before","files","names")
    source=dict(target,mates=e["before"])
    _validate(source)
    require(type(e["names"]) is dict and e["names"].keys()==instances.keys(), "wrong instance map")
    seen=set()
    for key,name in e["names"].items():
        stem=instances[key]["file"][:-7]
        require(type(name) is str and re.fullmatch(re.escape(stem)+r"-[1-9][0-9]{0,8}",name)
                and name.lower() not in seen, "wrong occurrence name for "+key)
        seen.add(name.lower())
    expected={p["file"] for p in job["parts"]}|{job["name"]+".SLDASM"}
    require(type(e["files"]) is dict and set(e["files"])==expected, "wrong assembly set")
    for digest in e["files"].values():
        _digest(digest)
    for p in job["parts"]:
        require("sha256" not in p or e["files"][p["file"]]==p["sha256"],"part digest mismatch")
    prior={m["id"]:m for m in source["mates"]}
    final={m["id"]:m for m in target["mates"]}
    require(prior!=final, "no change")
    require(len({k.casefold() for k in set(prior)|set(final)})==len(set(prior)|set(final)),
            "case-only mate alias")
    return source,target


def mate_edit(request, model, names, patch, out):
    """Prepare a new job containing a full assembly copy. No CAD access."""
    diff=mate_patch(request,patch)
    target=new_output(out)
    src=local(model)
    require(not target.is_relative_to(src),"edit directory must be separate from the baseline")
    job={k:v for k,v in diff["request"].items() if k!="source_dir"}
    group,size=read_set(src,job["name"]+".SLDASM",[i["file"] for i in job["parts"]])
    job["edit"]=dict(before=request["mates"],names=names,files={i["name"]:i["sha256"] for i in group["files"]})
    validate_edit(job)
    raw=_encode(job)
    target.mkdir(parents=True,exist_ok=False)
    copy_set(src,target/"model",group)
    artifact=target/"job.json"
    with artifact.open("xb") as f:
        f.write(raw)
    return _result("mate-edit","PREPARED",action="edit_copy",artifact=str(artifact),
                   job_sha256=sha256(raw).hexdigest(),source_files=job["edit"]["files"],
                   retained=diff["retained"],changes=diff["changes"],rotation_locks=diff["rotation_locks"],bytes=size,
                   references_verified=False,cad_started=False)


def register(sub):
    for name,desc in COMMANDS.items():
        p=sub.add_parser(name,help=desc,allow_abbrev=False)
        p.add_argument("spec")
        p.add_argument("--patch",required=True)
        p.add_argument("--out",required=name=="mate-edit")
        if name=="mate-edit":
            p.add_argument("--model",required=True)
            p.add_argument("--names",required=True)


def dispatch(args):
    spec=_read_local(args.spec)
    patch=_read_local(args.patch)
    if args.operation=="mate-edit":
        return mate_edit(spec,args.model,_read_local(args.names),patch,args.out)
    result=mate_patch(spec,patch)
    if args.out:
        dest=new_output(args.out)
        if "source_dir" in spec:
            src=local(local(args.spec).parent/spec["source_dir"])
            require(not dest.is_relative_to(src),"keep output separate")
            result["request"]["source_dir"]=str(src)
        data=_encode(result["request"])
        dest.mkdir(parents=True,exist_ok=False)
        with (dest/"request.json").open("xb") as f:
            f.write(data)
        result["artifact"]=str(dest/"request.json")
    return result
