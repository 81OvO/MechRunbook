"""A closed, bilingual set of requirement clauses with explicit units and senses."""
from decimal import Decimal
from math import isfinite
import re

_LENGTH = {"m": 1000, "mm": 1, "µm": "0.001", "μm": "0.001", "um": "0.001"}
_FORCE = {"N": 1, "kN": 1000}
_MASS = {"g": "0.001", "kg": 1}
# Label, canonical path, required comparison, conversion to the canonical unit.
_RULES = (
    ("悬臂长度", "Span", "task.span_mm", "=", _LENGTH),
    ("端部载荷质量", "Payload", "task.payload_kg", "=", _MASS),
    ("侧向力", "Side force", "task.side_N", "=", _FORCE),
    ("轴向压力", "Compression", "task.compression_N", "=", _FORCE),
    ("端部挠度", "Tip deflection", "limits.max_deflection_mm", "<=", _LENGTH),
    ("正应力", "Normal stress", "limits.max_stress_MPa", "<=", {"MPa": 1, "Pa": "0.000001"}),
    ("梁质量", "Beam mass", "limits.max_mass_kg", "<=", _MASS),
    ("空梁基频", "Bare beam frequency", "limits.min_frequency_Hz", ">=", {"Hz": 1}),
    ("屈曲系数", "Buckling factor", "limits.min_buckling_factor", ">=", {"": 1}),
    ("长度下偏差", "Lower deviation", "finish.lower_mm", "=", _LENGTH),
    ("长度上偏差", "Upper deviation", "finish.upper_mm", "=", _LENGTH),
    ("底面粗糙度", "Underside Ra", "finish.ra_um", "<=", {"um": 1, "μm": 1, "µm": 1}),
)
_INDEX = {label: (key, op, scales) for zh, en, key, op, scales in _RULES for label in (zh, en)}
_LINE = re.compile(r"([^=<>≤≥]+?)\s*(=|<=|>=|≤|≥)\s*([+-]?[0-9]{1,12}(?:\.[0-9]{1,9})?)\s*([A-Za-zµμ]*)")


def compile_brief(request):
    """Extract every supported clause or fail. Keep the original clauses for replay."""
    if not isinstance(request, dict) or "requirements" not in request:
        return request, []
    lines = request["requirements"]
    if type(lines) is not list or len(lines) > len(_RULES) or any(k in request for k in ("task","limits","finish")):
        raise ValueError("use one list of requirements or structured task, limits and finish")
    spec = {k:v for k,v in request.items() if k != "requirements"}
    spec.update(task={}, limits={}, finish={})
    trace = []
    for i, line in enumerate(lines, 1):
        match = _LINE.fullmatch(line.strip()) if type(line) is str and len(line) <= 100 else None
        if not match or match[1] not in _INDEX:
            raise ValueError(f"unsupported requirement at line {i}")
        label, op, raw, unit = match.groups()
        path, sense, scales = _INDEX[label]
        section, name = path.split(".")
        if name in spec[section] or unit not in scales or {"≤":"<=", "≥":">="}.get(op,op) != sense:
            raise ValueError(f"duplicate requirement, wrong comparison or unit at line {i}: {path}")
        value = Decimal(raw)*Decimal(scales[unit])
        number = int(value) if value == int(value) else float(value)
        if not isfinite(number) or Decimal(str(number)) != value:
            raise ValueError(f"lossy conversion at line {i}")
        spec[section][name] = number
        trace.append(dict(line=i, clause=line, field=path, operator=sense, value=number))
    return spec, trace
