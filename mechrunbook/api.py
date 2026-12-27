"""Composable, file-independent tools. Inputs are JSON-like Python objects."""

from copy import deepcopy
from dataclasses import asdict, dataclass
import json
from hashlib import sha256
import re

from . import __version__, motion_cli, review_cli
from .mechanisms import DEFAULTS
from .comparison import compare
from .model import compare as compare_metric, rollup, validate
from .report import render
from .units import FACTORS, normalize


@dataclass(frozen=True)
class Bundle:
    document: dict
    curves: dict[str, dict[str, tuple[float, ...]]]


def tools(*, registry=None):
    """Describe supported mechanisms, their parameters and acceptance rules."""
    registry = DEFAULTS if registry is None else registry
    return {
        "tool": "tools", "status": "OK", "version": __version__, "schema": 1,
        "tools": {
            "tools": "tools",
            **motion_cli.descriptions(),
            **review_cli.descriptions(),
            "turning": "turning build INPUT --out DIR -> turned solids, toleranced drawings, fits and stack limits",
            "catalog": "catalog review INPUT -> check catalog evidence, matching interfaces, loads, alternatives and BOM",
            "impact": "impact solve INPUT -> integrate guided motion, unilateral compliant contact, dissipation and fatigue",
            "cycle": "cycle run INPUT -> replay axis trajectories, limits, sequenced processes and fault recovery",
            "exam": "exam audit INPUT -> reconcile freeze, sampling, first answers, retries and missing evidence",
            "blind": "blind tools -> commit a draw, replay all cases and verify evidence and designs",
            "system": "system review INPUT -> verify interfaces, shared supply, substitutions, performance and maintenance",
            "diagnose": "diagnose search INPUT -> trace failed checks, test corrections and rebuild linked designs",
            "concept": "concept explore INPUT -> generate multi-principle alternatives, compare worst cases and sensitivity",
            "delivery": "delivery check INPUT -> compare assembly, drawing, BOM and relocation records",
            "dynamics": "dynamics fivebar INPUT -> inverse dynamics, prescribed impact, swept obstacles and probe FEA",
            "synthesis": "synthesis fivebar INPUT -> coordinated planar motion, linkage geometry and two gear drives",
            "assembly": "assembly tools -> coupled motion, DOF, interference and insertion order",
            "design": "design tools -> revise and replay calculations, integrated reviews, parts, sheets and assembly",
            "solid": "solid tools -> parametric B-rep modeling, STEP exchange and verification",
            "sheets": "sheets tools -> assembly bill, sections, detail views and geometric controls",
            "process": "process tools -> manufacturing, inspection, stack-up and service checks on actual solids",
            "bridge": "bridge tools -> compare a bored plate edit, check travel, inspect native observations and transfer station loads",
            "pressline": "pressline tools -> check feed, stationary support, force paths, routing, fault stops and maintenance",
            "featuretree": "featuretree tools -> Parametric part features",
            "sketchsolve": "sketchsolve tools -> Sketch constraints and dimensions",
            "shapeops": "shapeops tools -> Multiple bodies and section geometry",
            "driveparts": "driveparts tools -> Gears and shaft components",
            "gearbox": "gearbox tools -> Two-stage helical gearing and housing",
            "fabrication": "fabrication tools -> Sheet development and frames",
            "remodel": "remodel tools -> Imported solids and revisions",
            "assemblies": "assemblies tools -> Assembly hierarchy and configurations",
            "shopprints": "shopprints tools -> Drawing checks against solid geometry",
            "modelcheck": "modelcheck tools -> Machine geometry and revision audit",
            "seat": "seat tools -> edit a bolted fixture, replay STEP and drawing checks and pass a line load to connection",
            "transferline": "transferline tools -> check simultaneous loaded handoffs, braking, motion envelopes and drive duty",
            "connection": "connection tools -> solve preloaded 3-D joints with unilateral contact, slip and cyclic damage",
            "bolster": "bolster tools -> solve a three-body load path with elastic or tied interfaces and replay mesh convergence",
            "cell": "cell tools -> trace lots, quality gates, shared reservations, stop containment and changeovers",
            "drawing": "drawing tools -> projected views and dimensions for solid review",
            "knowledge": "knowledge tools -> source records, unit checks, citations, machine binding and experience",
            "machine": "machine tools -> assembly graphs, structural, articulation, sweep_review and reopen, revision replay",
            "manufacture": "manufacture fit INPUT -> bearing fits and access, manufacture build INPUT --out NEW_DIR -> drawings, weld schedule and BOM",
            "verification": "verification tools -> radial bearing selection, shaft and post load transfer, combined shaft loads, fatigue, swept disks and axial stop clearance",
            "agent": "agent run INPUT --out NEW_DIR -> design, validate, revise and deliver a cantilever",
            "optimize": "optimize solve INPUT [--out NEW_DIR] -> engineering or course cantilever design search",
            "fem3d": "fem3d tools -> mesh, solve, verify and compare 3D solid load histories, modes and fatigue",
            "fea": "fea solve INPUT [--out NEW_DIR] -> cantilever stress, deflection, modes and buckling",
            "sizing": "sizing select INPUT [--out NEW_DIR] -> motor, screw, bearing and reducer combinations",
            "sw": "sw tools -> instance and geometry search, automatic joint planning and repair, native mate readback, native face mates, planar linkage poses and previews, movable assembly planning, hand-drag checks, preparation, controlled execution and audit",
            "adams": "adams tools -> planar mechanism models, Adams Solver runs, measured traces and Controls port checks",
            "compare": "compare SERIES -> stdout only, no solver or files required",
            "solve": "solve INPUT --out NEW_DIR -> solved.json",
            "check": "check SOLVED --limits LIMITS --out NEW_DIR -> checked.json",
            "report": "report CHECKED --out NEW_DIR -> report.json + report.html",
            "run": "run COMBINED --out NEW_DIR -> report.json + report.html",
        },
        "inputs": {
            "SERIES": {"schema": 1, "observed": {"values": [10.005], "unit": "mm"},
                       "reference": {"values": [1], "unit": "cm"}, "tolerance": [5, "um"]},
            "INPUT": {"schema": 1, "cases": [
                {"id": "trial", "mechanism": "<name>", "steps": 360,
                 "parameters": {"<parameter>": [1, "<unit>"]}}]},
            "LIMITS": {"schema": 1, "limits": {"trial": {"<limit>": [1, "<unit>"]}}},
            "COMBINED": "INPUT with all limits included in each case's parameters",
            "SOLVED": "solved.json from solve, with adjacent CSV files",
            "CHECKED": "checked.json from check, with adjacent CSV files",
        },
        "constraints": {
            "compare": "1 to 250000 aligned pairs, same dimension, <= nonnegative tolerance, "
                       "worst_index starts at zero, up to 64 significant digits within float range",
            "request_size": "1 MiB for parameters or limits, 16 MiB for compare",
            "id": "unique ignoring case, [A-Za-z0-9][A-Za-z0-9_-]{0,47}",
            "cases": [1, 128], "steps": [4, 36000], "max_total_points": 250000,
            "phases": "steps + 1 uniform points from 0 to 360 degrees inclusive",
            "geometry": "built-ins use [1e-6,1e9] mm, guard 1e-9 times longest length",
            "limits": "one or more exact case ids, provide every criterion for each selected case",
            "stdin": "use - once in place of one file, CSV references relative to the working directory",
            "paths": "new output directory only, curve paths are relative to the resulting JSON",
        },
        "units": {unit: list(factors) for unit, factors in FACTORS.items()},
        "mechanisms": {
            key: {"parameters": dict(p.units), "description": p.description,
                  "defaults": {k: [v, p.units[k]] for k, v in p.defaults},
                  "criteria": {m: asdict(c) for m, c in p.criteria.items()}}
            for key, p in registry.items()
        },
        "exit_codes": {"0": "completed within stated scope", "1": "FAIL or INTERFERENCE",
                       "2": "ERROR", "3": "UNVERIFIED"},
    }


