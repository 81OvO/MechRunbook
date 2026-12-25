"""Fixed-start schedule and throughput under precedence and exclusive resource constraints."""
from itertools import combinations

from ..verification.inputs import rational as q


def order(deps):
    done = []
    while len(done) < len(deps):
        ready = [key for key in deps if key not in done and set(deps[key]) <= set(done)]
        if not ready:
            break
        done.extend(sorted(ready))
    return done


def inspect(spec, modules, fail):
    tasks, goals = spec["tasks"], spec["performance"]
    starts, finishes, duration, predecessors = {}, {}, {}, {}
    for name, task in tasks.items():
        starts[name] = q(task["start_s"])
        duration[name] = q(task["duration_s"])*q(modules[task["module"]]["time_factor"])
        finishes[name] = starts[name]+duration[name]
        predecessors[name] = task["after"]
    sequence = order(predecessors)
    blocked = sorted(tasks.keys()-set(sequence))
    if blocked:
        fail("TASK_CYCLE", "tasks", blocked=blocked)
    earliest_end, chain = {}, {}
    for name in sequence:
        parent = max(predecessors[name], key=earliest_end.get, default=None)
        earliest_end[name] = earliest_end.get(parent, 0)+duration[name]
        chain[name] = chain.get(parent, [])+[name]

    overlap, missed, events = [], [], {}
    for name in tasks:
        margins = {p:starts[name]-finishes[p] for p in predecessors[name]}
        for p, margin in margins.items():
            if margin < 0:
                fail("PRECEDENCE", name, predecessor=p, margin_s=float(margin))
                missed.append(name)
        events[name] = dict(start_s=float(starts[name]), duration_s=float(duration[name]),
                            finish_s=float(finishes[name]), predecessor_margin_s={p:float(m) for p,m in margins.items()})
    for a,b in combinations(tasks, 2):
        common = sorted(set(tasks[a]["resources"]) & set(tasks[b]["resources"]))
        delta = min(finishes[a], finishes[b])-max(starts[a], starts[b])
        if common and delta > 0:
            evidence = dict(other=b, resources=common, overlap_s=float(delta))
            fail("RESOURCE_CONFLICT", a, **evidence)
            overlap.append(dict(task=a, **evidence))

    cycle = max(finishes.values())
    rate = 3600*goals["units_per_cycle"]*q(goals["availability"])/cycle
    cycle_margin = q(goals["max_cycle_s"])-cycle
    rate_margin = rate-q(goals["min_units_h"])
    if cycle_margin < 0:
        fail("CYCLE", "performance")
    if rate_margin < 0:
        fail("THROUGHPUT", "performance")
    critical = max(earliest_end, key=earliest_end.get) if not blocked else None
    good = not (overlap or missed or blocked)
    performance = dict(status="PASS" if good and min(cycle_margin,rate_margin) >= 0 else "FAIL",
                       cycle_s=float(cycle), cycle_margin_s=float(cycle_margin), units_h=float(rate),
                       rate_margin_h=float(rate_margin), schedule_feasible=good,
                       critical_path=chain.get(critical), precedence_bound_s=(
                           float(earliest_end[critical]) if critical else None))
    return dict(tasks=events, resource_conflicts=overlap, performance=performance)
