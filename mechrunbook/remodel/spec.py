"""Closed, bounded data schema. Input cannot select any executable or file writer."""
import math
from pathlib import PureWindowsPath
import re

from ..agent.cli import _json
from ..solid.spec import require

MAX_STEP = 32 * 1024 * 1024
MAX_JSON = 1024 * 1024
KINDS = ("plane", "hole", "boss", "slot", "cylinder")


class Refusal(Exception):
    """A well-formed change cannot be justified by the available geometry."""

    def __init__(self, code, **detail):
        self.issue = dict(code=code, **detail)
        super().__init__(code)


def check(ok, code, **detail):
    if not ok:
        raise Refusal(code, **detail)


def fields(row, required, optional=()):
    require(type(row) is dict and required <= row.keys() <= set(required).union(optional),
            "expected exactly " + ", ".join(sorted(required)) +
            (" with optional " + ", ".join(sorted(optional)) if optional else ""))


def real(x, positive=False):
    require(type(x) in (float, int) and -1e6 <= x <= 1e6 and math.isfinite(x)
            and (not positive or x >= 0.001), "bounded finite dimension in mm required")


def point(v):
    require(type(v) is list and len(v) == 3, "expected three coordinates")
    for x in v:
        real(x)


def array(v, n=64):
    require(type(v) is list and 1 <= len(v) <= n, f"expected 1 to {n} entries")


def digest(value):
    require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value), "expected lowercase SHA-256")


def file_spec(row):
    fields(row, {"file", "sha256"})
    name = row["file"]
    require(type(name) is str and 1 <= len(name) <= 160 and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            and name == name.strip() and not PureWindowsPath(name).is_reserved()
            and PureWindowsPath(name).suffix.lower() in (".step", ".stp"), "expected local STEP basename")
    name.encode("utf-8")
    digest(row["sha256"])


def body_selector(sel):
    if type(sel) is dict and "ref" in sel:
        fields(sel, {"ref"})
        digest(sel["ref"])
    else:
        fields(sel, {"contains_mm"})
        point(sel["contains_mm"])


def selector(sel, kinds=KINDS):
    if type(sel) is dict and "ref" in sel:
        fields(sel, {"ref"})
        digest(sel["ref"])
        return
    fields(sel, {"kind"}, {"at_mm", "axis", "diameter_mm", "width_mm"})
    kind = sel["kind"]
    require(kind in kinds, "unsupported feature for this operation")
    if "at_mm" in sel:
        point(sel["at_mm"])
    if "axis" in sel:
        point(sel["axis"])
        require(abs(math.hypot(*sel["axis"]) - 1) < 1e-7, "axis must be a unit vector")
    if "diameter_mm" in sel:
        require(kind in ("hole", "boss", "cylinder"), "diameter needs a circular feature")
        real(sel["diameter_mm"], True)
    if "width_mm" in sel:
        require(kind == "slot", "width needs a slot")
        real(sel["width_mm"], True)


def datums(record):
    fields(record, {"mount", "primary", "clock"})
    selector(record["mount"], ("plane",))
    for key in ("primary", "clock"):
        selector(record[key], ("hole", "boss"))


def validate(request):
    fields(request, {"schema", "units", "source", "operations"}, {"references"})
    require(type(request["schema"]) is int and request["schema"] == 1 and request["units"] == "mm",
            "expected schema 1 in mm")
    file_spec(request["source"])
    if "references" in request:
        ids = set()
        array(request["references"])
        for ref in request["references"]:
            fields(ref, {"id", "body", "feature"})
            key = ref["id"]
            require(type(key) is str and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}", key)
                    and key not in ids, "unique reference id required")
            ids.add(key)
            body_selector(ref["body"])
            selector(ref["feature"])
    array(request["operations"], 32)
    assets = [request["source"]]
    for op in request["operations"]:
        require(type(op) is dict and "op" in op and "body" in op, "missing op or body")
        body_selector(op["body"])
        base = {"op", "body"}
        if op["op"] == "resize":
            sizes = {"diameter_mm", "height_mm", "width_mm", "length_mm", "depth_mm"}
            fields(op, base | {"feature"}, sizes | {"center_mm"})
            selector(op["feature"], ("hole", "slot", "boss"))
            require(bool((sizes | {"center_mm"}) & op.keys()), "missing change")
            for key in sorted(sizes & op.keys()):
                real(op[key], True)
            if "center_mm" in op:
                point(op["center_mm"])
        elif op["op"] == "pattern":
            fields(op, base | {"holes", "diameter_mm"}, {"centers_mm"})
            array(op["holes"])
            for sel in op["holes"]:
                selector(sel, ("hole",))
            real(op["diameter_mm"], True)
            if "centers_mm" in op:
                array(op["centers_mm"])
                for p in op["centers_mm"]:
                    point(p)
        elif op["op"] == "offset":
            fields(op, base | {"feature", "distance_mm"})
            selector(op["feature"], ("plane",))
            real(op["distance_mm"])
            require(abs(op["distance_mm"]) >= 0.001, "nonzero face offset required")
        elif op["op"] == "replace":
            fields(op, base | {"part", "datums", "replacement_datums"})
            file_spec(op["part"])
            assets.append(op["part"])
            datums(op["datums"])
            datums(op["replacement_datums"])
        else:
            raise ValueError("unknown remodel operation")
    require(len(_json(request)) <= MAX_JSON, "request exceeds canonical size limit")
    require(len({s["sha256"] for s in assets}) <= 8, "too many replacement files")
    return assets
