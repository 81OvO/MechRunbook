"""Canonical draw commitments, explicit chronology and safe evidence references."""
from datetime import datetime
import json
import re
import unicodedata

from .. import api, artifacts
from ..agent.cli import _convert
from ..optimize.cli import _Integer, _Real
from ..solid.spec import fields, require
from ..verification.inputs import rows


BINDINGS = ("tools_sha256", "environment_sha256", "rules_sha256")
CATEGORIES = ("brief", "selection", "simulation", "validation", "independent")
LIMIT = 16*1024*1024


def read(path):
    raw = artifacts._read(path, LIMIT)
    return _convert(json.loads(raw.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs,
                               parse_int=_Integer, parse_float=_Real, parse_constant=artifacts._float))


def text(value, size=256):
    require(type(value) is str and 0 < len(value) <= size and value.strip() == value
            and value.isprintable(), "expected nonblank printable text")
    return value


def key(value):
    folded = unicodedata.normalize("NFKC", text(value)).casefold()
    result = "".join(char for char in folded if char.isalnum())
    require(result, "identity needs letters or digits")
    return result


def identifier(value):
    require(re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,47}", text(value)), "invalid sample identifier")
    return value


def sha(value):
    require(re.fullmatch("[0-9a-f]{64}", text(value)), "expected lowercase SHA-256")
    return value


def relative(value):
    for name in text(value, 512).split("/"):
        require(name and not name.endswith((" ", ".")) and not re.search(r'[\\:*?"<>|]', name)
                and not re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", name),
                "expected relative evidence path without aliases")
    return value


def instant(value):
    pattern = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)"
    require(re.fullmatch(pattern, text(value)), "expected ISO timestamp with timezone")
    return datetime.fromisoformat(value)


def pin(header):
    """Commit to the entire draw, including order, before a design exists."""
    fields(header, {"schema", "freeze", "draw"})
    require(type(header["schema"]) is int and header["schema"] == 1, "expected schema 1")
    frozen, draw = header["freeze"], header["draw"]
    fields(frozen, {"at", *BINDINGS})
    fields(draw, {"at", "by", "record_sha256", "history_sha256", "prior", "samples"})
    key(draw["by"])
    for name in BINDINGS:
        sha(frozen[name])
    sha(draw["record_sha256"])
    sha(draw["history_sha256"])
    prior = {key(name) for name in rows(draw["prior"], "prior", 0, 10000)}
    samples = rows(draw["samples"], "samples", 0, 32)
    issues, ids, labels, briefs = [], set(), set(), set()
    if instant(frozen["at"]) >= instant(draw["at"]):
        issues.append("FREEZE_ORDER")
    if not prior:
        issues.append("EMPTY_HISTORY")
    if len(samples) < 3:
        issues.append("INSUFFICIENT_DRAW")
    for sample in samples:
        fields(sample, {"id", "device", "brief_sha256"}, {"requirements_sha256", "criteria"})
        name = identifier(sample["id"]).casefold()
        device = key(sample["device"])
        brief = sha(sample["brief_sha256"])
        if "requirements_sha256" in sample:
            sha(sample["requirements_sha256"])
        if "criteria" in sample:
            criteria = sample["criteria"]
            require(type(criteria) is dict and criteria, "expected numeric criteria keyed by check ID")
            for criterion in criteria.values():
                fields(criterion, {"unit", "cmp", "limit"})
                text(criterion["unit"])
                require(criterion["cmp"] in ("<", "<=", ">=", ">", "==")
                        and type(criterion["limit"]) in (float, int), "invalid independent criterion")
        if name in ids:
            issues.append("DUPLICATE_ID")
        if device in labels or brief in briefs:
            issues.append("DUPLICATE_SAMPLE")
        if device in prior:
            issues.append("SEEN_BEFORE")
        ids.add(name)
        briefs.add(brief)
        labels.add(device)
    return dict(schema=1, status="FAIL" if issues else "OK", issues=sorted(set(issues)),
                draw_sha256=api.digest(header), count=len(samples), engineering_release=False,
                native_status="NOT_RUN")
