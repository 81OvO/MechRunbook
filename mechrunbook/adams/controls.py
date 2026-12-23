"""Offline checks for the single-line Adams Controls deck subset and solver messages."""
from collections import Counter
from hashlib import sha256
import math
import re

from .. import artifacts
from ..sw.validation import fields, identifier, local, require


def _read(path, limit):
    path = local(path)
    require(path.is_file(), "expected a regular local file")
    data = artifacts._read(path, limit)
    require(data and b"\0" not in data, "expected nonempty text")
    return path, data


def _positive(value):
    return type(value) is int and 0 < value <= 2147483647


def _ports(config):
    fields(config, "model", "pin", "pout", "inputs", "outputs", "step_s", "steps")
    identifier(config["model"])
    require(_positive(config["pin"]), "pin must be a positive PINPUT list ID")
    require(_positive(config["pout"]) or type(config["pout"]) is int and config["pout"] == 0,
            "pout must be zero or a positive POUTPUT list ID")
    require(_positive(config["steps"]), "steps must be a positive integer")
    dt = config["step_s"]
    require(type(dt) in (int, float) and dt > 0 and math.isfinite(dt * float(config["steps"])),
            "expected a positive, finite communication interval and end time")
    ids, names = set(), set()
    for group in ("inputs", "outputs"):
        ports = config[group]
        require(type(ports) is list and 1 <= len(ports) <= 128, f"expected 1 to 128 {group}")
        for port in ports:
            fields(port, "id", "name")
            name = identifier(port["name"]).lower()
            require(_positive(port["id"]) and port["id"] not in ids, "invalid or repeated VARIABLE ID")
            require(name not in names, "repeated VARIABLE name")
            ids.add(port["id"])
            names.add(name)


def _declarations(deck):
    variables, lists = {}, {"PINPUT": {}, "POUTPUT": {}}
    name = None
    for i, line in enumerate(deck.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if re.fullmatch(r"end\s*[,;]?", line, re.I):
            break
        if line.startswith("!"):
            tag = re.fullmatch(r"""!\s*adams_view_name\s*=\s*(['"])([^'"]+)\1\s*""", line, re.I)
            name = tag[2] if tag else None
            continue
        if re.match(r"(?:VARIABLE|PINPUT|POUTPUT)\b", line, re.I):
            match = re.fullmatch(r"(VARIABLE|PINPUT|POUTPUT)\s*/\s*([1-9][0-9]*)\s*,\s*(.+)", line, re.I)
            require(match, f"unsupported Controls declaration on line {i}")
            kind, key = match[1].upper(), int(match[2])
            require(_positive(key), f"invalid declaration ID on line {i}")
            target = variables if kind == "VARIABLE" else lists[kind]
            require(key not in target, f"duplicate {kind}/{key}")
            if kind == "VARIABLE":
                variables[key] = name
            else:
                values = re.fullmatch(r"variables\s*=\s*([0-9]+(?:\s*,\s*[0-9]+)*)", match[3], re.I)
                require(values, f"expected one complete VARIABLES list on line {i}")
                target[key] = [int(s) for s in values[1].split(",")]
        name = None
    else:
        raise ValueError("missing END in ADM")
    return variables, lists


def _check_model(deck, config):
    variables, lists = _declarations(deck)
    counts = Counter(name.lower() for name in variables.values() if name)
    for group, kind, key in (("inputs", "PINPUT", "pin"), ("outputs", "POUTPUT", "pout")):
        ports, number = config[group], config[key]
        expected = [port["id"] for port in ports]
        if number == 0:
            require(len(lists[kind]) == 1, "pout=0 requires a single unambiguous POUTPUT declaration")
            number = next(iter(lists[kind]))
        require(number in lists[kind], f"missing {kind}/{number}")
        require(lists[kind][number] == expected, f"{kind}/{number} VARIABLE IDs or order differ")
        for port in ports:
            idx, name = port["id"], port["name"]
            require(variables.get(idx) == name, f"missing or mismatched adams_view_name for VARIABLE/{idx}")
            require(counts[name.lower()] == 1,
                    f"ambiguous adams_view_name for VARIABLE/{idx}")
    return config["pout"] or next(iter(lists["POUTPUT"]))


def _messages(data):
    # Inspect ASCII diagnostics even in a localized log. Do not echo raw lines.
    text = data.removeprefix(b"\xef\xbb\xbf").decode("latin1").replace("\r\n", "\n").replace("\r", "\n")
    errors = re.compile(
        r"(?im)\bSTART[ \t]*:[ \t]*(?:ERROR|FATAL)\b|^[ \t-]*(?:FATAL|ERROR)\b"
        r"|\b(?:ERROR|FATAL)[ \t]*:")
    first = errors.search(text)
    count = sum(1 for _ in errors.finditer(text))
    pin0 = sum(1 for _ in re.finditer(r"\bPINPUT[ \t]*/[ \t]*0\b", text, re.I))
    warnings = sum(1 for _ in re.finditer(r"\bSTART[ \t]*:[ \t]*WARNING\b", text, re.I))
    finished = bool(re.search(r"(?im)^[ \t]*Finished[ \t]+-{3,}[ \t]*$", text))
    return dict(sha256=sha256(data).hexdigest(), errors=count, pinput_zero=pin0,
                warnings=warnings, finished_marker=finished,
                first_error_line=text.count("\n", 0, first.start())+1 if first else None)


def controls_check(model, config, *, msg=None):
    """Validate declared AEI ports and optionally scan an existing MSG. Never call a solver."""
    from . import _result
    path, deck = _read(model, 16 << 20)
    _, raw = _read(config, 1 << 20)
    spec = artifacts.decode(raw)
    _ports(spec)
    require(path.name.lower() == (spec["model"] + ".adm").lower(), "ADM file name differs from model")
    output = _check_model(deck.decode("utf-8-sig"), spec)
    status, messages = "PREPARED", None
    if msg is not None:
        log, data = _read(msg, 64 << 20)
        require(log.suffix.lower() == ".msg", "expected a solver .msg file")
        messages = _messages(data)
        if messages["errors"] or messages["pinput_zero"]:
            status = "FAIL"
        else:
            status = "OK" if messages["finished_marker"] else "UNVERIFIED"
    return _result("controls-check", status, solver="NOT_RUN", cosimulation_verified=False,
                   adm_sha256=sha256(deck).hexdigest(), config_sha256=sha256(raw).hexdigest(),
                   pin=spec["pin"], pout=spec["pout"], declared_output_list=output,
                   input_count=len(spec["inputs"]), output_count=len(spec["outputs"]),
                   expected_samples=spec["steps"]+1, end_s=spec["steps"]*spec["step_s"], messages=messages)
