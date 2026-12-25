"""Normalize the immutable study before identifying any editable inputs."""
import json
from math import prod

from .. import artifacts
from ..agent.cli import _convert
from ..concept.inputs import _check_technical_text, text
from ..design.engine import _normalize as normalize_design
from ..machine.bundle import LIMIT, normalize as normalize_graph
from ..machine.expressions import PATH, number
from ..machine.graph import encode, plan
from ..optimize.cli import _Integer, _Real
from ..solid.spec import fields, require


def read(path):
    raw = artifacts._read(path, LIMIT)
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs,
                      parse_int=_Integer, parse_float=_Real, parse_constant=artifacts._float)


def _bounded(value):
    require(abs(number(value)) <= 1e100 and not 0 < abs(value) < 1e-100, "out of range")
    return value


def _course_text(value):
    if type(value) is dict:
        for name, item in value.items():
            _check_technical_text(name)
            _course_text(item)
    elif type(value) is list:
        for item in value:
            _course_text(item)
    elif type(value) is str:
        # The dollar prefix on a graph reference is part of its syntax.
        if value.startswith("=") or PATH.fullmatch(value):
            value = PATH.sub(lambda m:m[0][1:], value)
        _check_technical_text(value)


def normalize(request):
    required = {"schema", "source", "domains", "calculation"}
    linked = type(request) is dict and ("assembly" in request or "sheets" in request)
    fields(request, required | ({"assembly", "sheets"} if linked else set()))
    graph = normalize_graph(request["calculation"])
    plan(graph)
    body = dict(schema=request["schema"], calculation=graph)
    if linked:
        body = normalize_design(dict(body, assembly=request["assembly"], sheets=request["sheets"]))
    spec = _convert(dict(body, source=request["source"], domains=request["domains"]))
    require(type(spec["schema"]) is int and spec["schema"] == 1, "expected schema 1")
    if graph["mode"] == "course":
        _course_text(spec)
    text(spec["source"], 4096)
    domains = spec["domains"]
    require(type(domains) is dict and 1 <= len(domains) <= 16 and domains.keys() <= graph["inputs"].keys(),
            "expected 1 to 16 existing adjustable scalar inputs")
    for name, axis in domains.items():
        fields(axis, {"unit", "source", "values", "scale"})
        text(axis["source"])
        text(axis["unit"], 48)
        require(_bounded(axis["scale"]) > 0, "positive scale required")
        values = axis["values"]
        require(type(values) is list and 2 <= len(values) <= 64, "expected 2 to 64 discrete values")
        baseline = _bounded(graph["inputs"][name])
        require(len({_bounded(v) for v in values}) == len(values) and baseline in values,
                "each domain must contain its baseline and no duplicates")
    count = prod(len(axis["values"]) for axis in domains.values())
    require(count <= 4096 and count*(len(graph["nodes"])+len(graph["checks"])) <= 131072,
            "combination or evaluation limit exceeded")
    raw = encode(spec)
    require(len(raw) <= LIMIT, "normalized study exceeds 4 MiB")
    return json.loads(raw)
