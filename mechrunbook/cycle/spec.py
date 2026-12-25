"""Closed event vocabulary. Parse decimal times and sizes as exact fractions."""
from copy import deepcopy
import re

from ..solid.spec import require
from ..verification.inputs import fields, number, rational, rows


def _name(key):
    require(type(key) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,47}", key),
            "expected ASCII ID starting with a letter, up to 48 characters")
    return key


def _different(keys):
    require(len({_name(k).casefold() for k in keys}) == len(keys), "duplicate or ambiguous identifier")


def _map(mapping, name, minimum, maximum):
    require(type(mapping) is dict and minimum <= len(mapping) <= maximum,
            f"expected {minimum} to {maximum} entries for {name}")
    _different(mapping)


def _q(value, name, minimum=0):
    return rational(number(value, name, minimum, 1e9))


def _signal(value):
    require(value is None or type(value) is bool, "signal value must be boolean or null")


def _timeline(events, previous, name):
    for row in events:
        require(type(row) is dict, name + " requires event objects")
        t = _q(row.get("at_s"), "at_s")
        require(t >= previous, name + " times must be nondecreasing")
        row["at_s"] = previous = t


def _hardware(req):
    lim = req["limits"]
    fields(lim, "limits", "cycle_s", "max_power_W", "max_air_NL_min", "max_stop_s")
    for key in lim:
        lim[key] = _q(lim[key], key, 1e-9 if key in ("cycle_s", "max_stop_s") else 0)
    _map(req["axes"], "axes", 1, 32)
    for key, axis in req["axes"].items():
        require(type(axis) is dict, "expected axis object")
        axis.setdefault("delay_s", 0)
        fields(axis, key, "min_mm", "max_mm", "home_mm", "end_mm", "max_speed_mm_s",
               "max_load_N", "power_W", "air_NL_min", "stop_s", "delay_s")
        for k in axis:
            low = -1e9 if k in ("min_mm", "max_mm", "home_mm", "end_mm") else (
                1e-9 if k in ("max_speed_mm_s", "max_load_N", "stop_s") else 0)
            axis[k] = _q(axis[k], k, low)
        require(axis["min_mm"] < axis["max_mm"] and all(
            axis["min_mm"] <= axis[k] <= axis["max_mm"] for k in ("home_mm", "end_mm")),
            "axis home and end must be within travel")
    _map(req["sensors"], "sensors", 1, 64)
    for value in req["sensors"].values():
        _signal(value)
    _map(req["energies"], "energies", 1, 16)
    for key, energy in req["energies"].items():
        fields(energy, key, "initial_J", "drain_W", "limit_J")
        for k in energy:
            energy[k] = _q(energy[k], k, 0 if k == "limit_J" else 1e-9)
        require(energy["initial_J"] > energy["limit_J"], "residual energy limit must be below initial energy")


def _events(req):
    events = rows(req["events"], "events", 3, 512)
    _timeline(events, 0, "events")
    jobs, references = [], []
    for i, row in enumerate(events):
        op = row.get("op")
        if op in ("start", "end"):
            fields(row, op, "at_s", "op")
            require(i == (0 if op == "start" else len(events)-1), "start first and end last")
        elif op == "signal":
            fields(row, op, "at_s", "op", "sensor", "value")
            require(_name(row["sensor"]) in req["sensors"], "unknown sensor")
            _signal(row["value"])
        elif op in ("move", "process"):
            args = ("axis", "target_mm", "speed_mm_s", "load_N") if op == "move" else (
                "duration_s", "power_W", "air_NL_min")
            fields(row, op, "at_s", "op", "id", "requires", "after", "zones", *args)
            jobs.append(_name(row["id"]))
            for name in ("after", "zones"):
                _different(rows(row[name], name, 0, 64))
            references.extend(row["after"])
            _map(row["requires"], "requires", 0, 64)
            for key, value in row["requires"].items():
                require(key in req["sensors"] and type(value) is bool, "expected named boolean permit")
            for key in args:
                if key == "axis":
                    require(_name(row[key]) in req["axes"], "unknown axis")
                else:
                    low = -1e9 if key == "target_mm" else (1e-9 if key in ("duration_s", "speed_mm_s") else 0)
                    row[key] = _q(row[key], key, low)
        else:
            raise ValueError("unknown cycle event")
    _different(jobs)
    require(set(references) <= set(jobs), "unknown predecessor")
    require(events[0]["op"] == "start" and events[0]["at_s"] == 0 and events[-1]["op"] == "end"
            and events[-1]["at_s"] > 0 and jobs, "expected start at zero, work, and end")


def _faults(req):
    faults = rows(req["faults"], "faults", 0, 32)
    for fault in faults:
        fields(fault, "fault", "id", "kind", "at_s", "actions")
        require(fault["kind"] in ("guard_open", "estop", "trip"), "unknown fault kind")
        fault["at_s"] = _q(fault["at_s"], "fault time")
        require(fault["at_s"] <= req["events"][-1]["at_s"], "fault outside cycle")
        actions = rows(fault["actions"], "fault actions", 0, 128)
        _timeline(actions, fault["at_s"], "fault actions")
        for row in actions:
            op = row.get("op")
            if op in ("isolate", "drain", "verify", "restore"):
                fields(row, op, "op", "at_s", "energy", *(("measured_J",) if op == "verify" else ()))
                require(_name(row["energy"]) in req["energies"], "unknown energy source")
                if op == "verify" and row["measured_J"] is not None:
                    row["measured_J"] = _q(row["measured_J"], "measured_J")
            elif op == "reset":
                fields(row, op, "op", "at_s", "manual")
                require(type(row["manual"]) is bool, "reset.manual must be boolean")
            elif op in ("open_guard", "close_guard", "service", "leave", "clear", "start"):
                fields(row, op, "op", "at_s")
            else:
                raise ValueError("unknown recovery action")
    _different([row["id"] for row in faults])


def parse(request):
    fields(request, "cycle", "schema", "basis", "source", "limits", "axes", "sensors", "energies", "events", "faults")
    require(type(request["schema"]) is int and request["schema"] == 1, "expected cycle schema 1")
    require(request["basis"] in ("assumed", "documented"), "expected assumed or documented basis")
    source = request["source"]
    require(type(source) is str and source.strip() and source.isprintable() and len(source) <= 1024,
            "cycle requires printable source")
    req = deepcopy(request)
    _hardware(req)
    _events(req)
    _faults(req)
    # Preserve event order but make diagnostic order independent of JSON key order.
    for name in ("axes", "sensors", "energies"):
        req[name] = dict(sorted(req[name].items()))
    for row in req["events"]:
        if "requires" in row:
            row["requires"] = dict(sorted(row["requires"].items()))
    return req
