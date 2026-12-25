"""Nominal event replay and independent interruption branches."""
from .. import __version__
from .recovery import Recovery
from .replay import Replay, verdict
from .spec import parse


def run(request):
    """Replay a single prescribed cycle and each independent stop and service drill."""
    req = parse(request)
    line = Replay(req, trace=True)
    line.run()
    nominal = line.summary()
    faults = {test["id"]:Recovery(req, test).run() for test in req["faults"]}
    failed = ["nominal."+k for k in nominal["failed"]]
    pending = ["nominal."+k for k in nominal["pending"]]
    if not faults:
        pending.append("faults.not_exercised")
    for key, result in faults.items():
        failed.extend("faults."+key+"."+name for name in result["failed"])
        pending.extend("faults."+key+"."+name for name in result["pending"])
    return dict(schema=1, version=__version__, basis=req["basis"], source=req["source"],
                status="FAIL" if failed else "UNVERIFIED", screening_status=verdict(failed, pending),
                nominal=nominal, faults=faults, failed=failed, pending=pending,
                native_status="NOT_RUN", engineering_release=False, safety_release=False,
                field_checks=["physical sensor response and diagnostic coverage",
                              "measured deceleration and access distances", "stored energy and isolation evidence",
                              "fault recovery, re-homing and independent restart validation"])
