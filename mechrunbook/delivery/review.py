"""Reconcile reported delivery records. No filesystem access and no native verification."""
from ..api import digest
from ..sw.validation import fields, require
from .motion import motion
from .records import edit, intent, session


def check(request):
    """Review two independent readbacks of a flat document set and nested planar assembly."""
    fields(request,"schema","model","basis","intent","edit","motion","issue","reopen")
    require(type(request["schema"]) is int and request["schema"] == 1 and request["model"] == "planar_delivery",
            "expected schema 1 and planar_delivery")
    require(request["basis"] in ("controlled","reported","synthetic"),"invalid recording basis")
    plan = request["intent"]
    pins = intent(plan)
    failed,unresolved = [],[]

    def add(ok,key):
        if not ok and key not in failed:
            failed.append(key)

    snapshots = []
    for k in ("issue","reopen"):
        stage = request[k]
        snapshots.append(session(stage,plan,pins,lambda ok,name:add(ok,k+"."+name)))
        if not stage["strict"]:
            unresolved.append(k+".strict_exit")
    a,b = snapshots
    x,y = request["issue"],request["reopen"]
    add(not a["root"].is_relative_to(b["root"]) and not b["root"].is_relative_to(a["root"]),"migration.root")
    add(x["pid"] != y["pid"] and x["job"].casefold() != y["job"].casefold(),"migration.session")
    differences = sorted(k for k in x["files"].keys() | y["files"].keys() if x["files"].get(k) != y["files"].get(k))
    add(not differences,"migration.hashes")
    for k in ("leaves","models","mates","views","bill"):
        add(a[k] == b[k],"migration."+k)
    change = edit(request["edit"],a["leaves"],plan,add)
    if change["states"] != 5:
        unresolved.append("edit.reopening")
    trace = motion(request["motion"],plan,a["leaves"],x,y,add)
    screening = "FAIL" if failed else ("UNVERIFIED" if unresolved else "PASS")
    return dict(schema=1,model=request["model"],basis=request["basis"],input_sha256=digest(request),
                screening_status=screening,status="FAIL" if failed else "UNVERIFIED",failed=failed,unresolved=unresolved,
                files=len(x["files"]),changed_files=differences,parts=len(a["leaves"]),mates=len(a["mates"]),
                views=len(a["views"]),bom_rows=len(a["bill"]),edit=change,motion=trace,
                native_status="NOT_RUN",manual_drag_verified=False,engineering_release=False)
