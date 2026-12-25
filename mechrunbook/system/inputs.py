"""Validate explicit system boundaries and finite review workloads."""
import json
import re

from ..solid.spec import fields, require
from ..verification.inputs import number, rows

MODULE = {"revision", "box_mm", "hazards", "remove_after", "ports", "pools", "time_factor"}
ID = re.compile("[A-Za-z][A-Za-z0-9_-]{0,47}")


def _name(value):
    require(type(value) is str and ID.fullmatch(value), "invalid system identifier")
    return value


def _text(value, size=128):
    require(type(value) is str and 0 < len(value) <= size and value.isprintable()
            and value.strip() == value, "expected printable text without outer whitespace")


def _names(items):
    require(len({_name(x).casefold() for x in items}) == len(items), "duplicate identifier ignoring case")


def _table(obj, lo, hi):
    require(type(obj) is dict and lo <= len(obj) <= hi, f"expected {lo} to {hi} named entries")
    _names(obj)
    return obj.items()


def _list(items, lo=0, hi=64):
    _names(rows(items, "identifiers", lo, hi))


def _positive(value):
    number(value, "positive quantity", 1e-9, 1e9)


def _vector(vector, count=3):
    for x in rows(vector, "vector", count, count):
        number(x, "coordinate", -1e9, 1e9)


def _box(box):
    _vector(box, 6)
    require(all(lo < hi for lo, hi in zip(box[:3], box[3:])), "empty or inverted envelope")


def _module(obj):
    fields(obj, MODULE)
    _text(obj["revision"])
    _box(obj["box_mm"])
    _list(obj["hazards"])
    _list(obj["remove_after"])
    _positive(obj["time_factor"])
    for _, supply in _table(obj["pools"], 0, 32):
        fields(supply, {"unit", "capacity"})
        _text(supply["unit"])
        _positive(supply["capacity"])
    for _, port in _table(obj["ports"], 0, 64):
        fields(port, {"role", "standard", "version", "xyz_mm", "axis", "unit", "value", "pool"})
        for key in ("standard", "version", "unit"):
            _text(port[key])
        require(port["role"] in ("provide", "require"), "unknown port role")
        _positive(port["value"])
        _vector(port["xyz_mm"])
        _vector(port["axis"])
        require(any(port["axis"]), "zero port axis")
        if port["pool"] is not None:
            _name(port["pool"])


def _task_table(spec):
    resources = set()
    for _, task in _table(spec["tasks"], 1, 128):
        fields(task, {"module", "start_s", "duration_s", "after", "resources"})
        require(_name(task["module"]) in spec["modules"], "unknown task module")
        number(task["start_s"], "start time", 0, 1e9)
        _positive(task["duration_s"])
        _list(task["after"], 0, 128)
        require(set(task["after"]) <= spec["tasks"].keys(), "unknown predecessor")
        _list(task["resources"], 1, 16)
        resources.update(task["resources"])
    _names(resources)
    goals = spec["performance"]
    fields(goals, {"max_cycle_s", "units_per_cycle", "availability", "min_units_h"})
    _positive(goals["max_cycle_s"])
    _positive(goals["min_units_h"])
    number(goals["availability"], "availability", 1e-9, 1)
    number(goals["units_per_cycle"], "units per cycle", 1, 1e9, integer=True)


def _service(spec):
    for _, obstacle in _table(spec["obstacles"], 0, 64):
        _box(obstacle)
    steps = 0
    for _, job in _table(spec["service"], 1, 32):
        fields(job, {"target", "isolated", "steps"})
        require(_name(job["target"]) in spec["modules"], "unknown service target")
        _list(job["isolated"], 0, 256)
        for step in rows(job["steps"], "steps", 1, 64):
            fields(step, {"module", "shift_mm", "clearance_mm"})
            require(_name(step["module"]) in spec["modules"], "unknown service module")
            _vector(step["shift_mm"])
            require(sum(x != 0 for x in step["shift_mm"]) == 1, "one nonzero axial translation required")
            number(step["clearance_mm"], "clearance", 0, 1e9)
            steps += 1
    return steps


def validate(data):
    fields(data, {"schema", "source", "modules", "links", "tasks", "performance",
                  "obstacles", "service", "replacements"})
    require(type(data["schema"]) is int and data["schema"] == 1, "expected schema 1")
    _text(data["source"], 4096)
    for _, module in _table(data["modules"], 2, 64):
        _module(module)
    for _, link in _table(data["links"], 1, 256):
        fields(link, {"from", "to", "position_tol_mm", "angle_tol_deg"})
        for port in (link["from"], link["to"]):
            require(type(port) is str and port.count(".") == 1, "expected module.port")
            for name in port.split("."):
                _name(name)
        number(link["position_tol_mm"], "position tolerance", 0, 1e9)
        number(link["angle_tol_deg"], "direction tolerance", 0, 90)
    _task_table(data)
    steps = _service(data)
    for _, replacement in _table(data["replacements"], 1, 16):
        fields(replacement, {"module", "base_revision", "patch"})
        target = _name(replacement["module"])
        require(target in data["modules"], "unknown replacement module")
        _text(replacement["base_revision"])
        fields(replacement["patch"], {"revision"}, MODULE-{"revision"})
        _module(data["modules"][target] | replacement["patch"])
    work = steps * (len(data["modules"])+len(data["obstacles"])) * (len(data["replacements"])+1)
    require(work <= 100000, "more than 100000 service comparisons")
    raw = json.dumps(data, allow_nan=False, ensure_ascii=False, sort_keys=True).encode("utf-8")
    require(len(raw) <= 1048576, "normalized system exceeds 1 MiB")
    return json.loads(raw)
