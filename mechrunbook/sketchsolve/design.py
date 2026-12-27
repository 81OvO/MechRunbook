"""Resolve linked specifications and solve all revisions of a planar design."""
from .. import __version__
from ..agent.cli import _json, _digest
from ..featuretree.parameters import evaluate, identifier, parameter_graph
from ..featuretree.plan import compile_tree
from ..solid.spec import fields, require
from .constraints import constraints, variables
from .solver import compute


def header(op, status):
    return dict(tool="sketchsolve " + op, schema=1, version=__version__, status=status, units="mm",
                native_status="NOT_RUN", engineering_release=False, manufacturing_release=False,
                safety_release=False, limits=[
                    "First-order local rank and finite probe estimates. Other branches may exist.",
                    "A prior solution seeds each edit. No proof of continuity between discrete revisions.",
                    "The native source rebuilds evaluated feature dimensions. Native sketch relations, "
                    "execution, saving and reopening are unverified."])


def _inputs(request, coordinates):
    """Each named family exports the same numeric columns for every row."""
    definitions = request.get("parameters", {})
    families = request.get("families", {})
    require(type(definitions) is dict and type(families) is dict and len(families) <= 32,
            "expected parameters and up to 32 families")
    names, selected = set(definitions), {}
    for group, data in families.items():
        identifier(group)
        fields(data, {"select", "rows"})
        options = data["rows"]
        require(type(options) is dict and 1 <= len(options) <= 128, "expected 1 to 128 family rows")
        selected[group] = identifier(data["select"])
        require(selected[group] in options, "unknown specification for " + group)
        columns = None
        for key, row in options.items():
            identifier(key)
            require(type(row) is dict and row, "expected a non-empty numeric family row")
            if columns is None:
                columns = set(row)
            require(columns == row.keys(), "inconsistent family columns for " + group)
            for name, value in row.items():
                identifier(name)
                require(type(value) in (int, float), "family columns must be numeric")
                evaluate(value, {})
        require(not names & columns, "family column collision in " + group)
        names.update(columns)
    require(not names.intersection(coordinates), "parameter shadows a sketch coordinate")
    edits = request.get("revisions", [])
    require(type(edits) is list and len(edits) <= 11, "at most 11 revisions after base")
    identifiers = {"base"}
    current = definitions.copy()
    for index, edit in enumerate([{"id": "base"}, *edits]):
        fields(edit, {"id"}, {"set", "select"})
        key = identifier(edit["id"])
        updates, choices = edit.get("set", {}), edit.get("select", {})
        require(type(updates) is dict and type(choices) is dict, "expected set and select objects")
        if index:
            require(key not in identifiers, "duplicate revision id " + key)
            require(updates or choices, "empty revision")
            identifiers.add(key)
        for name, value in updates.items():
            require(type(definitions.get(name)) in (int, float) and type(value) in (int, float),
                    "only independent numeric drivers are editable")
            current[name] = value
        for group, option in choices.items():
            require(group in families and identifier(option) in families[group]["rows"],
                    f"unknown family or option {group}")
            selected[group] = option
        table = current.copy()
        for group, option in selected.items():
            table.update(families[group]["rows"][option])
        params, graph = parameter_graph(table)
        yield key, selected.copy(), params, graph


def _evaluate_checks(request, params, env):
    rows = request.get("checks", [])
    require(type(rows) is list and len(rows) <= 96, "expected up to 96 clearance checks")
    checks, graph = [], {}
    for check in rows:
        fields(check, {"id", "value", "min"})
        label = identifier(check["id"])
        require(label not in graph, "duplicate check id " + label)
        used = set()
        value = evaluate(check["value"], env, used)
        minimum = evaluate(check["min"], params, used)
        graph[label] = sorted(used)
        checks.append(dict(id=label, value_mm=value, minimum_mm=minimum,
                           margin_mm=value-minimum, passed=value >= minimum))
    return checks, graph


def _bind(request, env, coordinates, graph):
    """Map a solved sketch to numeric inputs of an ordinary editable feature tree."""
    template = request["tree"]
    fields(template, {"bindings", "features"})
    bindings = template["bindings"]
    require(type(bindings) is dict and 1 <= len(bindings) <= 256, "expected 1 to 256 bindings")
    values, consumed = {}, set()
    for name, formula in bindings.items():
        used = set()
        values[identifier(name)] = evaluate(formula, env, used)
        graph[name] = sorted(used)
        consumed.update(used)
    require(consumed.intersection(coordinates), "tree must consume solved coordinates or radii")
    return dict(schema="featuretree/1", units="mm", id=request["id"],
                parameters=values, features=template["features"])


