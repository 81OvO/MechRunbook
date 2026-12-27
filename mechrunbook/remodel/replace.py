"""Replace exactly one occurrence and recover its world-space mounting frame."""
import math

from .brep import ANG, EPS, dot, k, parallel, plus, rnd, sub, unit, xyz
from .recognize import Body
from .spec import check


def _frame(body, selectors):
    mount = body.select(selectors["mount"], ("plane",))
    locators = [body.select(selectors[key], ("hole", "boss")) for key in ("primary", "clock")]
    points = []
    for locator in locators:
        check(locator.opening in ("through", "blind", "base_to_tip"), "UNSUPPORTED_LOCATOR")
        check(parallel(mount.axis, locator.axis), "WRONG_AXIS", ref=locator.ref)
        p = plus(locator.center, mount.axis, dot(sub(mount.center, locator.center), mount.axis))
        check(mount.edges & locator.edges and locator.at(p)
              and abs(math.dist(p, locator.center)-locator.depth/2) <= EPS, "DATUM_NOT_ON_MOUNT")
        # A blind bore floor is not its mounting face. A boss locates from its base.
        if locator.opening != "through":
            sign = -1 if locator.kind == "boss" else 1
            check(math.dist(locator.end(sign), p) < EPS and math.dist(locator.axis, mount.axis) < ANG,
                  "DATUM_ON_WRONG_END")
        points.append(p)
    length = math.dist(*points)
    check(length > EPS and locators[0] is not locators[1], "DEGENERATE_DATUM_FRAME")
    x = unit(sub(points[1], points[0]))
    frame = k.gp_Ax3(k.gp_Pnt(*points[0]), k.gp_Dir(*mount.axis), k.gp_Dir(*x))
    return [mount, *locators], points, frame


def _interfaces(original, replacement):
    for old, new in zip(original[1:], replacement[1:], strict=True):
        check(new.kind == old.kind and old.opening == new.opening
              and abs(new.width-old.width) <= EPS, "WRONG_LOCATOR",
              expected=old.row(), observed=new.row())
        if new.opening != "through":
            check(abs(old.depth-new.depth) <= EPS, "WRONG_ENGAGEMENT")


def substitute(body, donor, op):
    """Construct the one rigid placement implied by plane, origin and clock."""
    old, targets, world = _frame(body, op["datums"])
    proposed, origins, local = _frame(donor, op["replacement_datums"])
    _interfaces(old, proposed)
    check(abs(math.dist(*targets)-math.dist(*origins)) <= EPS, "WRONG_PITCH",
          original_mm=rnd(math.dist(*targets)), replacement_mm=rnd(math.dist(*origins)))
    transform = k.gp_Trsf()
    transform.SetDisplacement(local, world)
    placed = k.BRepBuilderAPI_Transform(donor.shape, transform, True).Shape()
    result = Body(k.one_solid(placed))
    locator_refs = [result.select(dict(kind=f.kind, at_mm=list(p), axis=list(f.axis)))
                    for p, f in zip(targets, old[1:], strict=True)]
    # A changed footprint need not contain the old mount's original pick point.
    # Require one real face that touches *both* recovered circular junctions.
    mounts = [p for p in result.features if p.kind == "plane" and math.dist(p.axis, old[0].axis) < ANG
              and abs(dot(sub(p.center, old[0].center), p.axis)) < EPS
              and all(p.edges & f.edges for f in locator_refs)]
    check(len(mounts) == 1, "MOUNT_NOT_RECOVERED")
    keys = ("mount", "primary", "clock")
    recovered, new_points, _ = _frame(result, {key: {"ref": f.ref} for key, f in
                                              zip(keys, [mounts[0], *locator_refs], strict=True)})
    _interfaces(old, recovered)
    residuals = [math.dist(x, y) for x, y in zip(targets, new_points, strict=True)]
    check(max(residuals) < EPS, "DATUM_TRANSFER_ERROR")
    repairs = [dict(role=role, previous=f.ref, replacement_local=g.ref, restored=h.ref)
               for role, f, g, h in zip(keys, old, proposed, recovered, strict=True)]
    evidence = dict(replacement_sha256=op["part"]["sha256"],
                    placement_3x4=[[round(transform.Value(i, j), 12) or 0.0 for j in range(1, 5)]
                                   for i in range(1, 4)],
                    before=[f.row() for f in old], after=[f.row() for f in recovered],
                    repaired_datums=repairs, picked_points_mm=list(map(xyz, targets)),
                    measured_points_mm=list(map(xyz, new_points)), residuals_mm=list(map(rnd, residuals)))
    return result, dict(zip(old, recovered, strict=True)), evidence
