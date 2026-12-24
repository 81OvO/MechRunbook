"""B-rep collision samples and installation order for independent straight approaches."""
from fractions import Fraction
from itertools import combinations
import math

from ..solid.spec import fields, identifier, require, scalar

CONTACT_MM = 1e-7


def validate(ids, sequence, contacts, clearance_mm):
    """Validate references even for an assembly that has no solvable frame."""
    names = {identifier(k) for k in ids}
    require(1 <= len(names) == len(ids) <= 64, "expected 1 to 64 unique body IDs")
    require(scalar(clearance_mm) >= 0, "expected nonnegative clearance_mm")
    require(type(contacts) is list, "expected contacts list")
    seen = set()
    for pair in contacts:
        require(type(pair) is list and len(pair) == 2, "expected two IDs in each contact")
        key = frozenset(identifier(k) for k in pair)
        require(len(key) == 2 and key <= names and key not in seen, "invalid or duplicate contact pair")
        seen.add(key)
    fields(sequence, set(), {"after", "approach", "steps", "order"})
    steps = sequence.get("steps", 8)
    require(type(steps) is int and 1 <= steps <= 128, "sequence.steps must be 1 to 128")
    after, approaches = sequence.get("after", {}), sequence.get("approach", {})
    for mapping in (after, approaches):
        require(type(mapping) is dict and mapping.keys() <= names, "expected sequence map keyed by body ID")
    for name, reqs in after.items():
        require(type(reqs) is list and all(identifier(k) in names for k in reqs)
                and len(set(reqs)) == len(reqs) and name not in reqs, "invalid prerequisites for "+name)
    for name, vector in approaches.items():
        require(type(vector) is list and len(vector) == 3
                and math.hypot(*(scalar(x) for x in vector)) > 0, "invalid approach for "+name)
    if "order" in sequence:
        order = sequence["order"]
        require(type(order) is list and len(order) == len(names)
                and {identifier(k) for k in order} == names, "sequence.order must list each instance once")


def place(shape, pose):
    """Map local coordinates to world, taking the three basis vectors as columns."""
    from OCP.gp import gp_Trsf
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    xyz, (x, y, z) = pose
    transform = gp_Trsf()
    transform.SetValues(*(v for row in zip(x, y, z, xyz, strict=True) for v in row))
    return BRepBuilderAPI_Transform(shape, transform, False).Shape()


def _located(body, pose):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    obj = place(body, pose)
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(obj, box, False, True)
    low, high = box.CornerMin().Coord(), box.CornerMax().Coord()
    require(all(math.isfinite(v) for v in (*low, *high)), "invalid solid bounds")
    return obj, low, high


def _overlap(a, b):
    """Non-destructive boolean, summing all disconnected portions of the common solid."""
    from OCP.collections import List_TopoDS_Shape
    from ..solid import kernel as k
    op = k.BRepAlgoAPI_Common()
    left, right = List_TopoDS_Shape(), List_TopoDS_Shape()
    left.Append(a)
    right.Append(b)
    op.SetArguments(left)
    op.SetTools(right)
    op.SetNonDestructive(True)
    op.Build()
    require(op.IsDone() and not op.Shape().IsNull(), "cannot compute common solid")
    volumes = []
    for region in k.subshapes(op.Shape(), k.TopAbs_SOLID):
        require(k.BRepCheck_Analyzer(region).IsValid(), "invalid common solid")
        props = k.GProp_GProps()
        k.BRepGProp.VolumeProperties_s(region, props, 1e-10, True)
        require(math.isfinite(props.Mass()) and props.Mass() > 0, "indeterminate overlap volume")
        volumes.append(props.Mass())
    return math.fsum(volumes)


def _measure(first, second, allowed, clearance):
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    a, lo, hi = first
    b, low, high = second
    lower = math.hypot(*(max(u-y, x-v, 0) for x, y, u, v in zip(lo, hi, low, high)))
    # Padded world bounds are conservative. Retain exact distances near the threshold.
    bound_only = lower > clearance + 1.0
    gap, volume = None, 0.0
    if not bound_only:
        if lower <= CONTACT_MM:
            volume = _overlap(a, b)
        if volume:
            gap = 0.0
        else:
            query = BRepExtrema_DistShapeShape(a, b)
            require(query.IsDone() and query.NbSolution() > 0, "distance query failed")
            gap = query.Value()
            require(math.isfinite(gap) and gap >= 0, "invalid shape distance")
    if volume:
        kind = "INTERFERENCE"
    elif gap is not None and gap <= CONTACT_MM:
        kind = "CONTACT"
    elif gap is not None and gap < clearance:
        kind = "CLEARANCE"
    else:
        kind = "GAP"
    return dict(classification=kind, distance_mm=gap, lower_bound_mm=lower, overlap_mm3=volume,
                allowed_contact=allowed, ok=kind == "GAP" or (allowed and not volume))


