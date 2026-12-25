"""Explain a failed result with dependency paths and one-variable counterfactuals."""
from ..machine.expressions import keys, paths


def label(issue):
    return issue["kind"] + ":" + issue["id"]


def _upstream(graph, issue):
    group = issue["kind"] + "s"
    target = graph[group][issue["id"]]
    pending = list(paths(target))
    seen, inputs = set(), set()
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        root, *tail = keys(path)
        if root == "inputs":
            inputs.update(tail[:1] or graph["inputs"].keys())
        elif root != "requirements":
            node = graph["nodes"][root]
            args = node["args"]
            # A calc node can contain independent named results.
            if (node["op"] == "calc" and issue["status"] != "BLOCKED"
                    and tail and type(args) is dict and tail[0] in args):
                args = args[tail[0]]
            pending.extend(paths(args))
    return sorted(seen), inputs


def _observation(row, issue):
    if issue["kind"] == "node":
        return row["node_status"][issue["id"]], None
    check = row["checks"][issue["id"]]
    return check["status"], check.get("margin")


def _test(axis, issue, rows, index):
    """Compare each intervention with the same context and this axis restored."""
    resolved, effect, paired = [], None, None
    key = label(issue)
    incomplete = False
    for row in rows:
        if axis not in row["changes"]:
            continue
        back = tuple((k, v) for k,v in row["changes"].items() if k != axis)
        other = index[back]
        if "ERROR" in (row["status"], other["status"]):
            incomplete = True
            continue
        transition = [other["id"], row["id"]]
        if effect is None and _observation(row, issue) != _observation(other, issue):
            effect = transition
        if key in row["resolved"] and key not in other["resolved"]:
            if not back:
                resolved.append(row["id"])
            elif paired is None:
                paired = transition
    if resolved:
        outcome = "SINGLE_RESOLUTION"
    elif paired:
        outcome = "CONTEXTUAL_RESOLUTION"
    elif effect:
        outcome = "CHANGES_RESPONSE"
    else:
        outcome = "INCOMPLETE" if incomplete else "NO_OBSERVED_EFFECT"
    return dict(input=axis, outcome=outcome, single_resolutions=resolved, contextual_pair=paired,
                changed_pair=effect, incomplete=incomplete)


def explain(spec, baseline, trials):
    graph, axes = spec["calculation"], spec["domains"]
    root = dict(id="baseline", changes={}, status=baseline["status"], checks=baseline["checks"],
                node_status={k: v["status"] for k,v in baseline["nodes"].items()}, resolved=[])
    rows = [root, *trials]
    index = {tuple(r["changes"].items()): r for r in rows}
    items = []
    for issue in baseline["issues"]:
        refs, inputs = _upstream(graph, issue)
        candidates = sorted(inputs & axes.keys())
        hypotheses = [_test(name, issue, rows, index) for name in candidates]
        items.append(dict(issue=label(issue), status=issue["status"], references=refs,
                          upstream_inputs=sorted(inputs), outside_dependency=sorted(axes.keys()-inputs),
                          hypotheses=hypotheses))
    return items


def secondary(graph, trials, ranked):
    """Retain the first witness of each new issue while fixing baseline issues."""
    witnesses = {}
    for row in trials:
        if not row["resolved"]:
            continue
        for issue in row["issues"]:
            key = label(issue)
            if key not in row["regressions"] or key in witnesses:
                continue
            refs, inputs = _upstream(graph, issue)
            evidence = dict(issue=key, trial=row["id"], references=refs,
                            upstream_inputs=sorted(inputs), resolved=row["resolved"])
            if ranked:
                old, new = row["changes"], ranked[0]["changes"]
                evidence["compared_to"] = ranked[0]["id"]
                evidence["differences"] = sorted(k for k in old.keys() | new.keys()
                                                 if old.get(k) != new.get(k))
            witnesses[key] = evidence
    return list(witnesses.values())


def recheck(before, after, changes):
    """Classify by dependency, then compare actual outputs after a complete reevaluation."""
    dirty, clean = [], []
    for row in after["trace"]:
        direct = False
        for ref in row["references"]:
            root, *tail = keys(ref)
            if root == "inputs" and (not tail or tail[0] in changes):
                direct = True
        linked = direct or any(k in dirty for k in row["depends_on"])
        (dirty if linked else clean).append(row["id"])
    old = {row["id"]: row["result_sha256"] for row in before["trace"]}
    modified = [r["id"] for r in after["trace"] if old[r["id"]] != r["result_sha256"]]
    if (set(modified) & set(clean) or after["reused"]
            or set(after["recomputed"]) != before["nodes"].keys()
            or before["checks"].keys() != after["checks"].keys()):
        raise ValueError("inconsistent dependency or incomplete revalidation")
    transitions = {}
    for name, check in after["checks"].items():
        old_check = before["checks"][name]
        if any(old_check.get(k) != check.get(k) for k in ("unit", "cmp", "limit")) and (
                "limit" in old_check and "limit" in check):
            raise ValueError("hard criterion changed")
        transitions[name] = dict(before=old_check, after=check)
    return dict(affected_nodes=dirty, independent_nodes=clean, changed_nodes=modified,
                rechecked=after["recomputed"], checks=transitions)
