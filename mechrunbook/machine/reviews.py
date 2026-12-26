"""Offline review operations and their links to a specific physical model."""
from math import dist, isclose, prod
import re


GROUPS = ("sweep_review", "structural", "articulation", "reopen")


def _invoke(op, data):
    if op == "sweep_review":
        from ..sweep import review
    elif op == "structural":
        from ..structural import review
    elif op == "articulation":
        from ..articulation import review
    elif op == "reopen":
        from ..reopen import review
    else:
        raise ValueError("unknown review operation")
    try:
        return review(data)
    except AttributeError as exc:
        raise ValueError("invalid nested review record") from exc


OPERATIONS = {op: (lambda args, mode, op=op: _invoke(op, args)) for op in GROUPS}


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _basis(model, instances):
    # Retain the geometry and every upstream placement defining a selected frame.
    # Exclude unrelated branches, reports and kernel-specific rounding noise.
    nodes = {node["id"]: node for node in model["nodes"]}
    picked = {}
    for name in instances.values():
        _require(name in nodes, "unknown model instance")
        while name is not None and name not in picked:
            picked[name] = nodes[name]
            name = nodes[name]["parent"]
    parts = {node["part"]: model["parts"][node["part"]] for node in picked.values()}
    return dict(revision=model["revision"], frame=model["frame"], world_pose=model["world_pose"],
                units=model["units"], nodes=picked, parts=parts, instances=instances)


def changed_branch(rule, current, old):
    from .graph import digest
    try:
        return digest(_basis(current, rule["instances"])) != digest(_basis(old, rule["instances"]))
    except (KeyError, ValueError):
        # A failed or incomplete parent can never certify an unchanged branch.
        return True


def review_binding(op, request, model, instances, context=None):
    """Pin a resolved review to the relevant model branch at evidence capture."""
    from .graph import digest
    _require(op in GROUPS, "unknown review operation")
    _require(type(instances) is dict and instances and len(set(instances.values())) == len(instances),
             "expected one distinct model instance per reviewed entity")
    _require(context is None or type(context) is dict, "expected a context object")
    return digest(dict(schema=1, op=op, request=request, model=_basis(model, instances),
                       context={} if context is None else context))


def rules(spec):
    """Validate the fixed review plan separately from its revisable evidence."""
    from .expressions import PATH, keys
    if "integration" not in spec:
        return {}
    config, nodes = spec["integration"], spec["nodes"]
    _require(type(config) is dict and {"model", "reviews"} <= config.keys() <= {"model", "reviews", "required"},
             "integration expects model, reviews and optional required operations")
    name, rows = config["model"], config["reviews"]
    _require(type(name) is str and name in nodes and nodes[name]["op"] == "model",
             "integration needs a model node")
    _require(type(rows) is dict and rows, "specify one or more review bindings")
    required = config.get("required", [])
    _require(type(required) is list and all(k in GROUPS for k in required)
             and len(required) == len(set(required)), "invalid required review operations")
    for key, rule in rows.items():
        _require(key in nodes and nodes[key]["op"] in GROUPS, "unknown review node "+key)
        allowed = {"instances", "binding", "context", "expect", "require_all"}
        if nodes[key]["op"] == "reopen":
            allowed.add("peers")
        if nodes[key]["op"] == "sweep_review":
            allowed.add("mode")
            _require(type(rule) is dict and rule.get("mode") in ("domain", "path", "install"),
                     "expected sweep_review mode")
            if rule["mode"] != "install":
                allowed.add("scope")
                scope = rule.get("scope")
                _require(type(scope) is list and scope and all(
                    x in ("self", "floor", "station", "payload") for x in scope)
                    and len(set(scope)) == len(scope), "expected sweep_review scope")
        _require(type(rule) is dict and rule.keys() <= allowed, "unknown review rule fields")
        pairs = rule.get("instances")
        _require(type(pairs) is dict and pairs and all(type(v) is str and re.fullmatch(
                    r"[A-Za-z][A-Za-z0-9_]{0,63}", v) for v in pairs.values())
                 and len(set(pairs.values())) == len(pairs), "expected distinct instance mappings")
        _require(type(rule.get("require_all", False)) is bool, "expected boolean require_all")
        if "peers" in rule:
            peers = rule["peers"]
            _require(type(peers) is dict and all(v in pairs.values() for v in peers.values())
                     and len(set(peers.values())) == len(peers), "invalid native peer mapping")
        _require(type(rule.get("context", {})) is dict, "expected context object")
        expect = rule.get("expect", {})
        _require(type(expect) is dict and all(PATH.fullmatch("$request."+k) for k in expect),
                 "expect keys must be paths in the review request")
        if "binding" in rule:
            pin = rule["binding"]
            _require(type(pin) is str and (re.fullmatch("[a-f0-9]{64}", pin)
                     or PATH.fullmatch(pin) and keys(pin)[0] == "inputs"),
                     "binding must be a captured SHA-256 or an input reference")
    return rows


