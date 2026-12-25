"""Enumerate counterfactuals without changing the model, requirements or fixed inputs."""
from fractions import Fraction
from itertools import product

from .. import __version__
from ..agent.cli import _digest, _json
from ..machine.graph import digest, encode, evaluate
from ..solid.spec import require
from .inputs import normalize
from .trace import explain, label, recheck, secondary


def revised(graph, changes):
    return dict(graph, inputs=graph["inputs"] | changes)


def _penalty(changes, graph, domains):
    def exact(value):
        return Fraction(str(value))

    return sum(abs(exact(value)-exact(graph["inputs"][name])) / exact(domains[name]["scale"])
               for name, value in changes.items())


def _trial(key, graph, changes, old):
    changed = revised(graph, changes)
    row = dict(id=key, changes=changes, input_sha256=digest(changed))
    try:
        result = evaluate(changed)
    except (ValueError, ArithmeticError) as exc:
        return dict(row, status="ERROR", error=str(exc), checks={}, issues=[], resolved=[], regressions=[])
    new = {label(i) for i in result["issues"]}
    return dict(row, status=result["status"], checks=result["checks"], issues=result["issues"],
                node_status={k: v["status"] for k,v in result["nodes"].items()},
                resolved=sorted(old-new), regressions=sorted(new-old), result_sha256=digest(result))


def _grid(spec, baseline):
    graph, domains = spec["calculation"], spec["domains"]
    names = sorted(domains)
    grid = product(*(sorted(domains[k]["values"]) for k in names))
    old = {label(issue) for issue in baseline["issues"]}
    rows, ranked, total = [], [], 0
    for values in grid:
        changes = {k:v for k,v in zip(names, values, strict=True) if v != graph["inputs"][k]}
        if not changes:
            continue
        key = f"T{len(rows) + 1:04d}"
        row = _trial(key, graph, changes, old)
        penalty = _penalty(changes, graph, domains)
        row["distance"] = float(penalty)
        total += len(encode(row))
        require(total <= 64*1024*1024, "trial records exceed 64 MiB")
        rows.append(row)
        if row["status"] == "PASS":
            ranked.append((len(changes), penalty, key, row))
    return rows, [r[-1] for r in sorted(ranked)]


def _minimal(ranked):
    accepted, result = [], []
    for row in ranked:
        axes = frozenset(row["changes"])
        if not any(old <= axes for old in accepted):
            accepted.append(axes)
            result.append(dict(inputs=sorted(axes), witness=row["id"]))
    return result


def analyze(spec):
    graph = spec["calculation"]
    baseline = evaluate(graph)
    trials, ranked = _grid(spec, baseline) if baseline["issues"] else ([], [])
    changes, corrected, audit = {}, None, None
    if ranked:
        changes = ranked[0]["changes"]
        corrected = evaluate(revised(graph, changes))
        require(digest(corrected) == ranked[0]["result_sha256"] and corrected["status"] == "PASS",
                "chosen trial changed on fresh replay")
        audit = recheck(baseline, corrected, changes)
    fixed = {k: v for k, v in graph["inputs"].items() if k not in spec["domains"]}
    status = "PASS" if not baseline["issues"] else "UNVERIFIED" if ranked else "FAIL"
    errors = [r["id"] for r in trials if r["status"] == "ERROR"]
    stop = ("BASELINE_PASSED" if not baseline["issues"] else "MODEL_REPAIRED" if ranked
            else "INCOMPLETE" if errors else "NO_REPAIR_IN_DOMAIN")
    result = dict(schema=1, version=__version__, mode=graph["mode"], status=status,
                  engineering_release=False, native_status="NOT_RUN", source=spec["source"],
                  input_sha256=digest(spec), model_sha256=digest(dict(graph, inputs=fixed)),
                  requirements_sha256=_digest(_json(graph["requirements"])), domains=spec["domains"],
                  baseline=baseline, diagnosis=explain(spec, baseline, trials), trials=trials,
                  stop=stop, secondary=secondary(graph, trials, ranked),
                  incomplete=errors, minimal_sets=_minimal(ranked), order=[r["id"] for r in ranked],
                  selected=ranked[0]["id"] if ranked else None, changes=changes, corrected=corrected,
                  revalidation=audit, geometry_evaluated=False, physical_cause_confirmed=False)
    result["search_sha256"] = digest(result)
    return result


def search(request):
    """Return a complete bounded search using the machine graph only."""
    return analyze(normalize(request))
