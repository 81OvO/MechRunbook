"""Auditable two-stage reducer layout. No geometry kernel required."""
from copy import deepcopy
import re

from .. import __version__
from ..api import digest
from ..driveparts import describe
from ..solid.spec import fields, require
from .housing import housing
from .loads import analyse, transmission
from .train import rotor, skeleton

REQUIRED = {"revision","detail","power_kw","input_rpm","teeth","centres_mm","helix_deg","mount"}
OPTIONAL = {"schema","efficiency","face_width_mm","float_shim_mm"}


def _validate(request):
    fields(request, REQUIRED, OPTIONAL)
    rev = request["revision"]
    require(type(rev) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}",rev),
            "expected a short revision token")
    require(type(request.get("schema",1)) is int and request.get("schema",1) == 1, "schema 1 required")
    require(request["detail"] in ("compact","detailed"), "expected compact or detailed")
    require(request["mount"] in ("foot","flange"), "expected foot or flange")

    def number(x, name, lo, hi):
        require(type(x) in (int,float) and lo <= x <= hi, f"{name} outside [{lo}, {hi}]")

    def pair(seq, name):
        require(type(seq) is list and len(seq) == 2, "expected two entries for "+name)
        return seq

    number(request["power_kw"],"power_kw",.05,60)
    number(request["input_rpm"],"input_rpm",100,5000)
    number(request.get("float_shim_mm",.6),"float_shim_mm",.1,2)
    for name,lo,hi in (("centres_mm",70,300),("helix_deg",5,30),
                       ("face_width_mm",16,60),("efficiency",.8,1)):
        if name in request:
            for value in pair(request[name],name):
                number(value,name,lo,hi)
    for entry in pair(request["teeth"],"stages"):
        p,w = pair(entry,"teeth")
        require(type(p) is int and type(w) is int and 18 <= p <= 40 and 20 <= w <= 96 and p < w,
                "expected integer reducing pairs, pinion 18..40 and wheel 20..96")


def layout(request):
    """Compute a single parameter-driven skeleton, stock recipes and nominal load checks."""
    _validate(request)
    q = deepcopy(request)
    a,b = q["centres_mm"]
    plan = dict(tool="gearbox layout", version=__version__, schema=1, input_sha256=digest(q),
                units="mm", angle_unit="deg", axes="right handed, Y up, shafts along +Z",
                native_status="NOT_RUN", engineering_status="UNVERIFIED", engineering_release=False,
                manufacturing_release=False, safety_release=False, axis_x_mm=[0,a,a+b],
                bearing_seats=[], covers=[], mounting_holes=[], parts={}, issues=[],
                **{k:q[k] for k in REQUIRED}, **transmission(q))
    skeleton(q, plan)
    for i,x in enumerate(plan["axis_x_mm"]):
        rotor(plan, i, x)
    housing(plan)
    for name,part in plan["parts"].items():
        if part["spec"]["kind"] != "machined":
            try:
                describe(part["spec"], detail=plan["detail"])
            except ValueError as exc:
                raise ValueError(f"{name}: {exc}") from exc
    plan["analysis"] = analyse(plan, q)
    plan["issues"].extend(plan["analysis"]["issues"])
    plan.update(status="FAIL" if plan["issues"] else "SOLVED",
                screening_status="FAIL" if plan["issues"] else "PASS",
                geometry_status="NOT_RUN",
                limits=["Compact gear solids end at pitch diameter. Detailed gears use involute flanks.",
                        "Nominal fits, thread envelopes, seals and sump level. No catalogue or measured ratings.",
                        "Unloaded static clocking only. No continuous contact, insertion path or service proof."])
    return plan
