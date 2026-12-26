"""Fixed registry of local computations. The request cannot start a process."""
from copy import deepcopy
import re

from .. import api, fea, optimize, sizing, verification
from .expressions import number
from .model import model
from .reviews import OPERATIONS as REVIEWS


def _calc(args, mode):
    if type(args) is not dict or not args or "status" in args:
        raise ValueError("calc requires one or more named outputs, excluding status")
    return dict(args, status="PASS")


def _select(args, mode):
    if type(args) is not dict or args.keys() != {"need", "candidates"}:
        raise ValueError("select requires need and candidates")
    need, pool = args["need"], args["candidates"]
    if (type(need) is not dict or not need or any(number(v) < 0 for v in need.values())
            or type(pool) is not list or not 1 <= len(pool) <= 4096):
        raise ValueError("expected nonnegative needs and 1..4096 candidates")
    seen, rows, feasible, currencies, missing = set(), [], [], set(), []
    for row in pool:
        fields = {"id", "complexity", "capacity"}
        if type(row) is not dict or not fields <= row.keys() <= fields | {"data", "quote"}:
            raise ValueError("expected id, capacity, complexity and optional data, quote")
        name, ratings = row["id"], row["capacity"]
        if (type(name) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name)
                or name.casefold() in seen or type(row.get("data", {})) is not dict):
            raise ValueError("invalid or repeated candidate id or invalid data")
        seen.add(name.casefold())
        if number(row["complexity"]) < 0 or type(ratings) is not dict or ratings.keys() != need.keys():
            raise ValueError("expected nonnegative complexity and capacity fields matching need")
        if any(number(v) < 0 for v in ratings.values()):
            raise ValueError("negative rating")
        margins = {k: number(ratings[k]-v) for k, v in need.items()}
        reasons = [k for k, v in margins.items() if v < 0]
        rows.append(dict(id=name, margins=margins, reasons=reasons))
        if reasons:
            continue
        if mode == "engineering":
            quote = row.get("quote")
            if (type(quote) is not dict or quote.keys() != {"amount", "currency", "source"}
                    or type(quote["amount"]) not in (int, float) or number(quote["amount"]) <= 0
                    or type(quote["currency"]) is not str or not re.fullmatch("[A-Z]{3}", quote["currency"])
                    or type(quote["source"]) is not str or not quote["source"].strip()):
                missing.append(name)
                continue
            currencies.add(quote["currency"])
        feasible.append(row)
    issue = None
    if missing:
        issue = "UNSUPPORTED_QUOTE"
    elif len(currencies) > 1:
        issue = "MIXED_CURRENCY"
    elif not feasible:
        issue = "NO_FEASIBLE_CANDIDATE"

    def rank(row):
        tie = (row["complexity"], row["id"])
        return tie if mode == "course" else (row["quote"]["amount"], *tie)

    ordered = sorted(feasible, key=rank) if not issue else []
    result = dict(status="FAIL" if issue else "PASS", need=need, screening=rows,
                  issue=issue, ranked=[r["id"] for r in ordered], selected=ordered[0] if ordered else None)
    if missing:
        result["unsupported"] = missing
    return result


def _scene(args, mode):
    from .scene import simulate
    return simulate(args)


def _axis(args, mode):
    # Legacy sizing requires a placeholder score. Equal scores remove its influence.
    # This operation checks feasibility only. Selection with quotes belongs to select.
    task = deepcopy(args)
    for key in ("motors", "screws", "bearings", "reducers"):
        for row in task[key]:
            row["cost_points"] = 1
    result = sizing.select(task)
    for row in result["combinations"]:
        del row["cost_points"]
    result["scope"] = "feasibility_only"
    return result


def _mechanism(args, mode):
    bundle = api.run(args)
    return dict(bundle.document, curves=bundle.curves)


def _mode(fn, args, mode):
    if args["mode"] != mode:
        raise ValueError("node mode differs from machine mode")
    return fn(args)


def _spatial(args, mode):
    from ..spatial import solve
    return solve(args)


def _multibody(args, mode):
    from ..multibody import solve
    return solve(args)


def _fem3d(args, mode):
    from ..fem3d import solve
    report = solve(args)
    # Mesh and field files are available via the dedicated solve command.
    report.pop("fields")
    return report


def _contact(args, mode):
    from ..contact import review
    return review(args)


OPERATIONS = {
    "contact": _contact,
    "fem3d": _fem3d,
    "multibody": _multibody,
    "spatial": _spatial,
    **REVIEWS,
    "model": lambda a, m: model(a),
    "calc": _calc,
    "select": _select,
    "scene": _scene,
    "mechanism": _mechanism,
    "sizing": _axis,
    "fea": lambda a, m: fea.solve(a),
    "clearance": lambda a, m: verification.clearance(a),
    "sweep": lambda a, m: verification.sweep(a),
    "shaft": lambda a, m: _mode(verification.solve, a, m),
    "optimize": lambda a, m: _mode(optimize.solve, a, m),
}
