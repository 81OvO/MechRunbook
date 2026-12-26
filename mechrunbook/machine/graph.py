"""Evaluate an acyclic graph and quantify signed hard-check margins."""
from hashlib import sha256
import json
import operator
import re

from .. import __version__
from .expressions import Missing, fetch, keys, number, paths, resolve
from .operations import OPERATIONS
from . import reviews as review_tools


CMP = {"<=": operator.le, ">=": operator.ge, "<": operator.lt, ">": operator.gt, "==": operator.eq}
OK = ("PASS", "SOLVED")
ID = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
SOURCES = {"inputs", "requirements"}


def encode(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))+"\n").encode("ascii")


def digest(value):
    return sha256(encode(value)).hexdigest()


def _named(obj, label, lo, hi):
    if (type(obj) is not dict or not lo <= len(obj) <= hi or any(not ID.fullmatch(k) for k in obj)
            or len({k.casefold() for k in obj}) != len(obj)):
        raise ValueError(f"expected {lo}..{hi} unique ASCII identifiers in {label}")


def _dependencies(value, spec):
    refs = sorted(set(paths(value)))
    heads = {keys(p)[0] for p in refs}
    unknown = heads - SOURCES - spec["nodes"].keys()
    if unknown:
        raise ValueError("unknown node: "+", ".join(sorted(unknown)))
    return refs, sorted(heads - SOURCES)


def plan(spec):
    fields = {"schema", "mode", "requirements", "inputs", "nodes", "checks"}
    if (type(spec) is not dict or not fields <= spec.keys() <= fields | {"assumptions", "integration"}
            or type(spec["schema"]) is not int or spec["schema"] != 1 or spec["mode"] not in ("engineering", "course")):
        raise ValueError("expected schema 1, mode, requirements, inputs, nodes, checks and optional assumptions")
    assumptions = spec.get("assumptions", [])
    if type(assumptions) is not list or any(type(s) is not str or not s.strip() for s in assumptions):
        raise ValueError("assumptions must be a list of nonempty strings")
    _named(spec["inputs"], "inputs", 0, 1024)
    _named(spec["requirements"], "requirements", 0, 1024)
    _named(spec["nodes"], "nodes", 1, 256)
    _named(spec["checks"], "checks", 1, 1024)
    deps, refs = {}, {}
    for name, node in spec["nodes"].items():
        if (name.lower() in SOURCES or type(node) is not dict or node.keys() != {"op", "args"}
                or type(node["op"]) is not str or node["op"] not in OPERATIONS):
            raise ValueError(f"{name}: invalid node, expected op and args")
        refs[name], deps[name] = _dependencies(node["args"], spec)
    for name, rule in review_tools.rules(spec).items():
        refs[name], deps[name] = _dependencies([spec["nodes"][name]["args"], rule], spec)
        deps[name] = sorted(set(deps[name]) | {spec["integration"]["model"]})
    if sum(node["op"] == "scene" for node in spec["nodes"].values()) > 1:
        raise ValueError("use one assembly scene per graph")
    for name, check in spec["checks"].items():
        if (type(check) is not dict or check.keys() != {"actual", "cmp", "limit", "unit"}
                or type(check["cmp"]) is not str or check["cmp"] not in CMP
                or type(check["unit"]) is not str or not check["unit"].strip()):
            raise ValueError(f"{name}: expected actual, cmp, limit and unit")
        if any(keys(p)[0] != "requirements" for p in paths(check["limit"])):
            raise ValueError(f"{name}: hard limit must be constant or depend only on requirements")
        _dependencies(check, spec)
    order = []
    while len(order) < len(deps):
        ready = sorted(k for k, parents in deps.items() if k not in order and set(parents) <= set(order))
        if not ready:
            raise ValueError("dependency cycle in "+", ".join(sorted(deps.keys()-set(order))))
        order.extend(ready)
    return order, refs, deps


def _measure(spec, env):
    actual, limit = (number(resolve(spec[k], env)) for k in ("actual", "limit"))
    op = spec["cmp"]
    diff = number(actual-limit)
    margin = -abs(diff) if op == "==" else (-diff if op.startswith("<") else diff)
    return dict(actual=actual, cmp=op, limit=limit, unit=spec["unit"], margin=margin,
                status="PASS" if CMP[op](actual, limit) else "FAIL")


def _changed(ref, env, old):
    try:
        return digest(fetch(ref, env)) != digest(fetch(ref, old))
    except Missing:
        # A formerly absent value may have been supplied in this revision.
        return True


def _request(args, env):
    # Reject excessive fan-out before passing referenced objects into solvers.
    sizes = {}
    total = 0
    for ref in paths(args):
        if ref not in sizes:
            found = fetch(ref, env)
            sizes[ref] = len(encode(found)) if type(found) in (dict, list, tuple, str) else 16
        total += sizes[ref]
        if total > 32*1024*1024:
            raise ValueError("expanded data references exceed 32 MiB")
    return resolve(args, env)


def _execute(name, parents, env, action):
    blocked = [p for p in parents if env[p]["status"] not in OK]
    if blocked:
        return dict(status="BLOCKED", blocked_by=blocked)
    try:
        return action()
    except Missing as exc:
        return dict(status="MISSING", reference=str(exc))
    except (ArithmeticError, LookupError, TypeError, ValueError) as exc:
        raise ValueError(f"{name}: {exc}") from exc


