"""Bounded, ordered graph. Resolve scalars and reject unused inputs before OCCT."""
from math import dist, hypot
import re

from ..machine.expressions import FUNC, _formula
from ..solid.spec import OPS, feature, fields, identifier, require, scalar


def array(value, low, high):
    require(type(value) is list and low <= len(value) <= high, f"expected {low} to {high} entries")
    return value


def vector(value, evaluate=scalar, *, direction=False):
    result = [evaluate(x) for x in array(value, 3, 3)]
    require(not direction or hypot(*result) > 1e-8, "zero direction")
    return result


def check(item, known):
    require(type(item) is dict, "expected a check object")
    kind = item.get("kind")
    data = dict(id=identifier(item.get("id")), kind=kind)
    if kind in ("clearance", "overlap"):
        unit = "min_mm" if kind == "clearance" else "min_mm3"
        fields(item, {"id", "kind", "a", "b", unit})
        require(identifier(item["a"]) in known and identifier(item["b"]) in known
                and item["a"] != item["b"], "expected two distinct earlier bodies")
        require(scalar(item[unit]) >= (0 if kind == "clearance" else 1e-7), "invalid pair limit")
        return dict(item)
    name = data["body"] = identifier(item.get("body"))
    require(name in known, "unknown check body")
    if kind == "thickness":
        fields(item, {"id", "kind", "body", "lines", "min_mm"})
        require(scalar(item["min_mm"]) > 0, "expected positive thickness limit")
        data.update(min_mm=item["min_mm"], lines=[])
        for line in array(item["lines"], 1, 64):
            fields(line, {"through", "direction"})
            data["lines"].append(dict(through=vector(line["through"]),
                                      direction=vector(line["direction"], direction=True)))
    elif kind == "surface":
        fields(item, {"id", "kind", "body", "min_radius_mm"}, {"grid"})
        n = item.get("grid", 5)
        require(type(n) is int and 3 <= n <= 15, "expected surface grid 3 to 15")
        require(scalar(item["min_radius_mm"]) >= 0, "negative curvature radius limit")
        data.update(min_radius_mm=item["min_radius_mm"], grid=n)
    elif kind == "turn":
        fields(item, {"id", "kind", "body", "axis", "origin", "stations_mm", "min_deg", "max_deg"})
        a, b = map(scalar, array(item["stations_mm"], 2, 2))
        lo, hi = scalar(item["min_deg"]), scalar(item["max_deg"])
        require(b-a > 1e-5 and -180 <= lo <= hi <= 180, "invalid turn stations or angle limits")
        data.update(axis=vector(item["axis"], direction=True), origin=vector(item["origin"]),
                    stations_mm=[a, b], min_deg=lo, max_deg=hi)
    else:
        raise ValueError("unknown inspection kind")
    return data


