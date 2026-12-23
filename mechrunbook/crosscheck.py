"""Independent calculation from the physical input of a verified solver run.

No solver, project template, CAD process, or mutable state is needed here.
"""
import csv
from decimal import Decimal, InvalidOperation, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re

from . import __version__, api
from .sw.validation import local, new_output, require
from .units import finite


REFERENCES = {"slider_crank": ("reference_mm", "mm"), "four_bar": ("rocker_deg", "deg")}
STAGES = ("calculation", "measurement", "saved", "exited_cleanly")


def _limit(pair):
    require(type(pair) in (list, tuple) and len(pair) == 2, "provide a tolerance value and unit")
    value, unit = pair
    text = str(value)
    require(len(text) <= 110 and re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?", text),
            "expected a finite decimal tolerance")
    try:
        return [Decimal(text), unit]
    except InvalidOperation as exc:
        raise ValueError("invalid tolerance") from exc


def _compare(case, phases, measured, stages, tol):
    require(type(case) is dict and set(case) == {"id", "mechanism", "parameters", "period_s", "steps"},
            "expected a single solver case with period_s")
    key, name = case["mechanism"], case["id"]
    require(key in REFERENCES and "bias" not in case["parameters"], "unsupported external measurement")
    period = finite(case["period_s"], "period_s")
    require(period > 0, "positive period required")
    require(all(stages.get(k) is True for k in STAGES), "incomplete solver evidence")
    raw = {k: case[k] for k in ("id","mechanism","parameters","steps")}
    solution = api.solve({"schema":1, "cases":[raw]})
    curve = solution.curves[name]
    column, unit = REFERENCES[key]
    x, values = tuple(phases), list(measured)
    require(len(x) == len(values) and x == curve["phase_deg"], "missing or misaligned solver samples")
    for p in x:
        finite(p, "phase")
    for v in values:
        finite(v, "observation")
    reference = curve[column]
    result = api.compare({"schema":1, "observed":{"values": values, "unit":unit},
                          "reference":{"values":list(reference), "unit":unit}, "tolerance":_limit(tol)})
    i = result["worst_index"]
    result.update(schema=1, version=__version__, tool="adams check", operation="check",
                  mechanism=key, case_id=name, period_s=period, phase_deg=x[i],
                  time_s=period*(i/case["steps"]), source="Adams Solver", reference_column=column,
                  input_sha256=api.digest(case), reference_input_sha256=solution.document["input_sha256"],
                  stages={k:True for k in STAGES}, solver_started=False, engineering_release=False,
                  scope="one cycle, sampled positions only")
    return result, x, values, reference


def check_adams(folder, tolerance, *, out=None):
    """Compare a saved run to independent Python kinematics, without rerunning Adams."""
    from .adams import verified_series
    source = local(folder)
    manifest = local(source/"manifest.json")
    size = manifest.stat().st_size
    require(0 < size <= 1048576, "invalid manifest size")
    original = sha256(manifest.read_bytes()).hexdigest()
    target = new_output(out) if out is not None else None
    require(target is None or not target.is_relative_to(source), "keep the report outside the run directory")
    case, phases, measured, stages = verified_series(source)
    result, x, values, reference = _compare(case, phases, measured, stages, tolerance)
    require(original == sha256(manifest.read_bytes()).hexdigest(), "run manifest changed")
    result["run_manifest_sha256"] = original
    if target is None:
        return result
    target.mkdir(parents=True, exist_ok=False)
    table = target/"difference.csv"
    unit = result["unit"]
    with table.open("x", encoding="ascii", newline="") as f, localcontext() as context:
        context.prec = 768
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["phase_deg", "time_s", "adams_"+unit, "python_"+unit, "abs_error_"+unit])
        for k,(phase, v, ref) in enumerate(zip(x, values, reference, strict=True)):
            error = abs(Decimal(str(v))-Decimal(str(ref)))
            writer.writerow([phase, result["period_s"]*(k/(len(x)-1)), v, ref, error])
    result.update(curve=table.name, curve_sha256=sha256(table.read_bytes()).hexdigest())
    artifact = target/"check.json"
    with artifact.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=True, allow_nan=False, indent=2)
        f.write("\n")
    return dict(result, artifact=str(artifact))
