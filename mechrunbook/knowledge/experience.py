"""Replay a case from pinned local evidence. Transfer its method, never its constants."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import re

from .. import artifacts, verification
from ..agent.cli import _convert
from ..optimize.cli import _Integer, _Real
from ..verification.inputs import fields, label, rows

_CONDITIONS = {
    "axial_stops": dict(motion="translation", geometry="fixed_stops",
                        criterion="noncontact", unit="mm"),
    "linear_disks": dict(motion="piecewise_linear", geometry="planar_disks",
                         criterion="noncontact", unit="mm"),
}
_METHODS = {
    "axial_stops": ("verification.clearance", "Check both ends including closing losses."),
    "linear_disks": ("verification.sweep", "Check pair minima inside each time segment."),
}
_BASIS = ("computed", "assumed", "measured")
_AMOUNT = 2*1024*1024


class _Unavailable(Exception):
    """Unavailable, changed or inconsistent evidence. Never authorize fallback."""


def _canonical(data):
    return json.dumps(data, ensure_ascii=True, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("ascii")


def _source(ref):
    fields(ref, "source", "file", "sha256", "pointer")
    name, digest, pointer = ref["file"], ref["sha256"], ref["pointer"]
    if (type(name) is not str or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,115}\.json", name)
            or PureWindowsPath(name).is_reserved()):
        raise ValueError("use a sibling JSON file")
    if type(digest) is not str or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("expected lowercase SHA-256")
    if (type(pointer) is not str or len(pointer) > 512 or
            not re.fullmatch(r"(?:/[A-Za-z0-9_.-]+)*", pointer)):
        raise ValueError("expected an empty pointer or /keys/0 using ASCII identifiers")


def _load(folder, ref, cache):
    """Resolve only a file in the supplied directory and a restricted JSON pointer."""
    _source(ref)
    key = (ref["file"], ref["sha256"])
    path = folder/ref["file"]
    if key not in cache:
        try:
            if (not path.is_file() or path.is_symlink() or path.is_junction()
                    or path.stat().st_nlink != 1):
                raise _Unavailable("SOURCE_UNAVAILABLE")
            data = artifacts._read(path, _AMOUNT)
            if sha256(data).hexdigest() != ref["sha256"]:
                raise _Unavailable("SOURCE_CHANGED")
            if sum(n for n, _ in cache.values()) + len(data) > 8*_AMOUNT:
                raise _Unavailable("SOURCE_LIMIT")
            doc = json.loads(data.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs,
                             parse_int=_Integer, parse_float=_Real, parse_constant=artifacts._float)
            cache[key] = (len(data), _convert(doc))
        except OSError:
            raise _Unavailable("SOURCE_UNAVAILABLE") from None
        except (ValueError, OverflowError, RecursionError):
            raise _Unavailable("INVALID_SOURCE") from None
    value = cache[key][1]
    for token in ref["pointer"].split("/")[1:]:
        if type(value) is dict and token in value:
            value = value[token]
        elif (type(value) is list and re.fullmatch("0|[1-9][0-9]*", token)
              and int(token) < len(value)):
            value = value[int(token)]
        else:
            raise _Unavailable("LOCATOR_MISSING")
    return value


def _replay(method, data, *, historical):
    try:
        if method == "linear_disks":
            return verification.sweep(data)
        if historical and type(data) is dict and data.get("model") == "axial_stops":
            # Reconstruct and recompute a historical output, including null budgets.
            request = {k: data[k] for k in ("schema", "moving_mm", "stops_mm", "travel_mm")}
            for end in ("lower", "upper"):
                request[end] = data[end]["budget"]
            result = verification.clearance(request)
            if _canonical(result) != _canonical(data):
                raise _Unavailable("EVIDENCE_MISMATCH")
            return result
        return verification.clearance(data)
    except (KeyError, TypeError, ValueError, OverflowError):
        raise _Unavailable("INVALID_CASE" if historical else "INVALID_TARGET") from None


def _identity(row):
    label(row["project"], "project")
    if row["basis"] not in _BASIS:
        raise ValueError("expected computed, assumed or measured basis")
    fields(row["conditions"], "conditions", "motion", "geometry", "criterion", "unit")
    for key, tag in row["conditions"].items():
        label(tag, key)
    _source(row["source"])


def _record(folder, item, cache):
    method = item["method"]
    if item["conditions"] != _CONDITIONS[method]:
        raise _Unavailable("CASE_SCOPE_MISMATCH")
    data = _load(folder, item["source"], cache)
    result = _replay(method, data, historical=True)
    if method == "axial_stops":
        kinds = {result[end][key] for end in ("lower", "upper")
                 for key in ("kind", "nominal_kind")}
        observations = {end: {k: result[end][k] for k in ("nominal_kind", "kind", "violation_proven")}
                        for end in ("lower", "upper")}
    else:
        kinds = {p["kind"] for p in result["pairs"]}
        observations = {kind: sum(p["kind"] == kind for p in result["pairs"])
                        for kind in sorted(kinds)}
    # Keep old dimensions inside the cited document. Only the derived
    # categorical observations and the fixed method enter the index.
    return dict(item, fact=dict(status=result["status"], findings=sorted(kinds),
                               observations=observations,
                               missing=result.get("missing", []),
                               replay_sha256=sha256(_canonical(result)).hexdigest()),
                procedure=_METHODS[method][0], lesson=_METHODS[method][1])


def _matches(row, query):
    for k, v in query.items():
        if k == "finding":
            if v not in row["fact"]["findings"]:
                return False
        elif (row["fact"]["status"] if k == "status" else row[k]) != v:
            return False
    return True


def _reuse(folder, ledger, target, cache):
    _identity(target)
    if target["project"].casefold() == ledger["project"].casefold():
        raise _Unavailable("SAME_PROJECT")
    a, b = ledger["source"], target["source"]
    if a["file"].casefold() == b["file"].casefold() or a["sha256"] == b["sha256"]:
        raise _Unavailable("DISTINCT_TARGET_EVIDENCE_REQUIRED")
    if target["conditions"] != ledger["conditions"]:
        raise _Unavailable("OUT_OF_SCOPE")
    original, new = _load(folder, a, cache), _load(folder, b, cache)
    if original == new:
        raise _Unavailable("DISTINCT_TARGET_EVIDENCE_REQUIRED")
    return _replay(ledger["method"], new, historical=False)


def experience(request, root="."):
    """Validate and index case files, search observations or apply one method.

    The result's ledger is a complete record request that can be saved as
    JSON beside the pinned inputs. No files are written by this function.
    """
    variants = {"record": (), "search": ("query",), "reuse": ("id", "target")}
    if (type(request) is not dict or type(request.get("operation")) is not str
            or request["operation"] not in variants):
        raise ValueError("expected experience operation record, search or reuse")
    op = request["operation"]
    fields(request, "experience", "schema", "mode", "operation", "records", *variants[op])
    if type(request["schema"]) is not int or request["schema"] != 1:
        raise ValueError("expected schema 1")
    if request["mode"] not in ("course", "engineering"):
        raise ValueError("expected course or engineering")
    items = rows(request["records"], "records", 1, 128)
    seen = set()
    for item in items:
        fields(item, "record", "id", "project", "method", "conditions", "basis", "source")
        _identity(item)
        key = label(item["id"], "record").casefold()
        if key in seen or type(item["method"]) is not str or item["method"] not in _METHODS:
            raise ValueError("duplicate record ID or unknown method")
        seen.add(key)
    if op == "search":
        query = request["query"]
        if (type(query) is not dict or not query or
                query.keys() - {"method", "project", "status", "finding", "basis"}):
            raise ValueError("filter by method, project, basis, status or finding")
        for field, value in query.items():
            label(value, field)
    if op == "reuse":
        label(request["id"], "record")
        fields(request["target"], "target", "project", "basis", "conditions", "source")
        _identity(request["target"])

    report = dict(schema=1, mode=request["mode"], operation=op, status="FAIL",
                  engineering_release=False, issues=[], records=[], result=None)
    folder, cache = Path(root), {}
    if folder.is_symlink() or folder.is_junction() or not folder.is_dir():
        report["issues"].append(dict(reason="SOURCE_UNAVAILABLE"))
        return report
    cases = []
    for item in items:
        try:
            cases.append(_record(folder, item, cache))
        except _Unavailable as error:
            report["issues"].append(dict(id=item["id"], reason=str(error)))
    if report["issues"]:
        return report
    if op == "record":
        report["ledger"] = deepcopy(request)
        report["records"] = cases
    elif op == "search":
        report["records"] = [x for x in cases if _matches(x, query)]
        if not report["records"]:
            report["issues"].append(dict(reason="NO_MATCH"))
    else:
        found = [x for x in cases if x["id"] == request["id"]]
        if not found:
            report["issues"].append(dict(reason="UNKNOWN_CASE"))
            return report
        report["records"] = found
        try:
            result = _reuse(folder, found[0], request["target"], cache)
        except _Unavailable as error:
            report["issues"].append(dict(id=request["id"], reason=str(error)))
        else:
            report["target"] = request["target"]
            report["result"] = result
            if result["status"] != "PASS":
                why = "MISSING_INPUTS" if result.get("missing") else "TARGET_FAILED"
                report["issues"].append(dict(id=request["id"], reason=why))
    if not report["issues"]:
        report["status"] = "PASS"
    return deepcopy(report)