def _sample(first, second, key, allowed, clearance):
    try:
        return _measure(first, second, key in allowed, clearance)
    except Exception as exc:
        raise ValueError(f"collision pair {key}: {exc}") from exc


def _sequence(ids, bodies, poses, seated, sequence, allowed, clearance):
    # If A would strike B during insertion, B must be installed AFTER A.
    needs = {k: set(sequence.get("after", {}).get(k, [])) for k in ids}
    directions = sequence.get("approach", {})
    steps = sequence.get("steps", 8)
    blockers = []
    issues = []
    for moving in sorted(directions):
        xyz, basis = poses[moving]
        found = {}
        for i in range(steps):
            delta = [d * (steps-i)/steps for d in directions[moving]]
            shift = [x+d for x, d in zip(xyz, delta)]
            part = _located(bodies[moving], [shift, basis])
            for other in ids:
                if moving == other:
                    continue
                key = tuple(sorted([moving, other]))
                probe = _sample(part, seated[other], key, allowed, clearance)
                if not probe["ok"]:
                    needs[other].add(moving)
                    if other not in found:
                        found[other] = dict(moving=moving, obstacle=other, first_step=i,
                                            offset_mm=delta, failures=0, **probe)
                    found[other]["failures"] += 1
        blockers.extend(found.values())

    done = []
    while len(done) < len(ids):
        ready = [k for k in ids if k not in done and needs[k].issubset(done)]
        if not ready:
            issues.append(dict(phase="sequence", code="ORDER_CYCLE",
                               blocked={k: sorted(needs[k].difference(done)) for k in ids if k not in done}))
            done = []
            break
        done.append(ready[0])
    if "order" in sequence:
        order = sequence["order"]
        for i, name in enumerate(order):
            missing = sorted(needs[name].difference(order[:i]))
            if missing:
                issues.append(dict(phase="sequence", code="ORDER_VIOLATION", node=name, missing=missing))
    else:
        order = done
    report = dict(steps=steps, blockers=blockers, unchecked=sorted(set(ids)-directions.keys()),
                  sampled=sorted(directions), explicit="order" in sequence, feasible_order=done,
                  prerequisites={k: sorted(v) for k, v in needs.items()},
                  insertion_samples=len(directions)*steps, pair_checks=len(directions)*steps*(len(ids)-1),
                  continuous=False)
    return order, report, issues


def check(bodies, frames, sequence, contacts, clearance_mm):
    """Check every unordered pair at solved positions and plan independent insertions."""
    validate(list(bodies), sequence, contacts, clearance_mm)
    ids = sorted(bodies)
    require(type(frames) is list and 1 <= len(frames) <= 128, "expected 1 to 128 solved frames")
    allowed = {tuple(sorted(pair)) for pair in contacts}
    pairs, issues, cache = [], [], {}
    reused = 0
    for i, frame in enumerate(frames):
        poses = frame["poses"]
        require(poses.keys() == bodies.keys(), "incomplete poses in frame "+str(i))
        try:
            located = {k: _located(bodies[k], poses[k]) for k in ids}
            # Exact binary differences avoid silently merging near-identical poses.
            origins = {k: tuple(map(Fraction, poses[k][0])) for k in ids}
        except Exception as exc:
            raise ValueError(f"collision placement in frame {i}: {exc}") from exc
        if i == 0:
            seated = located
        for a, b in combinations(ids, 2):
            delta = tuple(x-y for x, y in zip(origins[a], origins[b]))
            state = (poses[a][1], poses[b][1], delta)
            key = (a, b)
            if key in cache and cache[key][0] == state:
                probe = cache[key][1]
                reused += 1
            else:
                probe = _sample(located[a], located[b], key, allowed, clearance_mm)
                cache[key] = (state, probe)
            pairs.append(dict(frame=i, pair=[a, b], **probe))
            if not probe["ok"]:
                issues.append(dict(phase="motion", code=probe["classification"], frame=i, pair=[a, b],
                                   distance_mm=probe["distance_mm"], overlap_mm3=probe["overlap_mm3"]))
    order, report, failures = _sequence(ids, bodies, frames[0]["poses"], seated, sequence, allowed, clearance_mm)
    return dict(pairs=pairs, order=order, sequence=report, issues=issues+failures, continuous=False,
                contact_tolerance_mm=CONTACT_MM, clearance_mm=clearance_mm, cache_hits=reused)
