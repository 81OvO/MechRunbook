"""Parse a small scalar language into a bounded stack program. Never run input code."""
import ast
from decimal import Decimal
import keyword
import math
import operator
import re

_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Pow: math.pow}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCTIONS = {name: (getattr(math, name), 1, 1) for name in (
    "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "ceil", "floor", "exp", "log")}
_FUNCTIONS.update(abs=(abs, 1, 1), atan2=(math.atan2, 2, 2), hypot=(math.hypot, 2, 16),
                  min=(min, 2, 16), max=(max, 2, 16))


def identifier(name):
    if (type(name) is not str or not re.fullmatch("[A-Za-z_][A-Za-z_0-9]{0,47}", name)
            or name in _FUNCTIONS or name == "pi" or keyword.iskeyword(name)):
        raise ValueError("invalid or reserved identifier")
    return name


def scalar(value):
    if (type(value) not in (int, float) or not -1e100 <= value <= 1e100
            or 0 < abs(value) < 1e-100 or type(value) is int and abs(value) > 2**53):
        raise ValueError("scalar outside supported range")
    return value


def parse(expr, available):
    if (type(expr) is not str or not 1 <= len(expr) <= 512 or
            not re.fullmatch(r"[A-Za-z_0-9 ().,+*/-]+", expr)):
        raise ValueError("expected a short, single-line scalar expression")
    expr = expr.strip()
    try:
        root = ast.parse(expr, mode="eval").body
    except (SyntaxError, RecursionError, ValueError) as exc:
        raise ValueError("invalid expression") from exc
    if sum(1 for _ in ast.walk(root)) > 128:
        raise ValueError("expression too large")
    program, inputs = [], set()

    def emit(node):
        if type(node) is ast.Constant:
            literal = ast.get_source_segment(expr, node)
            if not re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", literal):
                raise ValueError("expected decimal literal")
            value = scalar(node.value)
            if Decimal(literal) != Decimal(str(value)):
                raise ValueError("literal loses precision")
            program.append((None, float(value)))
        elif type(node) is ast.Name and node.id == "pi":
            program.append((None, math.pi))
        elif type(node) is ast.Name and node.id in available:
            inputs.add(node.id)
            program.append((None, node.id))
        elif type(node) is ast.BinOp and type(node.op) in _BINARY:
            if type(node.op) is ast.Pow:
                power = node.right
                if type(power) is ast.UnaryOp and type(power.op) in _UNARY:
                    power = power.operand
                if type(power) is not ast.Constant or type(power.value) is not int or power.value > 8:
                    raise ValueError("power must be an integer literal in [-8, 8]")
            emit(node.left)
            emit(node.right)
            program.append((_BINARY[type(node.op)], 2))
        elif type(node) is ast.UnaryOp and type(node.op) in _UNARY:
            emit(node.operand)
            program.append((_UNARY[type(node.op)], 1))
        elif (type(node) is ast.Call and type(node.func) is ast.Name
              and node.func.id in _FUNCTIONS and not node.keywords):
            fn, lo, hi = _FUNCTIONS[node.func.id]
            if not lo <= len(node.args) <= hi:
                raise ValueError("wrong function arity")
            for arg in node.args:
                emit(arg)
            program.append((fn, len(node.args)))
        else:
            raise ValueError("unknown, forward or unsupported expression")

    emit(root)
    return program, inputs


def evaluate(program, env):
    stack = []
    for fn, operand in program:
        if fn is None:
            stack.append(float(env[operand]) if type(operand) is str else operand)
        else:
            args = stack[-operand:]
            del stack[-operand:]
            value = float(fn(*args))
            if not math.isfinite(value) or abs(value) > 1e100 or 0 < abs(value) < 1e-100:
                raise ArithmeticError("out of range")
            if value == 0 and (fn is math.exp or fn is math.pow and args[0] != 0):
                raise ArithmeticError("underflow")
            stack.append(value)
    return stack[0]
