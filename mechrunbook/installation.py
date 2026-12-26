"""Check the full approach for each rigid subassembly in installation order."""
from itertools import combinations, product
from .sweep import fields, require, box, seq, name, vec, sub, add, ZERO, ROUND


def _crossing(a, b, start, finish):
    # Minkowski box of translations that intersect the installed part.
    low, high = 0., 1.
    near_low, near_high = 0., 1.
    for x, v, r in zip(sub(add(a.center, start), b.center), sub(finish, start), add(a.half, b.half)):
        if not v:
            if abs(x) > r + ROUND:
                return None
            if abs(x) >= r - ROUND:
                low = 2.
            continue
        for padding in (-ROUND, ROUND):
            t, u = sorted(((-r-padding-x)/v, (r+padding-x)/v))
            if padding < 0:
                low, high = max(t, low), min(u, high)
            else:
                near_low, near_high = max(t, near_low), min(u, near_high)
    if near_low > near_high:
        return None
    if low < high and a.solid and b.solid:
        return dict(status="FAIL", reason="intersection", overlap_interval=[low, high])
    return dict(status="UNVERIFIED", reason="contact_or_envelope", possible_interval=[near_low, near_high])


def review_installation(d):
    fields(d, "mode parts installed steps")
    parts = [box(x, (), True) for x in seq(d["parts"], 2, 256)]
    by_name = {x.key: x for x in parts}
    require(len(parts) == len(by_name), "duplicate installation id")
    done = [name(k) for k in seq(d["installed"], 1, len(parts)-1)]
    require(len(done) == len(set(done)) and set(done) <= by_name.keys(), "invalid installed list")
    checks, blocked, final = 0, [], []
    for a, b in combinations(parts, 2):
        fault = _crossing(a, b, ZERO, ZERO)
        if fault:
            final.append(dict(pair=[a.key, b.key], **fault))
    for i, step in enumerate(seq(d["steps"], 1, len(parts)-1)):
        fields(step, "group offsets_mm")
        group = [name(k) for k in seq(step["group"], 1, len(parts))]
        require(len(set(group)) == len(group) and set(group) <= by_name.keys()-set(done),
                "unknown or already installed part")
        path = [vec(x) for x in seq(step["offsets_mm"], 2, 512)]
        require(path[0] != ZERO and path[-1] == ZERO, "must show the approach to the seated position")
        for j, (start, end) in enumerate(zip(path, path[1:])):
            for a, b in product(group, done):
                checks += 1
                require(checks <= 500000, "installation check budget exceeded")
                fault = _crossing(by_name[a], by_name[b], start, end)
                if fault:
                    blocked.append(dict(step=i, segment=j, moving=a, obstacle=b, **fault))
        done.extend(group)
    require(set(done) == by_name.keys(), "incomplete installation order")
    def grade(items):
        return "FAIL" if any(x["status"] == "FAIL" for x in items) else "UNVERIFIED" if items else "PASS"
    return dict(status=grade(blocked+final), final_status=grade(final), final_findings=final,
                approach_status=grade(blocked), approach_findings=blocked, pair_segments=checks,
                installed_order=done, internal_preassembly_checked=False, tooling_checked=False)