def _no_dead_parameters(graph):
    active = {name for group, refs in graph.items() if group != "parameters"
              for deps in refs.values() for name in deps}
    # The graph may have been written in any order.
    pending = list(active)
    while pending:
        for name in graph["parameters"].get(pending.pop(), []):
            if name not in active:
                active.add(name)
                pending.append(name)
    dead = graph["parameters"].keys() - active
    require(not dead, "unused parameters " + str(sorted(dead)))


def _changes(previous, current):
    return sorted(name for name, value in current.items()
                  if previous is None or previous.get(name) != value)


def _feature_fingerprints(plan):
    """Ignore global operation numbers so unrelated later features can remain unchanged."""
    ops = {op["id"]: {k: value for k, value in op.items() if k != "id"} for op in plan["operations"]}
    return {f["id"]: _digest(_json(dict(placement=f.get("offset"),
                                        steps=[ops[key] for key in f["operations"]])))
            for f in plan["features"]}


def analyze(request):
    fields(request, {"schema", "id", "units", "points", "constraints"},
           {"parameters", "families", "circles", "revisions", "checks", "tree"})
    require(request["schema"] == "sketchsolve/1" and request["units"] == "mm",
            "expected sketchsolve/1 and mm")
    identifier(request["id"])
    data = _json(request)
    require(len(data) <= 1048576, "canonical input exceeds 1 MiB")
    start = variables(request)
    seed_from, prior, prior_model, compared_with = None, None, None, None
    results, models = [], {}
    operations = 0
    for key, selection, params, parameters in _inputs(request, start):
        changed = _changes(prior and prior["parameters"], params)
        require(prior is None or changed, f"revision {key} does not change a parameter")
        rows, refs = constraints(request, params)
        analysis = compute(start, request.get("circles", {}), rows)
        graph = dict(parameters=parameters, constraints=refs, checks={}, bindings={})
        dimensions = {name: target for name, _, _, target in rows if target is not None}
        result = dict(id=key, selected=selection, parameters=params, dimensions=dimensions,
                      dependencies=graph, seed_from=seed_from, changed_parameters=changed,
                      changed_dimensions=_changes(prior and prior["dimensions"], dimensions),
                      previous_sha256=prior["revision_sha256"] if prior else None, **analysis)
        if analysis["status"] == "SOLVED":
            start, seed_from = analysis["coordinates_mm"], key
            env = {**params, **start}
            checks, graph["checks"] = _evaluate_checks(request, params, env)
            result["checks"] = checks
            if any(not c["passed"] for c in checks):
                result.update(status="FAIL", diagnosis="CHECK_FAILED", issues=["CHECK_FAILED"])
            if "tree" in request and result["status"] == "SOLVED":
                tree = _bind(request, env, start, graph["bindings"])
                plan = compile_tree(tree)
                operations += len(plan["operations"])
                require(operations <= 512, "at most 512 operations across revisions")
                fingerprints = _feature_fingerprints(plan)
                result.update(tree_input_sha256=_digest(_json(tree)), bindings=tree["parameters"],
                              operation_count=len(plan["operations"]),
                              compared_with=compared_with,
                              changed_features=_changes(prior_model, fingerprints))
                prior_model, compared_with = fingerprints, key
                models[key] = tree
            if "tree" not in request or key in models:
                _no_dead_parameters(graph)
        result["revision_sha256"] = _digest(_json(result))
        results.append(result)
        prior = result
    blocked = [row["id"] for row in results if row["status"] != "SOLVED"]
    worst = max(results, key=lambda row: {"SOLVED": 0, "UNVERIFIED": 1, "FAIL": 2}[row["status"]])
    report = dict(header("solve", worst["status"]), input_sha256=_digest(data), id=request["id"],
                  diagnosis=worst["diagnosis"], blocking_revisions=blocked, revisions=results)
    return report, models


def solve(request):
    """Solve and diagnose every linked sketch revision. No CAD kernel is needed."""
    return analyze(request)[0]
