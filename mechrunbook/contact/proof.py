"""Conservative motion cells over closed line segments or joint products."""
from collections import deque
from math import dist, hypot, isfinite, pi, radians, sin
from itertools import islice

from ..assembly.collision import _overlap, place
from ..sweep import (ROUND, add, cross, dot, extent, gap, interpolate, outward,
                     require, sub)
from .model import transforms


def contact_area(left, right, poses):
    """Boolean common of the designated *faces*, not of the supporting planes."""
    from OCP.collections import List_TopoDS_Shape
    from ..solid import kernel as k
    operands = []
    for faces, pose in zip((left, right), poses):
        group = List_TopoDS_Shape()
        for face in faces:
            group.Append(place(face, pose))
        operands.append(group)
    operation = k.BRepAlgoAPI_Common()
    operation.SetArguments(operands[0])
    operation.SetTools(operands[1])
    operation.SetNonDestructive(True)
    operation.Build()
    require(operation.IsDone() and not operation.Shape().IsNull(), "cannot intersect designated faces")
    props = k.GProp_GProps()
    k.BRepGProp.SurfaceProperties_s(operation.Shape(), props, 1e-10)
    area = props.Mass()
    require(isfinite(area) and area >= 0, "invalid contact area")
    return area


def measure(a, b, pose_a, pose_b, projected, padding):
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    first, second = place(a.geo.body, pose_a), place(b.geo.body, pose_b)
    # Do not rely on boundary distance to detect containment or disconnected overlaps.
    volume = _overlap(first, second) if projected <= padding else 0.
    if volume > 0:
        return dict(volume_mm3=volume, distance_mm=0.)
    query = BRepExtrema_DistShapeShape(first, second, 1e-8)
    require(query.IsDone() and query.NbSolution() > 0, "solid distance query failed")
    distance = query.Value()
    points = [list(query.PointOnShape1(1).Coord()), list(query.PointOnShape2(1).Coord())]
    require(isfinite(distance) and distance >= 0 and abs(dist(*points) - distance) <= padding,
            "inconsistent shape distance")
    return dict(distance_mm=distance, closest_points_mm=points, volume_mm3=volume)


def changes(a, b, joints, lo, hi):
    # Common ancestors cancel in their own frame, including whole shared slides.
    for k in sorted(a.reach.keys() ^ b.reach.keys()):
        delta = (hi[k] - lo[k]) / 2
        if not delta:
            continue
        if k in a.reach:
            delta = -delta
        if joints[k].rotary:
            radius = a.reach[k] if k in a.reach else b.reach[k]
            angle = min(pi, abs(radians(delta)))
            yield k, 2 * radius * sin(angle/2), angle, 0.
        else:
            yield k, abs(delta), 0., delta


def seating(box_a, box_b, faces, delta, axes, domain):
    """A supporting plane for the entire cell, with opposed local face normals.

    Change one joint at a time, distal first. Its world axis still has the
    midpoint direction, so the chord projected on n is bounded by the full
    chord times |axis x n|. A shared rotation has already been removed.
    """
    n, other = outward(box_a, faces[0]), outward(box_b, faces[1])
    residual = hypot(*add(n, other))
    height = dot(sub(box_b[0], box_a[0]), n) - extent(box_a, n) - extent(box_b, n)
    slide = 0.
    for k, movement, angle, displacement in delta:
        if angle:
            transverse = hypot(*cross(axes[k], n))
            height -= movement * transverse
            residual += 2 * sin(angle/2) * transverse
        else:
            change = displacement * dot(axes[k], n)
            slide += abs(change) if domain else change
    height -= abs(slide)
    return dict(faces=list(faces), normal_residual_bound=residual, height_lower_mm=height,
                supported=residual <= 1e-9 and height >= -ROUND)