def resolve(request):
    fields(request, {"schema", "revision", "units", "features", "outputs", "checks"}, {"parameters"})
    require(type(request["schema"]) is int and request["schema"] == 1 and request["units"] == "mm",
            "expected schema 1 and units mm")
    rev = request["revision"]
    require(type(rev) is str and 1 <= len(rev) <= 64 and rev.strip() == rev and rev.isprintable(),
            "expected a printable revision")
    parameters, used = request.get("parameters", {}), set()
    require(type(parameters) is dict and len(parameters) <= 128, "expected up to 128 parameters")
    for key, value in parameters.items():
        require(identifier(key) != "pi" and key not in FUNC, "reserved parameter " + key)
        scalar(value)

    def evaluate(value):
        if type(value) is str:
            require("$" not in value and len(value) <= 512, "invalid scalar expression")

            def reference(match):
                name = match[0]
                if name in parameters:
                    used.add(name)
                    return "$" + name
                require(name == "pi" or name in FUNC, "unknown parameter " + name)
                return name

            value = _formula(re.sub(r"\b[A-Za-z][A-Za-z0-9_]*\b", reference, value), parameters)
        return scalar(value)

    def section(data):
        fields(data, {"origin", "profile"}, {"axis", "x_dir"})
        # Share the 2D arc and local-frame grammar with solid extrusions.
        entry = feature(dict(data, id="section", op="extrude", height=1), parameters, used)
        require(len(entry["profile"]) <= 64, "too many profile entries")
        return {key: entry[key] for key in data}

    def resolve_row(row):
        op = row.get("op")
        require(type(op) is str, "expected feature operation")
        if op in OPS:
            return feature(row, parameters, used)
        if op == "derive":
            fields(row, {"op", "id", "base"}, {"origin", "axis", "angle", "shift", "mirror"})
            mirror = row.get("mirror", False)
            require(type(mirror) is bool, "expected boolean mirror")
            values = {k: vector(row[k], evaluate, direction=k == "axis")
                      for k in ("origin", "axis", "shift") if k in row}
            if "angle" in row:
                values["angle"] = evaluate(row["angle"])
            require(mirror or values.get("angle") or any(values.get("shift", [])),
                    "derive requires motion or mirror")
            return dict(row, **values)
        if op == "split":
            fields(row, {"op", "id", "base", "positive", "origin", "axis"})
            return dict(row, origin=vector(row["origin"], evaluate),
                        axis=vector(row["axis"], evaluate, direction=True))
        if op == "loft":
            fields(row, {"op", "id", "sections"}, {"ruled"})
            require(type(row.get("ruled", False)) is bool, "expected boolean ruled")
            sections = [section(s) for s in array(row["sections"], 2, 24)]
            require(all(dist(a["origin"], b["origin"]) > 1e-5 for a, b in zip(sections, sections[1:])),
                    "coincident loft stations")
            return dict(row, sections=sections)
        if op == "sweep":
            fields(row, {"op", "id", "profile", "path"}, {"guide", "x_dir"})
            values = dict(profile=section(dict(origin=[0, 0, 0], profile=row["profile"]))["profile"])
            for key in ("path", "guide"):
                if key in row:
                    path = [vector(p, evaluate) for p in array(row[key], 2, 32)]
                    require(all(dist(a, b) > 1e-5 for i, a in enumerate(path) for b in path[i+1:]),
                            "coincident curve points")
                    values[key] = path
            if "x_dir" in row:
                values["x_dir"] = vector(row["x_dir"], evaluate, direction=True)
            return dict(row, **values)
        raise ValueError("unknown operation " + op)

    rows, known, consumed, folded = [], set(), set(), set()
    for i, row in enumerate(array(request["features"], 1, 128)):
        try:
            require(type(row) is dict, "expected a feature object")
            resolved = resolve_row(row)
            for key in ("base", "tool"):
                if key in resolved:
                    name = identifier(row[key])
                    require(name in known, key + " must name an earlier feature")
                    consumed.add(name)
            if "tool" in resolved:
                require(row["tool"] != row["base"], "same tool and base")
            for key in ("id", "positive"):
                if key in resolved:
                    name = identifier(resolved[key])
                    require(name.lower() not in folded, "duplicate or case-colliding feature id")
                    known.add(name)
                    folded.add(name.lower())
            rows.append(resolved)
        except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
            raise ValueError(f"features[{i}]: {exc}") from exc
    outputs = [identifier(s) for s in array(request["outputs"], 1, 16)]
    require(len(outputs) == len(set(outputs)) and set(outputs) <= known, "unknown or duplicate output")
    checks = [check(c, known) for c in array(request["checks"], 0, 128)]
    require(len({c["id"] for c in checks}) == len(checks), "duplicate check id")
    examined = {c[k] for c in checks for k in ("body", "a", "b") if k in c}
    require(len(examined.union(outputs)) <= 32, "at most 32 exported solids including witnesses")
    require(known <= consumed.union(outputs, examined), "unused body in graph")
    require(parameters.keys() == used, "unused parameter in graph")
    return rows, checks
