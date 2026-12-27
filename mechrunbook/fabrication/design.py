"""Resolve bounded numeric design variables. Coordinates and dimensions are in mm."""
from math import dist, hypot, radians, tan

from ..machine.expressions import PATH, resolve as expression
from ..solid.spec import fields, identifier, require


def vector_add(point, direction, factor):
    return [x+factor*y for x, y in zip(point, direction, strict=True)]


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def cross(a, b):
    x, y, z = a
    i, j, k = b
    return [y*k-z*j, z*i-x*k, x*j-y*i]


def unit(v):
    length = hypot(*v)
    require(length >= 1e-8, "degenerate direction")
    return [x/length for x in v]


def bounded(value, lo=-100000, hi=100000):
    require(type(value) in (float, int) and lo <= value <= hi,
            f"expected a scalar in [{lo}, {hi}]")
    return value


def sequence(items, lo, hi):
    require(type(items) is list and lo <= len(items) <= hi,
            f"expected an array with {lo} to {hi} entries")
    return items


def resolve(request):
    require(type(request) is dict and request.get("type") in ("sheet", "frame"), "expected sheet or frame")
    basic = {"schema", "unit", "type", "revision"}
    require(type(request.get("schema")) is int and request["schema"] == 1 and request.get("unit") == "mm",
            "expected schema 1 with unit mm")
    rev = request.get("revision")
    require(type(rev) is str and rev.isascii() and rev.isprintable() and rev.strip() and len(rev) <= 64,
            "revision must be a short nonempty ASCII label")
    params = request.get("parameters", {})
    require(type(params) is dict and len(params) <= 128, "expected at most 128 parameters")
    for key, value in params.items():
        identifier(key)
        bounded(value)
    used = set()

    def number(raw, lo=-100000, hi=100000):
        if type(raw) is str:
            require(len(raw) <= 256 and (raw.startswith("=") or PATH.fullmatch(raw)), "invalid dimension formula")
            used.update(path[1:] for path in PATH.findall(raw))
            try:
                raw = expression(raw, params)
            except (ArithmeticError, TypeError, RecursionError) as exc:
                raise ValueError("invalid dimension formula") from exc
        return bounded(raw, lo, hi)

    def vector(raw, count=3):
        return [number(v) for v in sequence(raw, count, count)]

    model = {key: request[key] for key in basic}
    if model["type"] == "sheet":
        fields(request, basic | {"width_mm", "thickness_mm", "k_factor", "runs_mm", "bends",
                                 "clearance_mm"}, {"parameters", "fold_order"})
        runs = [number(v, .1, 20000) for v in sequence(request["runs_mm"], 2, 13)]
        count = len(runs)-1
        bends = []
        for b in sequence(request["bends"], count, count):
            fields(b, {"inside_radius_mm", "angle_deg"})
            angle = number(b["angle_deg"], -175, 175)
            require(abs(angle) >= 1, "minimum bend magnitude is one degree")
            bends.append(dict(angle_deg=angle, inside_radius_mm=number(b["inside_radius_mm"], .1, 1000)))
        ids = list(range(1, count+1))
        order = sequence(request.get("fold_order", ids), count, count)
        require(all(type(i) is int for i in order) and sorted(order) == ids, "expected 1-based bend permutation")
        model.update(width_mm=number(request["width_mm"], .1, 20000), runs_mm=runs, bends=bends,
                     fold_order=order, thickness_mm=number(request["thickness_mm"], .05, 100),
                     k_factor=number(request["k_factor"], 0, 1),
                     clearance_mm=number(request["clearance_mm"], 0, 100))
    else:
        fields(request, basic | {"members", "welds"}, {"parameters"})
        ids, member_ids = set(), set()
        for group, count in (("members", 32), ("welds", 64)):
            rows = model[group] = []
            for item in sequence(request[group], 2 if group == "members" else 0, count):
                specs = ({"width_axis", "section_mm", "trim_mm", "mitre_deg"} if group == "members"
                         else {"members", "a_dir", "b_dir", "leg_mm"})
                fields(item, {"id", "start_mm", "end_mm"} | specs)
                name = identifier(item["id"])
                require(name.lower() not in ids, "duplicate id")
                ids.add(name.lower())
                p, q = vector(item["start_mm"]), vector(item["end_mm"])
                length = dist(p, q)
                require(.1 <= length <= 30000, "unsupported path length")
                axis = unit(vector_add(q, p, -1))
                row = dict(id=name, start_mm=p, end_mm=q, length_mm=length, axis=axis)
                if group == "members":
                    member_ids.add(name)
                    w, h, t = vector(item["section_mm"])
                    require(.1 <= t and 2*t+.1 <= min(w, h) and max(w, h) <= 2000, "invalid hollow section")
                    a = unit(vector(item["width_axis"]))
                    require(abs(dot(a, axis)) < 1e-10, "width_axis must be perpendicular to member")
                    trims = vector(item["trim_mm"], 2)
                    angles = vector(item["mitre_deg"], 2)
                    require(min(trims) >= 0 and max(map(abs, angles)) <= 70, "invalid trim or mitre")
                    sa, sb = [tan(radians(v)) for v in angles]
                    net = length-sum(trims)
                    require(net-abs(sa-sb)*w/2 >= .1, "end planes cross or consume the member")
                    row.update(width_axis=a, section_mm=[w, h, t], trim_mm=trims,
                               mitre_deg=angles, cut_length_mm=net)
                else:
                    a, b = (unit(vector(item[key])) for key in ("a_dir", "b_dir"))
                    require(max(abs(dot(a, b)), abs(dot(a, axis)), abs(dot(b, axis))) < 1e-10,
                            "weld axis and both legs must be mutually perpendicular")
                    pair = sequence(item["members"], 2, 2)
                    require(all(identifier(v) in member_ids for v in pair) and pair[0] != pair[1],
                            "weld must name two distinct members")
                    row.update(members=pair, a_dir=a, b_dir=b, leg_mm=number(item["leg_mm"], .1, 100))
                rows.append(row)
    require(used == params.keys(), "unused design parameters: "+str(sorted(params.keys()-used)))
    return model