class Proof:
    def __init__(self, model):
        self.model = model
        self.domain = model.mode == "domain"
        self.stats = dict(checks=0, broad_certificates=0, solid_tests=0, solid_certificates=0,
                          envelope_overlaps_cleared=0, seat_certificates=0, subdivisions=0)
        self.example = None
        self.seat_example = None

    def touch(self, state, pair, vertex, minimum, left, right):
        m = self.model
        q = m.path[vertex]
        info = dict(state=state, pair=list(pair), vertex=vertex, q=list(q), minimum_area_mm2=minimum)
        if self.stats["checks"] >= m.budget:
            return dict(info, status="UNVERIFIED", reason="budget")
        status, evidence, _ = self.check(state, pair, q, q)
        if status != "PASS":
            return {**info, **evidence, "status": status}
        tf, _ = transforms(m.joints, q)
        poses = [m.mounts[state][key].locate(tf)[0] for key in pair]
        try:
            area = contact_area(left, right, poses)
        except Exception as exc:
            return dict(info, status="UNVERIFIED", reason="geometry", error=str(exc))
        info["area_mm2"] = area
        tolerance = max(1e-8, minimum * 1e-8)
        if area < minimum - tolerance:
            return dict(info, status="FAIL", reason="contact_area")
        if area <= minimum + tolerance:
            return dict(info, status="UNVERIFIED", reason="area_threshold")
        return dict(info, status="PASS")

    def check(self, state, pair, lo, hi):
        """Return status, evidence and, if useful, the largest variable for splitting."""
        self.stats["checks"] += 1
        m = self.model
        a, b = (m.mounts[state][key] for key in pair)
        q = interpolate(lo, hi, .5)
        tf, axes = transforms(m.joints, q)
        pose_a, box_a = a.locate(tf)
        pose_b, box_b = b.locate(tf)
        delta = list(changes(a, b, m.joints, lo, hi))
        travel = sum(x[1] for x in delta)
        pad = 2e-6 + 4 * (a.geo.tolerance + b.geo.tolerance)
        required = m.clearance + travel + pad
        projection = gap(box_a, box_b, required)
        if projection > required:
            self.stats["broad_certificates"] += 1
            return "PASS", projection - travel - pad, None
        self.stats["solid_tests"] += 1
        row = dict(state=state, pair=list(pair), q=list(q), projection_mm=projection,
                   motion_bound_mm=travel, padding_mm=pad)
        try:
            row.update(measure(a, b, pose_a, pose_b, projection, pad))
        except Exception as exc:
            return "UNVERIFIED", dict(row, reason="geometry", error=str(exc)), None
        reserved = "access" in (a.geo.role, b.geo.role)
        if row["volume_mm3"] > 0:
            return "FAIL", dict(row, reason="access_obstructed" if reserved else "intersection"), None
        lower = row["distance_mm"] - pad - travel
        if lower > m.clearance:
            self.stats["solid_certificates"] += 1
            if projection <= 0:
                self.stats["envelope_overlaps_cleared"] += 1
                if self.example is None:
                    self.example = dict(row, cell=[list(lo), list(hi)], clearance_lower_mm=lower)
            return "PASS", lower, None
        faces = m.seats.get((state, *pair))
        if faces:
            seat = seating(box_a, box_b, faces, delta, axes, self.domain)
            row["seat"] = seat
            if seat["supported"]:
                self.stats["seat_certificates"] += 1
                if self.seat_example is None:
                    self.seat_example = dict(row, cell=[list(lo), list(hi)])
                return "PASS", None, None
        if row["distance_mm"] + pad < m.clearance:
            if not faces or not seating(box_a, box_b, faces, [], axes, self.domain)["supported"]:
                return "FAIL", dict(row, reason="clearance"), None
        reason = "separation_unproven"
        if row["distance_mm"] <= pad:
            reason = "unresolved_contact"
        variable = max(delta, key=lambda x: x[1])[0] if travel > 0 else None
        return "UNVERIFIED", dict(row, reason=reason), variable

    def cover(self, state, origin, target):
        """Breadth-first subdivision finds witnesses beyond an uncertain first contact."""
        queue = deque((pair, origin, target, 0., 1., 0) for pair in self.model.pairs)
        blocked, terminal, lower = None, 0, None
        while queue:
            pair, lo, hi, left, right, depth = queue.popleft()
            cell = dict(state=state, pair=list(pair), cell=[list(lo), list(hi)])
            if not self.domain:
                cell.update(interval=[left, right])
            if self.stats["checks"] >= self.model.budget or len(queue) > 65535:
                other = [dict(pair=list(p), cell=[list(a), list(b)],
                              **({} if self.domain else {"interval": [l, r]}))
                         for p, a, b, l, r, _ in islice(queue, 15)]
                reason = "budget" if self.stats["checks"] >= self.model.budget else "queue_limit"
                return dict(status="UNVERIFIED", reason=reason, unresolved=cell,
                            pending_cells=len(queue) + 1 + terminal, earlier_unresolved=blocked,
                            more_pending_examples=other)
            status, result, k = self.check(state, pair, lo, hi)
            if status == "PASS":
                if result is not None:
                    lower = result if lower is None else min(lower, result)
                continue
            mid = (left + right) / 2
            cell.update(result)
            if not self.domain:
                cell["fraction"] = mid
            if status == "FAIL":
                return dict(status=status, reason=result["reason"], witness=cell,
                            earlier_unresolved=blocked, pending_cells=len(queue) + terminal)
            if k is None or depth >= (48 if self.domain else 28):
                terminal += 1
                if blocked is None:
                    blocked = cell
                continue
            if depth == 0:
                # Test both boundary configurations, even for a contact of zero duration.
                queue.extend([(pair, lo, lo, left, left, 1), (pair, hi, hi, right, right, 1)])
            self.stats["subdivisions"] += 1
            if self.domain:
                center = ((lo[k] + hi[k]) / 2,)
                first = hi[:k] + center + hi[k+1:]
                second = lo[:k] + center + lo[k+1:]
            else:
                first = second = interpolate(lo, hi, .5)
            queue.extend([(pair, lo, first, left, mid, depth+1),
                          (pair, second, hi, mid, right, depth+1)])
        if blocked:
            return dict(status="UNVERIFIED", reason=blocked["reason"], unresolved=blocked,
                        pending_cells=terminal)
        return dict(status="PASS", clearance_lower_mm=lower)

