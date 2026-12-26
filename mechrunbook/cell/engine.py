"""Station flow and independent disruption branches over a qualified reference pitch."""
from .. import __version__, cycle
from ..machine.graph import digest
from .checks import Audit, drills, reference
from .flow import Flow
from .spec import parse


def run(request):
    """Solve without files. Distinguish a closed offline calculation from field qualification."""
    ref=parse(request)
    audit=Audit()
    req,plan=request["requirements"],request["plan"]
    original=plan["cycle"]
    evaluation=cycle.run(original)
    windows,resources=reference(req,ref,evaluation,audit)
    flow=Flow(request,ref,windows,audit)
    if not audit.issues:
        flow.run()
    branches=drills(request,ref,evaluation,windows,flow.pitches,audit)
    screen=audit.grade()
    basis={key:value for key,value in original.items() if key not in ("events","faults")}
    frozen=dict(revision=request["revision"],requirements=req,hardware=basis,pending=request["pending"])
    return dict(schema=1,version=__version__,revision=request["revision"],basis=original["basis"],
                source=original["source"],status="FAIL" if screen=="FAIL" else "UNVERIFIED",
                screening_status=screen,issues=audit.issues,requirements_sha256=digest(frozen),
                batch_sha256=digest(request["batches"]),plan_sha256=digest(plan),input_sha256=digest(request),
                windows_s={job:[float(a),float(b)] for job,(a,b) in windows.items()},
                reservations=resources,flow=flow.summary(),drills=branches,cycle=evaluation,
                pending=request["pending"],native_status="NOT_RUN",engineering_release=False,
                manufacturing_release=False,safety_release=False,production_release=False,
                limits=["The nominal cycle repeats at a fixed pitch. Empty stations retain their reservation.",
                        "The lot trace is synthetic or supplied. Sampled readings do not prove continuous limits.",
                        "Each fault drill branches independently from indexed station occupancy.",
                        "Real stops, isolation, tooling, sensors, transport, guarding and output require validation."])

