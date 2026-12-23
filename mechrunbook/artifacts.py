"""File boundary for CLI tools. A stage is self-contained once its manifest exists."""

from copy import deepcopy
from decimal import Decimal
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import sys

from . import __version__, api
from .model import rollup
from .units import finite


def _pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate key {key!r}")
        obj[key] = value
    return obj


def _float(token):
    value = finite(float(token), token)
    if not value and any(c in "123456789" for c in token.lower().split("e")[0]):
        raise ValueError(f"numeric underflow {token!r}")
    return value


def _decimal(token):
    _float(token)
    return Decimal(token)


def decode(data, *, decimal=False):
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=_pairs,
                      parse_constant=_float, parse_float=_decimal if decimal else _float)


def _read(path, limit):
    if path == "-":
        data = sys.stdin.buffer.read(limit + 1)
    else:
        with Path(path).open("rb") as handle:
            data = handle.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"file exceeds {limit} bytes")
    return data


def read_request(path, *, decimal=False):
    return decode(_read(path, 16777216 if decimal else 1048576), decimal=decimal)


def _csv_bytes(series):
    buffer = StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(series)
    writer.writerows(zip(*series.values(), strict=True))
    return buffer.getvalue().encode("utf-8")


def _read_curve(folder, case, i):
    filename = f"curve-{i:03d}.csv"
    if case["csv"] != filename:
        raise ValueError("unexpected curve reference")
    file = folder / filename
    if file.is_symlink() or not file.is_file():
        raise ValueError(f"missing local curve {filename}")
    data = _read(file, 16777216)
    if sha256(data).hexdigest() != case["csv_sha256"]:
        raise ValueError(f"curve digest mismatch: {filename}")
    reader = csv.reader(StringIO(data.decode("utf-8")), strict=True)
    header = next(reader, [])
    if (not header or header[0] != "phase_deg" or case["plot_key"] not in header
            or any(not re.fullmatch("[a-z][a-z0-9_]*", key) for key in header)
            or len(header) != len(set(header))):
        raise ValueError("invalid curve header")
    columns = {k: [] for k in header}
    for row in reader:
        if len(row) != len(header) or len(columns["phase_deg"]) >= case["points"]:
            raise ValueError("invalid curve dimensions")
        for key, value in zip(header, row, strict=True):
            columns[key].append(_float(value))
    n = case["steps"]
    if columns["phase_deg"] != [360 * k / n for k in range(n + 1)]:
        raise ValueError("curve does not cover the requested phases")
    return {k: tuple(v) for k, v in columns.items()}


def load(path, stage):
    """Read previously emitted data, checking local integrity without a solver."""
    doc = decode(_read(path, 4194304))
    if type(doc) is not dict or doc.get("stage") != stage:
        raise ValueError(f"expected {stage}.json")
    checksum = doc.pop("manifest_sha256", None)
    if not checksum or api.digest(doc) != checksum:
        raise ValueError("manifest digest mismatch")
    if doc["schema"] != 1 or doc["version"] != __version__:
        raise ValueError("unsupported manifest version")
    folder = Path.cwd() if path == "-" else Path(path).parent
    request = {"schema": 1, "cases": [
        {key: case[key] for key in ("id", "parameters", "mechanism", "steps")}
        for case in doc["cases"]]}
    jobs = api._jobs(request, api.DEFAULTS, combined=stage == "checked")
    curves = {}
    for i, case in enumerate(doc["cases"], 1):
        if case["points"] != case["steps"] + 1:
            raise ValueError("invalid point count")
        _, plugin, parameters = jobs[i - 1]
        expected = {k: [v, plugin.units[k]] for k, v in parameters.items()}
        if stage == "solved":
            if case["status"] != "SOLVED" or "checks" in case:
                raise ValueError("malformed solved case")
        else:
            spec = api._limit_spec(plugin)
            raw = {k: case["parameters"][k] for k in spec}
            limits = api.normalize(raw, spec)
            plugin.validate_limits(limits)
            expected.update({k: [v, spec[k]] for k, v in limits.items()})
            verified = api._classify(case["metrics"], plugin, limits)
            if api.digest(verified) != api.digest(case["checks"]) or rollup(verified) != case["status"]:
                raise ValueError("stored checks inconsistent with metrics and limits")
        if api.digest(expected) != api.digest(case["normalized"]):
            raise ValueError("inconsistent normalized parameters")
        curves[case["id"]] = _read_curve(folder, case, i)
    if doc["status"] != ("SOLVED" if stage == "solved" else rollup(doc["cases"])):
        raise ValueError("inconsistent stage status")
    if stage == "checked":
        for key, status in (("passed", "PASS"), ("failed", "FAIL")):
            if type(doc[key]) is not int or doc[key] != sum(c["status"] == status for c in doc["cases"]):
                raise ValueError("inconsistent case counts")
    doc["manifest_sha256"] = checksum
    return api.Bundle(doc, curves)


def _encode(obj):
    return (json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")


def publish(tool, bundle, out, source):
    """Emit fresh files only. The stage manifest is the last artifact written."""
    folder = Path(out)
    stage = {"solve": "solved", "check": "checked", "run": "report", "report": "report"}[tool]
    doc = deepcopy(bundle.document)
    doc.pop("manifest_sha256", None)
    doc["stage"] = stage
    doc["input_sha256"] = api.digest(source)
    html = None
    if stage == "report":
        html = api.report(api.Bundle(dict(doc, stage="checked"), bundle.curves))
    folder.mkdir(parents=True, exist_ok=False)

    def write(name, content):
        with (folder / name).open("xb") as file:
            file.write(content)

    for i, case in enumerate(doc["cases"], 1):
        data = _csv_bytes(bundle.curves[case["id"]])
        case["csv"] = f"curve-{i:03d}.csv"
        case["csv_sha256"] = sha256(data).hexdigest()
        write(case["csv"], data)
    write("input.json", _encode(source))
    if html is not None:
        write("report.html", html.encode("utf-8"))
    doc["manifest_sha256"] = api.digest(doc)
    filename = stage + ".json"
    write(filename, _encode(doc))
    summary = {
        "tool": tool, "status": doc["status"], "artifact": str(folder / filename),
        "cases": [{k: case[k] for k in ("id", "mechanism", "status", "points", "csv",
                                        "metrics", "checks") if k in case} for case in doc["cases"]],
    }
    if html is not None:
        summary["html"] = str(folder / "report.html")
    if stage != "solved":
        summary.update(passed=doc["passed"], failed=doc["failed"])
    return summary