def digest(value):
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False,
                           allow_nan=False, separators=(",", ":")).encode("utf-8")
    return sha256(canonical).hexdigest()


def _limit_spec(plugin):
    return {c.parameter: c.unit for c in plugin.criteria.values()}


def _fields(obj, names):
    if type(obj) is not dict or obj.keys() != set(names):
        raise ValueError(f"expected exactly {', '.join(names)}")


def _jobs(batch, registry, combined=False):
    _fields(batch, ("schema", "cases"))
    if type(batch["schema"]) is not int or batch["schema"] != 1:
        raise ValueError("schema must be integer 1")
    cases = batch["cases"]
    if type(cases) is not list or not 1 <= len(cases) <= 128:
        raise ValueError("expected 1 to 128 cases")
    identifiers, jobs, total = set(), [], 0
    for i, case in enumerate(cases, 1):
        _fields(case, ("id", "mechanism", "parameters", "steps"))
        name, key, n = case["id"], case["mechanism"], case["steps"]
        if type(name) is not str or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,47}", name):
            raise ValueError(f"case {i}: invalid id")
        if name.casefold() in identifiers:
            raise ValueError(f"duplicate case {name}")
        identifiers.add(name.casefold())
        if type(key) is not str or key not in registry:
            raise ValueError(f"{name}: unknown mechanism")
        if type(n) is not int or not 4 <= n <= 36000:
            raise ValueError(f"{name}: steps must be an integer in [4, 36000]")
        if type(case["parameters"]) is not dict:
            raise ValueError(f"{name}: parameters must be an object")
        total += n + 1
        if total > 250000:
            raise ValueError("batch exceeds 250000 points")
        plugin = registry[key]
        supplied = case["parameters"]
        required = _limit_spec(plugin) if combined else {}
        if not required.keys() <= supplied.keys():
            raise ValueError(f"{name}: provide limits {', '.join(required)}")
        raw = {k: v for k, v in supplied.items() if k not in required}
        defaults = {k: [v, plugin.units[k]] for k, v in plugin.defaults}
        try:
            params = normalize({**defaults, **raw}, plugin.units)
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"{name}: {exc}") from exc
        jobs.append((dict(case, parameters=deepcopy(raw)), plugin, params))
    return jobs