def _sweep_rows(request):
    if request["mode"] == "install":
        return request["parts"]
    return request["bodies"] + request["stations"] + (
        [request["payload"]["held"]] if "payload" in request else [])


def _entities(op, request):
    if op == "structural":
        return set(request["plan"]["geometry"])
    if op == "articulation":
        return set(request["links"])
    if op == "reopen":
        return set(request["bodies"])
    return {row["id"] for row in _sweep_rows(request)}


def _turns(model, name):
    """Moving ancestors in order, axes and pivots expressed in the datum at zero."""
    from ..assembly.motion import _add, _oriented, _tree
    tree, turns = _tree(model["nodes"]), []
    while name is not None:
        node = tree[name]
        if "axis" in node:
            if "pivot" not in node:
                return None
            parent = model["instances"][node["parent"]]
            turns.append(dict(id=name, axis=_oriented(parent["basis"], node["axis"]),
                              pivot=_add(parent["xyz_mm"], _oriented(parent["basis"], node["pivot"])),
                              limits=node.get("limits")))
        name = node["parent"]
    return list(reversed(turns))


def _joint_matches(turn, point, axis, limits):
    # A translated point along the same axis defines an identical hinge line.
    from ..assembly.motion import _add, _cross
    return (turn["limits"] is not None and dist(turn["axis"], axis) <= 1e-8
            and dist(_cross(_add(point, turn["pivot"], -1), axis), (0, 0, 0)) <= 1e-6
            and dist(turn["limits"], limits) <= 1e-8)


def _sweep(request, model, rule, gaps):
    from ..assembly.motion import _add
    if request["mode"] != rule["mode"] or set(request.get("scope", [])) != set(rule.get("scope", [])):
        gaps.append("sweep.scope")
    joints, origins = request.get("joints", []), [[0., 0., 0.]]
    for joint in joints:
        origins.append(_add(origins[-1], joint["offset_mm"]))
    covered = {}
    for row in _sweep_rows(request):
        label, depth = row["id"], row.get("frame", 0)
        name = rule["instances"][label]
        item = model["instances"][name]
        if request["mode"] != "install":
            turns = _turns(model, name)
            if turns is None or len(turns) != depth or any(
                    not _joint_matches(t, origins[i+1], joints[i]["axis"], joints[i]["limits_deg"])
                    for i, t in enumerate(turns)):
                gaps.append("sweep.frame."+label)
            else:
                for i, turn in enumerate(turns):
                    if covered.setdefault(i, turn["id"]) != turn["id"]:
                        gaps.append("sweep.independent_joints."+label)
        center = _add(origins[depth], row["center_mm"])
        size, bound = row["size_mm"], item["bounds_mm"]
        lo, hi = _add(center, size, -.5), _add(center, size, .5)
        if row["kind"] == "box":
            # Matching outer extents alone would allow a hollow or relieved part.
            valid = (dist(lo+hi, bound) <= 1e-6 and
                     isclose(prod(size), item["volume_mm3"], rel_tol=1e-8))
        else:
            valid = all(lo[i] <= bound[i]+1e-7 and hi[i] >= bound[i+3]-1e-7 for i in range(3))
        if not valid:
            gaps.append("sweep.geometry."+label)
    if set(covered) != set(range(len(joints))):
        gaps.append("sweep.uncovered_joint")
    return [covered[i] for i in sorted(covered)]


