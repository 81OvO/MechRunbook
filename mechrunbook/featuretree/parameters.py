"""Resolve scalar design parameters without executing input or loading a CAD kernel."""
import re

from ..machine.expressions import FUNC, _formula, number
from ..solid.spec import require


def identifier(value):
    require(type(value) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,47}", value),
            "expected an ASCII identifier starting with a letter, length 1 to 48")
    return value


def _formula_text(text, used):
    require(text.isascii() and len(text) <= 512 and "$" not in text, "invalid parameter expression")

    def replace(match):
        name = match[0]
        if name in FUNC or name == "pi":
            return name
        used.add(name)
        return "$" + name

    return re.sub(r"\b[A-Za-z][A-Za-z0-9_]*\b", replace, text)


def evaluate(value, parameters, used=None):
    """Resolve one number or expression. Optionally collect the names it references."""
    try:
        if type(value) is str:
            names = set()
            formula = _formula_text(value, names)
            missing = names.difference(parameters)
            require(not missing, f"unknown parameters {sorted(missing)}")
            value = _formula(formula, parameters)
            if used is not None:
                used.update(names)
        require(abs(number(value)) <= 1e7, "scalar magnitude exceeds 1e7")
        return float(value)
    except (ArithmeticError, TypeError, RecursionError) as exc:
        raise ValueError(f"invalid scalar expression: {exc}") from exc


def parameter_graph(definitions):
    require(type(definitions) is dict and len(definitions) <= 256,
            "expected an object of at most 256 parameters")
    graph = {}
    for name, value in definitions.items():
        require(identifier(name) != "pi" and name not in FUNC, f"reserved parameter {name}")
        references = set()
        if type(value) is str:
            _formula_text(value, references)
        graph[name] = sorted(references)

    result = {}

    def visit(name, path):
        if name in result:
            return
        require(name in graph, "unknown parameter " + name)
        require(name not in path, "parameter cycle " + " -> ".join([*path, name]))
        for dep in graph[name]:
            visit(dep, [*path, name])
        try:
            result[name] = evaluate(definitions[name], result)
        except ValueError as exc:
            raise ValueError(f"parameters.{name}: {exc}") from exc

    for name in sorted(graph):
        visit(name, [])
    return result, graph


def resolve_parameters(definitions):
    """Resolve a complete scalar table in dependency order, including forward references."""
    return parameter_graph(definitions)[0]