def solve(request, *, registry=None):
    """Compute numerical curves and metrics. No limits or pass/fail labels."""
    cases, curves = [], {}
    for case, plugin, params in _jobs(request, DEFAULTS if registry is None else registry):
        n = case["steps"]
        phases = tuple(360 * k / n for k in range(n + 1))
        try:
            result = plugin.evaluate(params.copy(), phases)
            validate(result, len(phases), plugin.criteria)
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"{case['id']}: {exc}") from exc
        curves[case["id"]] = {"phase_deg": phases, **result.series}
        cases.append(dict(case, title=result.title, method=result.method,
                          normalized={k: [v, plugin.units[k]] for k, v in params.items()},
                          status="SOLVED", metrics=[asdict(m) for m in result.metrics],
                          points=len(phases), plot_key=result.plot_key, plot_label=result.plot_label))
    return Bundle(dict(schema=1, version=__version__, stage="solved",
                       input_sha256=digest(request), status="SOLVED", cases=cases), curves)


def _classify(metrics, plugin, limits):
    if [m["metric"] for m in metrics] != list(plugin.criteria):
        raise ValueError("metric list does not match registered criteria")
    checks = []
    for metric in metrics:
        _fields(metric, ("metric", "label", "actual", "unit", "phase_deg"))
        criterion = plugin.criteria[metric["metric"]]
        if metric["unit"] != criterion.unit or not 0 <= metric["phase_deg"] <= 360:
            raise ValueError("metric unit or phase does not match criterion")
        checks.append(compare_metric(metric, criterion, limits[criterion.parameter]))
    return checks


def check(solved, request, *, registry=None):
    """Apply new limits to one or more existing cases without invoking evaluate."""
    registry = DEFAULTS if registry is None else registry
    if solved.document["stage"] != "solved" or solved.document["status"] != "SOLVED":
        raise ValueError("check requires a solved bundle")
    _fields(request, ("schema", "limits"))
    limits = request["limits"]
    if type(request["schema"]) is not int or request["schema"] != 1:
        raise ValueError("schema must be integer 1")
    if type(limits) is not dict or not limits or not limits.keys() <= solved.curves.keys():
        raise ValueError("select one or more known case ids")
    cases, curves = [], {}
    for original in solved.document["cases"]:
        name = original["id"]
        if name not in limits:
            continue
        plugin = registry[original["mechanism"]]
        spec = _limit_spec(plugin)
        try:
            p = normalize(limits[name], spec)
            plugin.validate_limits(p)
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"{name}: {exc}") from exc
        case = deepcopy(original)
        case["parameters"].update(deepcopy(limits[name]))
        case["normalized"].update({k: [v, spec[k]] for k, v in p.items()})
        checks = _classify(case["metrics"], plugin, p)
        cases.append(dict(case, checks=checks, status=rollup(checks)))
        curves[name] = solved.curves[name].copy()
    if curves.keys() != limits.keys():
        raise ValueError("missing case")
    document = dict(schema=1, version=__version__, stage="checked", status=rollup(cases),
                    input_sha256=digest(request), solve_input_sha256=solved.document["input_sha256"],
                    cases=cases, passed=sum(c["status"] == "PASS" for c in cases),
                    failed=sum(c["status"] == "FAIL" for c in cases))
    return Bundle(document, curves)


def report(checked):
    """Render a checked bundle as an HTML string. Does not call solve or check."""
    if checked.document["stage"] != "checked":
        raise ValueError("report requires a checked bundle")
    document = deepcopy(checked.document)
    curves = []
    for i, case in enumerate(document["cases"], 1):
        case["csv"] = f"curve-{i:03d}.csv"
        curves.append(checked.curves[case["id"]])
    return render(document, curves)


def run(request, *, registry=None):
    """Convenience composition, accepting limits inside each case's parameters."""
    registry = DEFAULTS if registry is None else registry
    jobs = _jobs(request, registry, combined=True)
    inputs = {"schema": 1, "cases": [case for case, _, _ in jobs]}
    limits = {case["id"]: {k: raw["parameters"][k] for k in _limit_spec(plugin)}
              for (case, plugin, _), raw in zip(jobs, request["cases"], strict=True)}
    solved = solve(inputs, registry=registry)
    checked = check(solved, {"schema": 1, "limits": limits}, registry=registry)
    checked.document["input_sha256"] = digest(request)
    return checked
