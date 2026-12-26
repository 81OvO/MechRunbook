"""Press station, transport and service model. No live controls or CAD."""
from .. import __version__
from ..cell.checks import Audit
from ..machine.graph import digest
from . import sweep
from .mechanics import handling, interfaces, load_path
from .spec import validate
from .trajectory import braking, cycle


def faults(spec, nominal, audit):
    stops = braking(spec, nominal, audit)
    cfg, req, plan = spec["faults"], spec["requirements"], spec["plan"]
    delay = cfg["delay_s"]
    rate = max(cfg["trip_rise_N_s"], plan["load_N_s"])
    peak = req["trip_N"] + rate * delay
    release = delay + peak / plan["unload_N_s"]
    if release > req["max_release_s"]:
        audit.add("slow_relief", actual_s=release, limit_s=req["max_release_s"])
    local = Audit()
    path = load_path(spec, peak, local)
    for issue in local.issues:
        audit.add("trip_load", detail=issue)
    return dict(stops=stops, force_trip=dict(peak_N=peak, release_s=release, load_path=path,
                quarantine=True, production_resumed=False),
                model="Single failures. Delay bound at continued acceleration or force rise before response.")


def service(spec, nominal, branches, audit):
    s = spec["service"]
    last_stop = max([branches["force_trip"]["release_s"],
                     *(row["stop_s"] for row in branches["stops"].values())])
    if not (last_stop <= s["isolate_s"] <= s["measure_s"] <= s["access_s"] < s["reset_s"]):
        audit.add("service_sequence", latest_stop_s=last_stop)
    for name in ("empty", "isolated", "restrained", "manual_reset"):
        if s[name] is not True:
            audit.add("service_permit", "UNVERIFIED" if s[name] is None else "FAIL", permit=name)
    residual = max(0, s["energy_J"] - s["drain_W"] * max(0, s["measure_s"] - s["isolate_s"]))
    limit = spec["requirements"]["max_residual_J"]
    if s["measured_J"] is None:
        audit.add("missing_energy", "UNVERIFIED")
    elif s["measured_J"] > limit:
        audit.add("measured_energy", actual_J=s["measured_J"], limit_J=limit)
    if residual > limit:
        audit.add("stored_energy", residual_J=residual, limit_J=limit)
    return dict(residual_J=residual, measured_J=s["measured_J"], latest_stop_s=last_stop,
                access=sweep.access(spec, nominal, audit), production_resumed=False,
                setup="Separate isolated service study. Recovery from a jam to this state is not simulated.")


def reading(req, part, audit):
    """A supplied bad reading or route remains visible after an earlier halt."""
    key, value = part["id"], part["hold_N"]
    row = dict(id=key, decision=None, state="waiting", start_s=None, end_s=None)
    if value is None:
        audit.add("missing_force", "UNVERIFIED", part=key)
        return row
    low, high = req["accept_N"]
    lo = value - part["uncertainty_N"]
    hi = value + part["uncertainty_N"]
    row.update(interval_N=[lo, hi])
    if value >= req["trip_N"]:
        audit.add("overforce", part=key, observed_N=value)
    elif hi >= req["trip_N"]:
        audit.add("uncertain_overforce", "UNVERIFIED", part=key)
    elif low <= lo and hi <= high:
        row.update(decision="OK")
    elif hi < low or lo > high:
        row.update(decision="NG")
    else:
        audit.add("uncertain_force", "UNVERIFIED", part=key)
    if row["decision"]:
        if part["lane"] is None:
            audit.add("unconfirmed_lane", "UNVERIFIED", part=key)
        elif part["lane"] != row["decision"]:
            audit.add("wrong_lane", part=key, expected=row["decision"], recorded=part["lane"])
    return row


def trace(spec, nominal, audit):
    """Classify synthetic force intervals. Any failed or ambiguous handoff latches a halt."""
    period = nominal["period_s"]
    report = []
    blocked = bool(audit.issues)
    halt = "preflight" if blocked else None
    counts = dict(OK=0, NG=0, quarantine=0, waiting=0)
    for index, part in enumerate(spec["parts"]):
        row = reading(spec["requirements"], part, audit)
        if halt is None:
            row.update(start_s=index * period, state="quarantine")
            if row["decision"] and row["decision"] == part["lane"]:
                row.update(state=part["lane"], end_s=(index + 1) * period)
            if row["state"] == "quarantine":
                halt = part["id"]
        counts[row["state"]] += 1
        report.append(row)
    return dict(records=report, counts=counts, halt=halt, complete=halt is None,
                simulated_elapsed_s=len(report) * period if halt is None else None)


def run(request):
    """Evaluate one station variant and its finite list of serial dispositions."""
    validate(request)
    audit = Audit()
    req = request["requirements"]
    lo, hi = req["accept_N"]
    if not lo <= req["force_N"] <= hi:
        audit.add("setpoint", force_N=req["force_N"], window_N=[lo, hi])
    interface = interfaces(request, audit)
    nominal = cycle(request, interface, audit)
    path = load_path(request, req["force_N"], audit)
    transport = handling(request, audit)
    branches = faults(request, nominal, audit)
    geometry = sweep.review(request, nominal, branches["stops"], audit)
    access = service(request, nominal, branches, audit)
    flow = trace(request, nominal, audit)
    grade = audit.grade()
    return dict(schema=1, version=__version__, revision=request["revision"], units=request["units"],
                status="FAIL" if grade == "FAIL" else "UNVERIFIED", screening_status=grade, issues=audit.issues,
                source_sha256=request["source_sha256"], requirements_sha256=digest(req), input_sha256=digest(request),
                interfaces=interface, cycle=nominal, load_path=path, handling=transport, sweep=geometry,
                faults=branches, service=access, flow=flow, engineering_release=False, manufacturing_release=False,
                production_release=False, safety_release=False, native_status="NOT_RUN",
                limits=["Conditional single-piece model. Other machines, feeders and outlet clearing are external.",
                        "Motion ends at first contact. Force mode is prescribed, with no rigid interference.",
                        "Simple support reactions exclude weight and preload. Actual stiffness and attachment need review.",
                        "Continuous geometry covers the declared translating envelopes and single stop branches only.",
                        "Permits and scalar readings are supplied snapshots. No PLC, latch or safety validation."])
