"""Pair exposed ports, compare world-frame datums and aggregate simultaneous demand."""
from collections import defaultdict
import math

from ..verification.inputs import rational as q


def _alignment(source, target):
    a, b = (list(map(q, port["axis"])) for port in (source, target))
    dot = sum(x*y for x,y in zip(a,b))
    cross = [a[i]*b[j]-a[j]*b[i] for i,j in ((1,2), (2,0), (0,1))]
    # Compare the provider axis with the negative receiver axis.
    angle = math.degrees(math.atan2(math.hypot(*cross), -dot))
    squared = sum((q(x)-q(y))**2 for x,y in zip(source["xyz_mm"], target["xyz_mm"]))
    return squared, angle


def inspect(spec, modules, fail):
    ports, supplies, loads = {}, {}, defaultdict(list)
    for name, module in modules.items():
        for key, pool in module["pools"].items():
            supplies[name+"."+key] = pool
        for key, port in module["ports"].items():
            path = name+"."+key
            ports[path] = port
            if port["pool"] is not None:
                ref = name+"."+port["pool"]
                if port["role"] != "provide" or ref not in supplies:
                    fail("POOL_BINDING", path)
                elif supplies[ref]["unit"] != port["unit"]:
                    fail("POOL_UNIT", path)

    graph = {name:set() for name in modules}
    use, links = defaultdict(list), {}
    for key, link in spec["links"].items():
        left, right = link["from"], link["to"]
        for path in (left, right):
            use[path].append(key)
        if left not in ports or right not in ports:
            fail("MISSING_ENDPOINT", key)
            links[key] = dict(status="FAIL", missing=[p for p in (left, right) if p not in ports])
            continue
        source, target = ports[left], ports[right]
        p, t = left.split(".")[0], right.split(".")[0]
        graph[p].add(t)
        graph[t].add(p)
        squared, angle = _alignment(source, target)
        bad = []
        if p == t:
            bad.append("SELF_LINK")
        if (source["role"], target["role"]) != ("provide", "require"):
            bad.append("ROLE")
        for field in ("standard", "version", "unit"):
            if source[field] != target[field]:
                bad.append(field.upper())
        if squared > q(link["position_tol_mm"])**2:
            bad.append("POSITION")
        if angle > link["angle_tol_deg"]:
            bad.append("ANGLE")
        compatible = not ({"ROLE", "UNIT"} & set(bad))
        margin = q(source["value"])-q(target["value"]) if compatible else None
        if compatible and margin < 0:
            bad.append("CAPACITY")
        if source["pool"] is not None:
            pool = p+"."+source["pool"]
            if pool in supplies:
                valid = compatible and supplies[pool]["unit"] == source["unit"]
                loads[pool].append((key, q(target["value"]) if valid else None))
        for issue in bad:
            fail(issue, key)
        links[key] = dict(status="FAIL" if bad else "PASS", issues=bad,
                          offset_mm=math.sqrt(squared), angle_deg=angle, unit=source["unit"],
                          supply=source["value"], demand=target["value"],
                          margin=float(margin) if margin is not None else None)

    for path in ports:
        if len(use[path]) != 1:
            fail("UNLINKED_PORT" if not use[path] else "MULTIPLE_LINKS", path, links=use[path])
    reached, stack = set(), [next(iter(modules))]
    while stack:
        here = stack.pop()
        if here not in reached:
            reached.add(here)
            stack.extend(graph[here]-reached)
    if len(reached) != len(modules):
        fail("DISCONNECTED", "modules", unreachable=sorted(modules.keys()-reached))

    pools = {}
    for key, pool in supplies.items():
        demands = loads[key]
        valid = demands and all(v is not None for _,v in demands)
        total = sum(v for _,v in demands) if valid else None
        margin = q(pool["capacity"])-total if valid else None
        if not demands:
            fail("UNUSED_POOL", key)
        elif not valid:
            fail("UNRESOLVED_POOL", key)
        elif margin < 0:
            fail("POOL_OVERLOAD", key)
        pools[key] = dict(status="PASS" if valid and margin >= 0 else "FAIL",
                          links=[k for k,_ in demands], capacity=pool["capacity"], unit=pool["unit"],
                          total=float(total) if valid else None, margin=float(margin) if valid else None)
    return dict(links=links, pools=pools)
