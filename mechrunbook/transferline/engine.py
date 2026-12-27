"""Offline transfer, pressure, check and discharge with a one-pitch handoff."""
from fractions import Fraction
from math import ceil

from .. import __version__, pressline
from ..cell.checks import Audit
from ..machine.graph import digest
from . import envelopes, power, timing


def flow(spec, station, cycle, audit):
    events = []
    expected = station["flow"]["records"]
    observed = spec["handoffs"]
    period = cycle["period_s"]
    buffers = {}
    for lane in ("OK", "NG"):
        spec_lane = spec["buffers"][lane]
        needed = ceil(Fraction(str(spec_lane["hold_s"])) / Fraction(str(period)))
        buffers[lane] = dict(required_slots=needed, **spec_lane)
        if needed > spec_lane["slots"]:
            audit.add("buffer_capacity", lane=lane, required_slots=needed, slots=spec_lane["slots"])
    blocked = bool(audit.issues)
    if len(expected) != len(observed):
        audit.add("handoff_count", expected=len(expected), supplied=len(observed))
        blocked = True
    counts = dict(OK=0, NG=0, withheld=0)
    for index, part in enumerate(expected):
        record = observed[index] if index < len(observed) else {}
        for key in ("inlet", "probe", "outlet", "lane", "clear"):
            value = record.get(key)
            required = (part["decision"] if key == "lane" else True if key == "clear" else part["id"])
            if value is None:
                audit.add("handoff_unknown", "UNVERIFIED", part=part["id"], channel=key)
                blocked = True
            elif required is not None and value != required:
                audit.add("handoff_mismatch", part=part["id"], channel=key, expected=required, actual=value)
                blocked = True
        if not part["decision"]:
            blocked = True
        state = "withheld" if blocked else part["decision"]
        counts[state] += 1
        t = index * period
        events.append(dict(id=part["id"], state=state, decision=part["decision"], entry_s=t,
                           takeover_s=t + cycle["phases_s"]["close"][1],
                           release_s=t + cycle["phases_s"]["open"][1],
                           scanned_s=t + cycle["read_s"][1], discharge_pitch=index + 2,
                           confirmed_s=None if blocked else t + period + cycle["previous_exit_s"]))
    return dict(records=events, counts=counts, complete=not blocked, buffers=buffers,
                elapsed_s=events[-1]["confirmed_s"] if not blocked else None,
                model="Scheduled times. Confirmed only through the first unresolved or failed record.")


def run(request):
    timing.validate(request)
    gate = request["station"]
    station = pressline.run(gate)
    audit = Audit()
    audit.issues.extend(station["issues"])
    cycle = timing.schedule(request, station, audit)
    stops = timing.stopping(request, cycle, audit)
    sweep = envelopes.inspect(request, cycle, stops, audit)
    drives, supply = power.evaluate(request, station, cycle, audit)
    service = station["service"]
    last = max(service["latest_stop_s"], max(b["stop_s"] for b in stops.values()))
    if last > gate["service"]["isolate_s"]:
        audit.add("service_before_stop", latest_stop_s=last)
    trace = flow(request, station, cycle, audit)
    grade = audit.grade()
    return dict(schema=1, version=__version__, revision=gate["revision"], units=gate["units"],
                source_sha256=gate["source_sha256"], input_sha256=digest(request),
                requirements_sha256=digest(dict(line=request["requirements"], station=gate["requirements"])),
                status="FAIL" if grade == "FAIL" else "UNVERIFIED", screening_status=grade,
                issues=audit.issues, station=station, cycle=cycle, stops=stops, sweep=sweep,
                drives=drives, flow=trace, service=dict(service, line_latest_stop_s=last), power=supply,
                load_path=dict(rated=station["load_path"], trip=station["faults"]["force_trip"]["load_path"],
                               vertical_reaction_from_jaws_N=station["handling"]["vertical_reaction_from_jaws_N"]),
                native_status="NOT_RUN", engineering_release=False, manufacturing_release=False,
                safety_release=False, production_release=False,
                limits=["Conditional motion and drive model. Belt interiors and external feeder/sink omitted.",
                        "Box envelope overlap is a risk, not proof of solid penetration.",
                        "Specified stop instants only. Other failures, response laws and hardware untested.",
                        "Press path uses simple supports, without joint or preload verification.",
                        "Scanner records and service conditions supplied. No PLC, equipment or safety validation."])
