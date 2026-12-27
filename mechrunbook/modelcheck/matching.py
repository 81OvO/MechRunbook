"""Bijection of design solids to STEP solids, independent of traversal order."""
from collections import Counter, defaultdict
from itertools import combinations
from math import dist, isclose

from .geometry import Pending, boolean, k, orientation_witness, possible_overlap, surface_data, topology, transform
from .spec import LENGTH, LIMITS, MAX_BODIES, VOLUME, require


def placed(rows, parts):
    faces = sum(m["faces"] for row in rows for _, m in parts[row["part"]])
    if faces > LIMITS["faces"]:
        raise Pending("PLACEMENT_FACE_LIMIT")
    out = []
    for row in rows:
        for shape, _ in parts[row["part"]]:
            require(len(out) < MAX_BODIES, "too many placed solids")
            out.append((row.get("id"), transform(shape, row)))
    return out


def _bijection(graph):
    """Find a perfect matching. A second matching exists iff an alternating cycle exists."""
    owner = {}

    def assign(i, seen):
        for j in graph[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in owner or assign(owner[j], seen):
                owner[j] = i
                return True
        return False
    for i in range(len(graph)):
        if not assign(i, set()):
            return None, False

    seen, stack = set(), set()

    def cycle(i):
        if i in seen:
            return i in stack
        seen.add(i)
        stack.add(i)
        if any(cycle(owner[j]) for j in graph[i] if owner[j] != i):
            return True
        stack.remove(i)
        return False

    ambiguous = any(cycle(i) for i in range(len(graph)))
    return {i: j for j, i in owner.items()}, ambiguous


def coarse_match(a, b):
    return (isclose(a["volume_mm3"], b["volume_mm3"], rel_tol=1e-8, abs_tol=VOLUME) and
            dist(a["centroid_mm"], b["centroid_mm"]) <= LENGTH and
            dist(a["bounds_mm"], b["bounds_mm"]) <= LENGTH)


def match(expected, observed, budget, record):
    record["expected_solids"] = len(expected)
    record["observed_solids"] = len(observed)
    record["candidates"] = []
    if len(expected) != len(observed):
        record["failures"].append("SOLID_COUNT")
        return None
    graph, unassigned = [], []
    for i, (name, body) in enumerate(expected):
        stats = k.metrics(body)
        target = topology(body)
        area = surface_data(body).Mass()
        candidates = []
        for j, (actual, seen) in enumerate(observed):
            if not coarse_match(stats, seen):
                continue
            budget.charge("candidates")
            top = seen["topology"]
            same_invariants = all(target[key] == top[key] for key in ("shells", "euler"))
            same_area = isclose(area, seen["area_mm2"], rel_tol=1e-7, abs_tol=1e-6)
            # A same-volume, same-centroid substitution may pass every scalar
            # test above. Subtract the actual trimmed solids in both directions.
            missing = boolean("cut", body, actual, budget)[1]
            extra = boolean("cut", actual, body, budget)[1]
            accepted = same_invariants and same_area and max(missing, extra) <= VOLUME
            record["candidates"].append(dict(id=name, design_body=i+1, observed_body=j+1,
                                              same_topology=target == top, same_area=same_area,
                                              same_shell_and_euler=same_invariants,
                                              missing_mm3=missing, extra_mm3=extra, accepted=accepted))
            if accepted:
                candidates.append(j)
        if not candidates:
            if not unassigned:
                record["failures"].append("NO_BIJECTION")
                record["unmatched"] = unassigned
            unassigned.append(dict(id=name, design_body=i+1, **stats))
        graph.append(candidates)
    mapping, ambiguous = _bijection(graph)
    if mapping is None:
        if not unassigned:
            record["failures"].append("NO_BIJECTION")
        return None
    if ambiguous:
        record["pending"].append("AMBIGUOUS_ASSIGNMENT")
        return None
    assigned = defaultdict(list)
    for i, (key, _) in enumerate(expected):
        j = mapping[i]
        assigned[key].append((j+1, *observed[j]))
    return dict(assigned)


def interference(observed, budget, record):
    pairs = dict(examined=0, separated_by_bounds=0, overlaps=[])
    record["interference"] = pairs
    for (i, (a, x)), (j, (b, y)) in combinations(enumerate(observed, 1), 2):
        xb, yb = x["bounds_mm"], y["bounds_mm"]
        if not possible_overlap(xb, yb):
            pairs["separated_by_bounds"] += 1
            continue
        overlap = boolean("common", a, b, budget)[1]
        pairs["examined"] += 1
        if overlap > VOLUME:
            if not pairs["overlaps"]:
                record["failures"].append("STATIC_OVERLAP")
            pairs["overlaps"].append(dict(a=i, b=j, volume_mm3=overlap))
    pairs["complete"] = True


def ledger(r, assigned, materials, record):
    quantities = Counter()
    total, moment = 0.0, [0.0]*3
    table = record["instances"] = []
    for p in r["instances"]:
        name = p["id"]
        rows = assigned[name]
        material = p["material"]
        density = materials[material]
        quantities[p["part"], material] += 1
        vol = sum(m["volume_mm3"] for _, _, m in rows)
        cog = [sum(m["volume_mm3"]*m["centroid_mm"][j] for _, _, m in rows)/vol for j in range(3)]
        kg = density*vol*1e-9
        moment = [t+kg*x for t, x in zip(moment, cog)]
        total += kg
        witness = orientation_witness([s for _, s, _ in rows])
        table.append(dict(id=name, part=p["part"], material=material, density_kg_m3=density,
                          body_numbers=[j for j, _, _ in rows], volume_mm3=vol, center_mm=cog, mass_kg=kg,
                          occupancy_status="OK", orientation=witness))
        if p.get("require_unique_pose") and witness["status"] != "OK":
            record["pending"].append("POSE_NOT_UNIQUE:" + name)
    record["orientation_status"] = ("OK" if all(p["orientation"]["status"] == "OK" for p in table)
                                    else "UNVERIFIED")
    record["mass_kg"] = total
    record["center_mm"] = [x/total for x in moment]
    record["bom"] = [dict(part=part, material=mat, quantity=qty) for (part, mat), qty in sorted(quantities.items())]
    if "bom" in r and quantities != {(v["part"], v["material"]): v["quantity"] for v in r["bom"]}:
        record["failures"].append("BOM")
    if "mass_kg" in r and not isclose(r["mass_kg"], total, rel_tol=1e-7, abs_tol=1e-9):
        record["failures"].append("MASS")
    if "center_mm" in r and dist(r["center_mm"], record["center_mm"]) > LENGTH:
        record["failures"].append("CENTER")
