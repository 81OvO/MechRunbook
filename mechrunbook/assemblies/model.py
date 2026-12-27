"""Expand a bounded design graph into named occurrences and interface contracts."""

from math import hypot, radians

from ..machine.expressions import paths, resolve
from ..solid.spec import fields, identifier, require, scalar


def table(obj, limit=128, *, empty=False):
    require(type(obj) is dict and (empty or obj) and len(obj) <= limit, "bad definition table")
    for key in obj:
        identifier(key)
    return obj


def sequence(items, limit, *, empty=False):
    require(type(items) is list and (empty or items) and len(items) <= limit, "bad list or size")
    return items


def vector(v, direction=False):
    require(type(v) is list and len(v) == 3, "expected 3-vector")
    v = [scalar(x) for x in v]
    if direction:
        length = hypot(*v)
        require(length > 1e-10, "zero direction")
        v = [x / length for x in v]
    return v


def refs(obj):
    result = set()
    for path in paths(obj):
        result.add(identifier(path[1:]))
    return sorted(result)


def address(value):
    require(type(value) is str and 1 <= len(value) <= 1024, "invalid occurrence path")
    for name in value.split("/"):
        identifier(name)
    return value


def endpoint(value):
    require(type(value) is str and value.count(".") == 1, "expected occurrence.datum")
    path, name = value.split(".")
    return address(path), identifier(name)


def validate(request):
    fields(request, {"schema", "units", "angle_unit", "root", "drivers", "parts", "groups",
                     "configurations", "revisions"})
    require(type(request["schema"]) is int and request["schema"] == 1, "expected schema 1")
    require(request["units"] == "mm" and request["angle_unit"] == "deg", "expected mm and deg")
    parts, groups = table(request["parts"]), table(request["groups"])
    require(identifier(request["root"]) in groups and not parts.keys() & groups.keys(),
            "invalid root or ambiguous product names")
    table(request["drivers"], empty=True)
    for part in parts.values():
        fields(part, {"solid", "material", "density_kg_m3"}, {"datums"})
        identifier(part["material"])
        table(part.get("datums", {}), empty=True)
        require(type(part["solid"]) is dict, "expected solid model")
    for group in groups.values():
        fields(group, {"children"}, {"mates"})
        for child in sequence(group["children"], 256):
            fields(child, {"id"}, {"part", "group", "at_mm", "axis", "deg", "repeat"})
            identifier(child["id"])
            require(("part" in child) != ("group" in child), "expected one part or group")
            key, model = ("part", parts) if "part" in child else ("group", groups)
            require(identifier(child[key]) in model, "missing product")
        sequence(group.get("mates", []), 256, empty=True)
    configs = table(request["configurations"], 32)
    options = {"drivers", "suppress", "replace"}
    for config in configs.values():
        fields(config, set(), options)
    ids = set()
    for rev in sequence(request["revisions"], 16):
        fields(rev, {"id", "configuration"}, options)
        require(identifier(rev["id"]) not in ids, "duplicate revision")
        ids.add(rev["id"])
        require(identifier(rev["configuration"]) in configs, "unknown configuration")


def settings(request, revision):
    raw = request["drivers"].copy()
    roots = {name for name, value in raw.items() if type(value) in (int, float)}
    swap, hide = {}, set()
    for layer in (request["configurations"][revision["configuration"]], revision):
        for name, val in table(layer.get("drivers", {}), empty=True).items():
            require(name in roots, "override must target an independent driver")
            raw[name] = scalar(val)
        for path in sequence(layer.get("suppress", []), 512, empty=True):
            require(address(path) not in hide, "duplicate suppression")
            hide.add(path)
        changes = layer.get("replace", {})
        require(type(changes) is dict and len(changes) <= 512, "invalid replacement map")
        for path, part in changes.items():
            require(address(path) not in swap and identifier(part) in request["parts"],
                    "duplicate replacement or missing part")
            swap[path] = part
    values, dependencies = {}, {key: refs(v) for key, v in raw.items()}
    for _ in range(len(raw)):
        for key in sorted(raw.keys() - values.keys()):
            if all(dep in values for dep in dependencies[key]):
                require(type(raw[key]) in (int, float, str), "expected driver value or formula")
                values[key] = scalar(resolve(raw[key], values))
    require(values.keys() == raw.keys(), "unbound or cyclic drivers")
    return values, dependencies, swap, hide


def matrix(transform):
    return [[transform.Value(i, j) for j in range(1, 5)] for i in range(1, 4)]


