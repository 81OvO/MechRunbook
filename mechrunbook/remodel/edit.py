"""Local stock restoration, analytic cuts/pads and conservative face offsets."""
from dataclasses import replace
import math

from .brep import (ANG, EPS, boolean, close, dot, k, overlap, parallel, plus, rnd,
                   scale, sub, xyz)
from .recognize import Body, Feature
from .spec import check


def _volume(shape):
    return k.metrics(shape)["volume_mm3"]


def _tool(f):
    start = f.end(-1)
    radius = f.width/2
    if f.kind == "slot":
        a = (f.length-f.width)/2
        check(a >= 0.001, "NON_CAPSULE_SLOT")
        return k.make(dict(op="extrude", origin=start, axis=f.axis, x_dir=f.direction,
                           height=f.depth, profile=[
                               [-a, -radius], [a, -radius], dict(via=[a+radius, 0], to=[a, radius]),
                               [-a, radius], dict(via=[-a-radius, 0], to=[-a, -radius])]), {})
    return k.make(dict(op="cylinder", origin=start, axis=f.axis, height=f.depth, radius=radius), {})


def _restore(shape, tools, boss, adding=False):
    # Exact blanks allow endpoint and wall collisions to be detected by a
    # local volume balance. A clipped tool is never accepted as a valid cut.
    gain = boss == adding
    for tool in tools:
        before = _volume(shape)
        shape = boolean(shape, tool, "fuse" if gain else "cut")
        delivered = (_volume(shape)-before)*(1 if gain else -1)
        check(close(delivered, _volume(tool)), "FEATURE_INTERSECTION",
              actual_mm3=rnd(delivered), requested_mm3=rnd(_volume(tool)))
    return shape


def _profile(old, op):
    sizes = {"hole": {"diameter_mm"}, "boss": {"diameter_mm", "height_mm"},
             "slot": {"width_mm", "length_mm"}}
    allowed = sizes[old.kind] | {"op", "body", "feature", "center_mm"}
    if old.opening == "blind":
        allowed.add("depth_mm")
    check(op.keys() <= allowed, "UNSUPPORTED_DIMENSION", kind=old.kind)
    center = op.get("center_mm", old.center)
    depth = op.get("height_mm", op.get("depth_mm", old.depth))
    check(abs(dot(sub(center, old.center), old.axis)) <= old.depth/2 + EPS, "CENTER_OUTSIDE_SPAN")
    center = plus(center, old.axis, dot(sub(old.center, center), old.axis))
    if old.kind == "boss":
        center = plus(center, old.axis, (depth-old.depth)/2)
    elif old.opening == "blind":
        center = plus(center, old.axis, (old.depth-depth)/2)
    return replace(old, center=center, depth=depth, length=op.get("length_mm", old.length),
                   width=op.get("diameter_mm", op.get("width_mm", old.width)))


def _pattern(body, op):
    old = [body.select(sel, ("hole",)) for sel in op["holes"]]
    check(len(set(old)) == len(old), "DUPLICATE_TARGET")
    first = old[0]
    for f in old:
        check(f.opening == "through" and parallel(f.axis, first.axis)
              and abs(dot(sub(f.center, first.center), first.axis)) <= EPS
              and abs(first.depth-f.depth) <= EPS, "INCOMPATIBLE_PATTERN")
    centers = op.get("centers_mm", [f.center for f in old])
    new = [_profile(first, dict(diameter_mm=op["diameter_mm"], center_mm=p)) for p in centers]
    for i, f in enumerate(new):
        for peer in new[:i]:
            check(math.dist(f.center, peer.center) > f.width + EPS, "OVERLAPPING_PATTERN")
    return old, new


def _supported(body, feature):
    check(feature.opening in ("blind", "through", "base_to_tip"), "UNSUPPORTED_WALL")
    if feature.kind == "boss":
        signs = [-1]
    elif feature.opening == "blind":
        signs = [1]
    else:
        signs = [-1, 1]
    for sign in signs:
        normal = feature.axis if feature.kind == "boss" else scale(feature.axis, sign)
        matches = [p for p in body.features if p.kind == "plane" and p.edges & feature.edges
                   and math.dist(p.axis, normal) < ANG
                   and abs(dot(sub(p.center, feature.end(sign)), normal)) < EPS]
        check(len(matches) == 1, "UNSUPPORTED_JUNCTION", ref=feature.ref)