def _articulation(request, model, pairs, gaps):
    previous = []
    for i, label in enumerate(request["links"]):
        turns = _turns(model, pairs[label])
        if (turns is None or len(turns) != i or (i and turns[:-1] != previous)):
            gaps.append("articulation.chain."+label)
        elif i:
            row = request["joints"][i-1]
            limits = [v-row["home_deg"] for v in row["work_deg"]]
            if not _joint_matches(turns[-1], row["center_mm"], row["axis"], limits):
                gaps.append("articulation.joint."+label)
        previous = turns


def _match(op, request, model, rule, gaps):
    from .expressions import Missing, fetch
    from .graph import digest
    pairs = rule["instances"]
    for path, expected in rule.get("expect", {}).items():
        try:
            actual = fetch("$request."+path, dict(request=request))
            if digest(actual) == digest(expected):
                continue
        except Missing:
            pass
        gaps.append("expected."+path)
    if op == "structural":
        plan = request["plan"]
        if plan["revision"] != model["revision"]:
            gaps.append("structural.revision")
        for key, _, mass in plan["loads"]["items"]:
            row = model["instances"][pairs[key]]
            if plan["geometry"][key] != row["geometry_sha256"]:
                gaps.append("structural.geometry."+key)
            if not isclose(mass, row["mass_kg"], rel_tol=1e-8):
                gaps.append("structural.mass."+key)
    elif op == "reopen":
        if request["revision"] != model["revision"]:
            gaps.append("reopen.revision")
        peers = rule.get("peers", {})
        if peers.keys() != request["poses"].keys():
            gaps.append("reopen.pose_coverage")
        else:
            for file, instance in peers.items():
                item = model["instances"][instance]
                pose = request["poses"][file]
                if (dist(sum(item["basis"], []), pose[:9]) > 1e-7 or
                        dist(item["xyz_mm"], pose[9:]) > 1e-6):
                    gaps.append("reopen.pose."+file)
        for key, expected in request["bodies"].items():
            row = model["instances"][pairs[key]]
            if (dist(row["centroid_mm"], expected["center_mm"]) > 1e-6
                    or not isclose(row["volume_mm3"], expected["volume_mm3"], rel_tol=1e-8)
                    or row["faces"] != expected["faces"]):
                gaps.append("reopen.body."+key)
    elif op == "articulation":
        _articulation(request, model, pairs, gaps)
    else:
        return _sweep(request, model, rule, gaps)


def grade(statuses):
    """Preserve an abnormal host exit, then known failures, then unresolved items."""
    states = set(statuses)
    if "ERROR" in states:
        return "ERROR"
    if "FAIL" in states:
        return "FAIL"
    return "PASS" if states <= {"PASS", "SOLVED"} else "UNVERIFIED"


def audit(op, result, request, model, rule):
    """Keep the standalone verdict intact. Only bound results can feed a graph."""
    from .graph import digest
    fields = ("host_status", "functional_status", "open_status", "package_status", "relocation_status",
              "motion_status", "mode", "scope", "reason", "verified_segments", "basis", "revision")
    gaps = []
    row = dict(op=op, raw_status=result["status"], result_sha256=digest(result), gaps=gaps,
               **{k: result[k] for k in fields if k in result})
    if request is not None:
        row["request_sha256"] = digest(request)
    if request is None:
        gaps.append("missing_request")
    elif not rule or not model or model["status"] != "PASS":
        gaps.append("missing_binding")
    else:
        pairs = rule["instances"]
        uncovered = sorted(model["instances"].keys()-set(pairs.values()))
        row.update(instances=pairs, outside_scope=uncovered, model_sha256=model["model_sha256"])
        if uncovered and rule.get("require_all"):
            gaps.append("uncovered_instances")
        if set(pairs) != _entities(op, request) or not set(pairs.values()) <= model["instances"].keys():
            gaps.append("instance_mismatch")
        else:
            turns = _match(op, request, model, rule, gaps)
            if turns is not None:
                row["joint_order"] = turns
            if op != "sweep_review" or "binding" in rule:
                expected = review_binding(op, request, model, pairs, rule.get("context"))
                pin = rule.get("binding")
                if pin is not None:
                    _require(type(pin) is str and re.fullmatch("[a-f0-9]{64}", pin),
                             "invalid review binding")
                row["binding"] = pin
                if pin != expected:
                    gaps.append("stale_or_missing_evidence")
    row["binding_status"] = "UNVERIFIED" if gaps else "PASS"
    row["status"] = grade([result["status"], row["binding_status"]])
    return row
