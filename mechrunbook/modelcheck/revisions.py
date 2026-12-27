"""Audit an exact edit list against the measured solids of adjacent revisions."""
from itertools import combinations
from math import dist, fsum

from .geometry import Pending, boolean, group, k, possible_overlap, transform
from .matching import _bijection, coarse_match
from .spec import IDENTITY, LENGTH, VOLUME, ZERO, unique


def _local(rows, pose):
    return group([transform(body, pose, inverse=True) for _, body, _ in rows])


def _outside(shapes, boxes, budget):
    """Subtract the union of local edit boxes, retaining every fragment."""
    remaining = shapes
    for box in boxes:
        if not remaining:
            return 0.0
        block = k.BRepPrimAPI_MakeBox(k.gp_Pnt(*box[:3]), k.gp_Pnt(*box[3:])).Shape()
        fragments = []
        for part in remaining:
            if possible_overlap(k.bounds(part), box):
                fragments.extend(boolean("cut", part, block, budget)[0])
            else:
                fragments.append(part)
        remaining = fragments
    return fsum(k.metrics(s)["volume_mm3"] for s in remaining)


def _partition(rows):
    return sorted((m["topology"]["shells"], m["topology"]["euler"]) for _, _, m in rows)


def _members(shape, budget):
    parts = [(s, k.bounds(s)) for s in k.subshapes(shape, k.TopAbs_SOLID)]
    # Intersections across revisions can only be added for members with
    # disjoint interiors. Touching faces, edges or vertices are admissible.
    for (a, x), (b, y) in combinations(parts, 2):
        if possible_overlap(x, y) and boolean("common", a, b, budget)[1] > VOLUME:
            raise Pending("PARTITION_OVERLAP")
    return parts


def _transfer_bound(rows, cols):
    # A one-to-one relabelling can retain at most one intersection per row
    # and per column. All smaller intersections must change ownership. Take
    # the stronger of the two bounds without counting a transfer twice.
    def bound(groups):
        return fsum(v for group in groups for v in sorted(group.values())[:-1])
    return max(bound(rows), bound(cols))


def _retained(left, right, edges, boxes, budget):
    """Check coverage of each original member outside the allowed region.

    After clipping, several disconnected fragments may still belong to a
    single old solid. Keep that membership throughout the matching.
    """
    a = [_outside([s], boxes, budget) for s, _ in left]
    b = [_outside([s], boxes, budget) for s, _ in right]
    source = [i for i, v in enumerate(a) if v > VOLUME]
    target = [j for j, v in enumerate(b) if v > VOLUME]
    if len(source) != len(target):
        return False
    graph = []
    for i in source:
        graph.append([q for q, j in enumerate(target)
                      if j in edges[i] and abs(a[i]-edges[i][j]) <= VOLUME
                      and abs(b[j]-edges[i][j]) <= VOLUME])
    matched, ambiguous = _bijection(graph)
    return matched is not None and not ambiguous


def _memberships(a, b, boxes, need_preservation, budget):
    """Measure changes of owner on common stock, separately from stock edits."""
    left, right = _members(a, budget), _members(b, budget)
    full = ([{} for _ in left], [{} for _ in right])
    kept = ([{} for _ in left], [{} for _ in right])
    for i, (x, xb) in enumerate(left):
        for j, (y, yb) in enumerate(right):
            if not possible_overlap(xb, yb):
                continue
            budget.charge("candidates")
            pieces, common = boolean("common", x, y, budget)
            if not common:
                continue
            full[0][i][j] = full[1][j][i] = common
            outside = _outside(pieces, boxes, budget) if boxes else common
            if outside:
                kept[0][i][j] = kept[1][j][i] = outside
    total, residual = _transfer_bound(*full), _transfer_bound(*kept)
    # A zero lower bound alone does not prove agreement. Require a unique
    # bijection covering both sets of retained members whenever preservation
    # is claimed. A failed numerical proof leaves that claim unresolved.
    if need_preservation and residual <= VOLUME and not _retained(left, right, kept[0], boxes, budget):
        raise Pending("PARTITION_UNRESOLVED")
    return total, residual