def _review(name, node, result, env, integration):
    request, rule, model = None, None, None
    if result["status"] not in ("MISSING", "BLOCKED"):
        request = _request(node["args"], env)
        if name in integration.get("reviews", {}):
            model = env[integration["model"]]
            try:
                template = integration["reviews"][name]
                parents = {keys(ref)[0] for ref in paths(template)} - SOURCES
                if all(env[p]["status"] in OK for p in parents):
                    rule = _request(template, env)
            except Missing:
                # The standalone verdict survives even when an external pin is absent.
                pass
    return review_tools.audit(node["op"], result, request, model, rule)


def _summary(result, reviews, integration):
    for name, row in reviews.items():
        if row["gaps"]:
            result["issues"].append(dict(kind="binding", id=name, status="UNVERIFIED", gaps=row["gaps"]))
    missing = sorted(set(integration.get("required", [])) - {r["op"] for r in reviews.values()})
    for op in missing:
        result["issues"].append(dict(kind="required_review", id=op, status="UNVERIFIED"))
    hosts = [r["host_status"] for r in reviews.values() if r.get("host_status", "NOT_RUN") != "NOT_RUN"]
    result.update(reviews=reviews, host_status=review_tools.grade(hosts) if hosts else "NOT_RUN",
                  status=review_tools.grade(i["status"] for i in result["issues"]),
                  continuous_reviews={k: v for k, v in reviews.items() if v["op"] == "sweep_review"},
                  safety_release=False)
    if integration:
        model = result["nodes"][integration["model"]]
        result["integration"] = dict(model=integration["model"], model_sha256=model.get("model_sha256"),
                                     frame=model.get("frame"), revision=model.get("revision"),
                                     missing_operations=missing)


def _invalidated(name, refs, parents, env, old, integration):
    """Compare the values consumed, including implicit model scopes and verdicts."""
    affected = {p for p in parents if env[p]["status"] != old[p]["status"]}
    for ref in refs:
        root = keys(ref)[0]
        if root in parents and _changed(ref, env, old):
            affected.add(root)
    rule, model = integration["reviews"].get(name), integration["model"]
    if rule and model in parents and review_tools.changed_branch(rule, env[model], old[model]):
        affected.add(model)
    return affected


def evaluate(spec, prior=None):
    order, refs, deps = plan(spec)
    env = {name: spec[name] for name in SOURCES}
    nodes, checks, trace, dirty = {}, {}, [], set()
    integration, reviews = spec.get("integration", {}), {}
    if prior and integration:
        old_env = dict(prior[1]["nodes"])
        for name, row in prior[1]["reviews"].items():
            old_env[name] = dict(old_env[name], status=row["status"])
    byte_count = 0
    for name in order:
        node = spec["nodes"][name]
        op, args = node["op"], node["args"]
        changed = [p for p in refs[name] if prior and keys(p)[0] == "inputs" and _changed(p, env, prior[0])]
        invalidated = dirty.intersection(deps[name])
        if prior and integration and invalidated:
            invalidated = _invalidated(name, refs[name], invalidated, env, old_env, integration)
        reused = prior is not None and not changed and not invalidated
        if reused:
            result = prior[1]["nodes"][name]
        else:
            dirty.add(name)

            def compute():
                request = _request(args, env)
                return OPERATIONS[op](request, spec["mode"])

            # A missing model or pin blocks acceptance, but must never hide
            # a complete standalone record of an incident or collision.
            parents = _dependencies(args, spec)[1] if op in review_tools.GROUPS else deps[name]
            result = _execute(name, parents, env, compute)
        size = len(encode(result))
        byte_count += size
        if byte_count > 67108864:
            raise ValueError("combined node output exceeds 64 MiB")
        env[name] = nodes[name] = result
        if op in review_tools.GROUPS:
            reviews[name] = _review(name, node, result, env, integration)
            env[name] = dict(result, status=reviews[name]["status"])
        step = dict(id=name, op=op, depends_on=deps[name], references=refs[name],
                    changed_inputs=changed, reused=reused, status=env[name]["status"], result_sha256=digest(result))
        if integration or op in review_tools.GROUPS:
            step["invalidated_by"] = sorted(invalidated)
        trace.append(step)
    for name, check in spec["checks"].items():
        fields, parents = _dependencies(check, spec)
        row = _execute(name, parents, env, lambda: _measure(check, env))
        checks[name] = dict(row, references=fields)
    issues = [dict(kind=key, id=name, status=row["status"]) for key, group in (("node", nodes), ("check", checks))
              for name, row in group.items() if row["status"] not in OK]
    result = dict(schema=1, version=__version__, mode=spec["mode"], native_status="NOT_RUN",
                  engineering_release=False, status="FAIL" if issues else "PASS", issues=issues,
                  input_sha256=digest(spec), trace=trace, nodes=nodes, checks=checks,
                  recomputed=[n for n in order if n in dirty], reused=[n for n in order if n not in dirty])
    if reviews:
        _summary(result, reviews, integration)
    elif any(row["status"] in ("UNVERIFIED", "ERROR") and spec["nodes"][key]["op"] in ("spatial", "multibody", "fem3d", "contact")
             for key, row in nodes.items()):
        result["status"] = review_tools.grade(i["status"] for i in issues)
    if prior:
        old, previous = prior
        before, after = old["inputs"], spec["inputs"]
        result["revision"] = dict(previous_input_sha256=digest(old), previous_status=previous["status"],
                                  changed_inputs=sorted(k for k in before.keys() | after.keys()
                                                        if k not in before or k not in after or digest(before[k]) != digest(after[k])),
                                  previous_checks=previous["checks"], previous_issues=previous["issues"])
        if reviews:
            result["revision"]["previous_reviews"] = previous["reviews"]
    return result