def occurrences(k, spec):
    start = vector(spec.get("at_mm", [0, 0, 0]))
    direction = vector(spec.get("axis", [0, 0, 1]), True)
    angle = radians(scalar(spec.get("deg", 0)))
    count, step = 1, [0, 0, 0]
    if "repeat" in spec:
        rep = spec["repeat"]
        fields(rep, {"count", "step_mm"})
        count, step = rep["count"], vector(rep["step_mm"])
        require(type(count) is int and 1 <= count <= 512, "bad repeat count")
    for i in range(count):
        name = spec["id"] + ("_" + str(i + 1) if "repeat" in spec else "")
        pose = k.gp_Trsf()
        pose.SetRotation(k.gp_Ax1(k.gp_Pnt(), k.gp_Dir(*direction)), angle)
        pose.SetTranslationPart(k.gp_Vec(*(scalar(p + i * d) for p, d in zip(start, step))))
        yield identifier(name), pose


def contract(obj, prefix):
    is_fit = type(obj) is dict and obj.get("kind") == "fit"
    fields(obj, {"id", "a", "b", "kind"} | ({"clearance_mm", "engagement_mm"} if is_fit else set()),
           {"optional"})
    require(is_fit or obj["kind"] == "contact", "bad mate type")
    require(type(obj.get("optional", False)) is bool, "expected optional flag")
    if is_fit:
        band = obj["clearance_mm"]
        require(type(band) is list and len(band) == 2 and
                0 <= scalar(band[0]) <= scalar(band[1]) and scalar(obj["engagement_mm"]) > 0,
                "invalid diametral clearance or engagement")
    a, b = endpoint(obj["a"]), endpoint(obj["b"])
    require(a[0] != b[0], "self mate")
    return dict(obj, id=prefix + identifier(obj["id"]), a=prefix + obj["a"], b=prefix + obj["b"])


def expand(k, request, revision):
    drivers, deps, swap, hide = settings(request, revision)
    groups = request["groups"]
    nodes, mates = {}, {}
    used = set()

    def visit(path, kind, code, local, parent, direct, stack):
        require(path not in nodes and len(nodes) < 768 and len(stack) <= 12, "duplicate or oversized tree")
        require(code not in stack, "cyclic assembly")
        active = (parent is None or parent["active"]) and path not in hide
        world = parent["world"].Multiplied(local) if parent else local
        require(max(abs(v) for v in world.TranslationPart().Coord()) <= 1e7, "world position out of range")
        node = nodes[path] = dict(path=path, kind=kind, base=code, product=code, active=active,
                                  local=local, world=world, drivers=direct, children=[])
        if path in swap:
            require(kind == "part" and active and swap[path] != code, "invalid or suppressed replacement")
            node["product"] = swap[path]
        if kind == "part":
            return
        used.add(code)
        prefix = path + "/" if path else ""
        for item in groups[code]["children"]:
            category = "part" if "part" in item else "group"
            for name, loc in occurrences(k, resolve(item, drivers)):
                child = prefix + name
                visit(child, category, item[category], loc, node, refs(item), stack + [code])
                if nodes[child]["active"]:
                    node["children"].append(child)
        require(not active or node["children"], "empty active assembly")
        for raw in groups[code].get("mates", []):
            row = contract(resolve(raw, drivers), prefix)
            for key in ("a", "b"):
                target, _ = endpoint(row[key])
                require(target in nodes and nodes[target]["kind"] == "part", "unknown mate occurrence")
            if active:
                require(row["id"] not in mates and len(mates) < 4096, "duplicate or excessive mates")
                mates[row["id"]] = dict(row, drivers=refs(raw))

    visit("", "group", request["root"], k.gp_Trsf(), None, [], [])
    require(used == groups.keys(), "unreachable groups")
    require(hide.union(swap) <= nodes.keys(), "unknown suppression or replacement path")
    leaves = [n for n in nodes.values() if n["active"] and n["kind"] == "part"]
    require(1 <= len(leaves) <= 512, "expected 1 to 512 active parts")
    return dict(drivers=drivers, dependencies=deps, nodes=nodes, leaves=leaves, mates=mates,
                replace=swap, suppressed=sorted(p for p, n in nodes.items() if not n["active"]))


def part_model(raw, drivers):
    from ..solid.spec import resolve as features
    part = resolve(raw, drivers)
    require(scalar(part["density_kg_m3"]) > 0, "density must be positive")
    for datum in part.get("datums", {}).values():
        if type(datum) is dict and datum.get("kind") == "plane":
            fields(datum, {"kind", "normal", "point_mm"})
            vector(datum["normal"], True)
            vector(datum["point_mm"])
        else:
            fields(datum, {"kind", "axis", "center_mm", "diameter_mm"})
            require(datum["kind"] in ("shaft", "bore") and scalar(datum["diameter_mm"]) > 0,
                    "invalid cylindrical datum")
            vector(datum["axis"], True)
            vector(datum["center_mm"])
    return dict(material=part["material"], density_kg_m3=part["density_kg_m3"],
                datums=part.get("datums", {}), features=features(part["solid"]), drivers=refs(raw))
