"""Enumerate designs, apply all cases, compare trade-offs and expose local alternatives."""
from copy import deepcopy
from itertools import product

from ..api import digest
from . import market
from .formula import evaluate
from .inputs import prepare


def _values(symbols):
    return {k: item["value"] for k, item in symbols.items()}


def _case(case, plan, shared, requirements):
    values, checks = {}, []
    env = shared | _values(case["values"])
    for key, program in plan.items():
        try:
            values[key] = env[key] = evaluate(program, env)
            if key == "complexity" and values[key] < 0:
                raise ValueError("negative complexity")
        except (ValueError, ArithmeticError):
            return dict(id=case["id"], values=values, checks=[], passed=False,
                        invalid_equation=key)
    for i, limit in enumerate(requirements):
        actual = values[limit["id"]]
        margin = actual - limit["limit"] if limit["op"] == ">=" else limit["limit"] - actual
        checks.append(dict(requirement=i, margin=margin, passed=margin >= 0))
    return dict(id=case["id"], values=values, checks=checks, passed=all(c["passed"] for c in checks))


def _candidate(spec, plan, key, family, params, binding):
    cases = [_case(case, plan, _values(spec["constants"]) | params, spec["requirements"])
             for case in spec["cases"]]
    row = dict(id=key, family=family, parameters=params,
               specification_sha256=digest(dict(binding=binding, family=family, parameters=params)),
               cases=cases, feasible=all(c["passed"] for c in cases), worst={}, controlling={},
               complexity=None, margins=[])
    if any("invalid_equation" in c for c in cases):
        return row
    for objective in spec["objectives"]:
        name = objective["id"]
        worst = max if objective["goal"] == "min" else min
        case = worst(cases, key=lambda c: c["values"][name])
        row["worst"][name] = case["values"][name]
        row["controlling"][name] = case["id"]
    row["complexity"] = max(c["values"]["complexity"] for c in cases)
    for i in range(len(spec["requirements"])):
        case = min(cases, key=lambda c: c["checks"][i]["margin"])
        row["margins"].append(dict(case=case["id"], **case["checks"][i]))
    return row


def _generate(spec, plans, binding):
    candidates = []
    for family in spec["families"]:
        name = family["id"]
        axes = family["parameters"]
        keys = sorted(axes)
        grid = product(*(sorted(axes[k]["values"]) for k in keys))
        for values in grid:
            params = dict(zip(keys, values, strict=True))
            key = f"{name}.{len(candidates) + 1:04d}"
            candidates.append(_candidate(spec, plans[name.casefold()], key, name, params, binding))
    return candidates


def _rank(spec, candidates, totals=None):
    def vector(row):
        metrics = tuple(row["worst"][o["id"]] * (1 if o["goal"] == "min" else -1)
                        for o in spec["objectives"])
        simple = (row["complexity"],)
        if totals is not None:
            return (totals[row["id"]]["total_minor"],) + metrics + simple
        return simple + metrics if spec["mode"] == "course" else metrics + simple

    feasible = [row for row in candidates if row["feasible"]]
    ranked = sorted(feasible, key=lambda r: (vector(r), r["id"]))
    # A dominator must precede its target in this lexicographic order. Equal
    # vectors stay on the front together. Store one witness for each rejection.
    frontier, seen, ids = [], {}, []
    for row in ranked:
        point = vector(row)
        if point not in seen:
            witness = next((name for other, name in frontier
                            if all(a <= b for a, b in zip(other, point))), None)
            seen[point] = witness
            if witness is None:
                frontier.append((point, row["id"]))
        if seen[point] is None:
            ids.append(row["id"])
        if totals is None:
            row["dominated_by"] = seen[point]
    return ranked, ids


def _difference(row, reference):
    return dict(delta_worst={k: v-reference["worst"][k] for k, v in row["worst"].items()},
                delta_complexity=row["complexity"]-reference["complexity"],
                delta_margins=[a["margin"]-b["margin"] for a,b in
                               zip(row["margins"], reference["margins"], strict=True)])


def _families(spec, candidates, ranked):
    comparison = []
    for family in spec["families"]:
        name = family["id"]
        generated = sum(c["family"] == name for c in candidates)
        passed = [c for c in ranked if c["family"] == name]
        entry = dict(family=name, generated=generated, feasible=len(passed), best=None)
        if passed:
            entry.update(best=passed[0]["id"], **_difference(passed[0], ranked[0]))
        comparison.append(entry)
    return comparison


def _neighbors(reference, candidates):
    """One-factor differences, including infeasible and arithmetic boundary points."""
    if not reference:
        return []
    start = reference["parameters"]
    neighbors = {}
    for row in candidates:
        if row["family"] != reference["family"]:
            continue
        delta = {k: v-start[k] for k,v in row["parameters"].items() if v != start[k]}
        if len(delta) != 1:
            continue
        (axis, step), = delta.items()
        key = (axis, step > 0)
        if key in neighbors and abs(neighbors[key]["step"]) <= abs(step):
            continue
        entry = dict(parameter=axis, step=step, candidate=row["id"], feasible=row["feasible"])
        if row["complexity"] is not None:
            entry.update(_difference(row, reference))
        neighbors[key] = entry
    return [neighbors[key] for key in sorted(neighbors)]


def explore(request):
    """Run a discrete concept study. All conclusions are conditional on supplied models."""
    spec, plans = prepare(request)
    engineering = spec["mode"] == "engineering"
    if not engineering:
        request = spec
    binding = digest(dict(study=spec, scope=market.basis(request["market"]) if engineering else None))
    candidates = _generate(spec, plans, binding)
    ranked, frontier = _rank(spec, candidates)
    reference = ranked[0] if ranked else None
    chosen = reference["id"] if reference else None
    objectives = [item["id"] for item in spec["objectives"]]
    order = objectives + ["complexity"] if engineering else ["complexity"] + objectives
    result = dict(schema=1, mode=spec["mode"], status="UNVERIFIED" if ranked else "FAIL",
                  inputs=deepcopy(request), input_sha256=digest(request), binding_sha256=binding,
                  candidates=candidates, frontier=frontier, rank=order + ["id"],
                  families=_families(spec, candidates, ranked),
                  screening_status="PASS" if ranked else "FAIL",
                  model_order=[r["id"] for r in ranked], reference=chosen,
                  sensitivity=_neighbors(reference, candidates), engineering_release=False,
                  unchecked=["equation_validity", "source_authenticity", "unlisted_cases",
                             "physical_safety", "production"])
    if engineering:
        offers = market.compare(request["market"], candidates, ranked)
        result["commercial"] = offers
        chosen = None
        offers.update(order=[], frontier=[])
        if offers["complete"]:
            totals = offers["eligible_offers"]
            ordered, offers["frontier"] = _rank(spec, ranked, totals)
            offers["order"] = [r["id"] for r in ordered]
            chosen = ordered[0]["id"]
            offers["versus_reference"] = dict(
                **_difference(ordered[0], reference),
                delta_minor=totals[chosen]["total_minor"]-totals[reference["id"]]["total_minor"])
            if chosen != result["reference"]:
                result["selected_sensitivity"] = _neighbors(ordered[0], candidates)
    return dict(result, selected=chosen)
