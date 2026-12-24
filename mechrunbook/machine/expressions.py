"""Restricted scalar arithmetic and exact data references. No eval, imports or callbacks."""
import ast
from decimal import Decimal
import math
import operator
import re


# A minus sign within a field name is ambiguous. Use the bracket form for those keys.
PATH = re.compile(r"\$[A-Za-z][A-Za-z0-9_]*(?:(?:\.[A-Za-z0-9_]+)|(?:\[[A-Za-z0-9_-]+\]))*")
FUNC = {k: getattr(math, k) for k in (
    "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "exp", "log",
    "log10", "ceil", "floor", "hypot", "degrees", "radians")}
FUNC.update(min=min, max=max, abs=abs)
BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Pow: math.pow, ast.Mod: operator.mod}


class Missing(ValueError):
    """An unbound input or result field."""


def number(x):
    if type(x) not in (int, float) or not math.isfinite(x) or (type(x) is int and abs(x) > 2**53-1):
        raise ValueError("expected a finite real or exact integer up to 2^53-1")
    return x


def paths(value):
    if type(value) is dict:
        for field in value.values():
            yield from paths(field)
    elif type(value) is list:
        for field in value:
            yield from paths(field)
    elif type(value) is str:
        if value.startswith("$"):
            if not PATH.fullmatch(value):
                raise ValueError("invalid data reference: "+value)
            yield value
        elif value.startswith("=") and value != "==":
            yield from PATH.findall(value)


def keys(path):
    return re.findall(r"[A-Za-z0-9_-]+", path)


def fetch(path, env):
    value = env
    for key in keys(path):
        if type(value) is dict and key in value:
            value = value[key]
        elif type(value) in (list, tuple) and key.isdecimal() and len(key) < 10 and int(key) < len(value):
            value = value[int(key)]
        else:
            raise Missing(path)
    if value is None:
        raise Missing(path)
    return value


def _formula(expr, env):
    if len(expr) > 4096 or not expr.isascii() or "#" in expr or "\\" in expr:
        raise ValueError("invalid or oversized formula")
    refs = {}

    def substitute(match):
        key = "_r"+str(len(refs))
        refs[key] = number(fetch(match[0], env))
        return " "+key+" "

    # Prevent raw access to internal substitution names.
    if "_r" in PATH.sub("", expr):
        raise ValueError("reserved token")
    code = PATH.sub(substitute, expr).strip()
    try:
        tree = ast.parse(code, mode="eval")
    except SyntaxError as exc:
        raise ValueError("invalid formula") from exc
    if sum(1 for _ in ast.walk(tree)) > 256:
        raise ValueError("formula exceeds 256 syntax nodes")

    def compute(node):
        if isinstance(node, ast.Constant):
            value = number(node.value)
            if type(value) is float and Decimal(ast.get_source_segment(code, node)) != Decimal(str(value)):
                raise ValueError("loss of precision in literal")
            return value
        if isinstance(node, ast.Name):
            if node.id == "pi":
                return math.pi
            if node.id in refs:
                return refs[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = compute(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and type(node.op) in BIN:
            left, right = compute(node.left), compute(node.right)
            value = number(BIN[type(node.op)](left, right))
            if (not value and left and right
                    and isinstance(node.op, (ast.Mult, ast.Div, ast.Pow))):
                raise ValueError("numeric underflow")
            return value
        if (isinstance(node, ast.Call) and not node.keywords and isinstance(node.func, ast.Name)
                and node.func.id in FUNC and node.args):
            return number(FUNC[node.func.id](*(compute(arg) for arg in node.args)))
        raise ValueError("only arithmetic, pi, approved functions and references are allowed")

    return compute(tree.body)


def resolve(value, env):
    if type(value) is dict:
        return {k: resolve(v, env) for k, v in value.items()}
    if type(value) is list:
        return [resolve(v, env) for v in value]
    if type(value) is str:
        if value.startswith("$"):
            return fetch(value, env)
        if value.startswith("=") and value != "==":
            return _formula(value[1:], env)
    return value