def _recover(body, desired):
    actual = body.select(dict(kind=desired.kind, at_mm=xyz(desired.center), axis=xyz(desired.axis)))
    check(actual.opening == desired.opening and abs(actual.width-desired.width) <= EPS
          and abs(actual.length-desired.length) <= EPS and abs(actual.depth-desired.depth) <= EPS
          and math.dist(actual.center, desired.center) <= EPS
          and (not desired.direction or parallel(actual.direction, desired.direction)),
          "FEATURE_NOT_REBUILT", requested=desired.row(), actual=actual.row())
    _supported(body, actual)
    return actual


def _unrelated(before, after, selected, allow_axial=False):
    # The stock test verifies shape outside the declared tools. Also ensure a
    # previously recognized, unrelated wall has not been swallowed by a tool.
    count = 0
    for f in before.features:
        if f in selected or f.kind not in ("hole", "boss", "slot"):
            continue
        matches = [g for g in after.features if g.key() == f.key() and g.kind == f.kind
                   and abs(g.width-f.width) < EPS and abs(g.length-f.length) < EPS
                   and g.opening == f.opening and (allow_axial or
                       (abs(g.depth-f.depth) < EPS and math.dist(g.center, f.center) < EPS))]
        check(len(matches) == 1, "UNRELATED_WALL_LOST", feature=f.ref)
        count += 1
    return count


def change(body, op):
    if op["op"] == "pattern":
        old, new = _pattern(body, op)
    else:
        old = [body.select(op["feature"], ("boss", "slot", "hole"))]
        new = [_profile(old[0], op)]
    for f in old:
        _supported(body, f)
    boss = old[0].kind == "boss"
    old_tools, new_tools = list(map(_tool, old)), list(map(_tool, new))
    stock = _restore(body.shape, old_tools, boss)
    after = Body(_restore(stock, new_tools, boss, adding=True))
    actual = [_recover(after, f) for f in new]
    unedited = _unrelated(body, after, old)
    # Undo only the requested new tools. The recovered stock must coincide
    # with the stock made independently by removing the original features.
    restored = _restore(after.shape, new_tools, boss)
    common = overlap(stock, restored)
    check(close(_volume(stock), common) and close(_volume(restored), common), "NONLOCAL_DELTA")
    links = {}
    if len(old) == len(actual):
        links = dict(zip(old, actual, strict=True))
    else:
        for f in old:
            peers = [g for g in actual if f.key() == g.key()]
            if len(peers) == 1:
                links[f] = peers[0]
    evidence = dict(before=[f.row() for f in old], after=[f.row() for f in actual],
                    unchanged_walls=unedited, restored_stock_mm3=rnd(_volume(stock)),
                    restored_common_mm3=rnd(common),
                    stock_difference_mm3=rnd(max(0, _volume(stock)+_volume(restored)-2*common)))
    return after, links, evidence


def offset(body, op):
    plane = body.select(op["feature"], ("plane",))
    d = op["distance_mm"]
    shift = scale(plane.axis, d)
    prism = k.BRepPrimAPI_MakePrism(plane.face, k.gp_Vec(*shift), True).Shape()
    after = Body(boolean(body.shape, prism, "fuse" if d > 0 else "cut"))
    check(close(after.volume-body.volume, d*plane.area), "OFFSET_INTERSECTION")
    expected = plus(plane.center, shift)
    matches = [p for p in after.features if p.kind == "plane" and math.dist(p.axis, plane.axis) < ANG
               and math.dist(p.center, expected) <= EPS and close(p.area, plane.area)]
    check(len(matches) == 1, "MOUNT_NOT_RECOVERED")
    unchanged = _unrelated(body, after, [plane], allow_axial=True)
    restored = boolean(after.shape, prism, "cut" if d > 0 else "fuse")
    common = overlap(body.shape, restored)
    check(close(common, body.volume) and close(common, _volume(restored)), "NONLOCAL_DELTA")
    return after, {plane: matches[0]}, dict(before=[plane.row()], after=[matches[0].row()],
                                            unchanged_walls=unchanged, offset_mm=d,
                                            restored_stock_mm3=rnd(body.volume), restored_common_mm3=rnd(common),
                                            stock_difference_mm3=rnd(max(0, body.volume+_volume(restored)-2*common)))