def _occupied_before(name, now, previous, budget):
    """Could another previously observed occurrence explain the new occupancy?"""
    shape = group([s for _, s, _ in now])
    measure = k.metrics(shape)
    for identity, (prior, stats) in previous.items():
        if identity == name:
            continue
        if coarse_match(measure, stats):
            budget.charge("candidates")
            if (boolean("cut", shape, prior, budget)[1] <= VOLUME and
                    boolean("cut", prior, shape, budget)[1] <= VOLUME):
                return identity
    return None


def compare(before, after, old, new, budget, record):
    wanted = unique(after.get("changes", []))
    prior, current = unique(before["instances"]), unique(after["instances"])
    occupied = {key: group([s for _, s, _ in rows]) for key, rows in old.items()}
    previous = {key: (shape, k.metrics(shape)) for key, shape in occupied.items()}
    evidence = record["changes"] = []
    witnesses = {p["id"]: p["orientation"]["status"] for p in record["instances"]}
    for name in sorted(prior.keys() | current.keys()):
        change = wanted.get(name, {})
        expected = sorted(change.get("kinds", []))
        actual = []
        item = dict(id=name, expected=expected, observed=actual)
        evidence.append(item)
        if name not in current:
            actual.append("removed")
        elif name not in prior:
            actual.append("added")
        else:
            a, b = prior[name], current[name]
            local_a, local_b = _local(old[name], a), _local(new[name], b)
            removed, neg = boolean("cut", local_a, local_b, budget)
            added, pos = boolean("cut", local_b, local_a, budget)
            regions = change.get("regions_mm", [])
            partition = _partition(old[name]) != _partition(new[name])
            multi = len(old[name]) > 1 or len(new[name]) > 1
            item.update(added_mm3=pos, removed_mm3=neg, partition_changed=None if multi else partition)
            stock = max(neg, pos)
            if regions:
                stock = _outside(removed, regions, budget) + _outside(added, regions, budget)
                item.update(outside_stock_mm3=stock, outside_mm3=stock, regions_mm=regions)
                if stock > VOLUME:
                    record["failures"].append("OUTSIDE_CHANGE_REGION:" + name)
            moved = 0.0
            if multi:
                moved, remaining = _memberships(local_a, local_b, regions, stock <= VOLUME, budget)
                partition |= moved > VOLUME
                item.update(partition_changed=partition, transfer_lower_bound_mm3=moved)
                if regions:
                    item.update(outside_transfer_lower_bound_mm3=remaining, outside_mm3=stock+remaining)
                    if stock <= VOLUME < stock+remaining:
                        record["failures"].append("OUTSIDE_CHANGE_REGION:" + name)
            if max(neg, pos) > VOLUME or partition:
                actual.append("geometry")
            if regions and partition and max(neg, pos, moved) <= VOLUME:
                record["pending"].append("PARTITION_ONLY_CHANGE:" + name)
            if a["material"] != b["material"]:
                actual.append("material")
            rotated = any(dist(x, y) > 1e-9 for x, y in zip(a.get("rotation", IDENTITY),
                                                            b.get("rotation", IDENTITY)))
            shifted = dist(a.get("xyz_mm", ZERO), b.get("xyz_mm", ZERO)) > LENGTH
            if rotated or shifted:
                actual.append("pose")
                if rotated and witnesses[name] != "OK":
                    record["pending"].append("ROTATION_UNRESOLVED:" + name)
                alternative = _occupied_before(name, new[name], previous, budget)
                if alternative is not None:
                    item["previous_occupant"] = alternative
                    record["pending"].append("IDENTITY_UNRESOLVED:" + name)
        if actual != expected:
            record["failures"].append("CHANGE_SET:" + name)
