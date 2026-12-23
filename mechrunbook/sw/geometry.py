"""Offline geometric calculations for an XY plate and aligned bounding boxes."""

from decimal import Decimal, localcontext
from math import fsum, sqrt, pi

from .validation import fields, identifier, number, require


def plate(request):
    """Normalize a plate and evaluate its exact circular-section moments in mm."""
    fields(request, "name", "width_mm", "height_mm", "thickness_mm", "holes")
    name = identifier(request["name"])
    w, h, t = [number(request[k + "_mm"], k, 0.01, 10000)
               for k in ("width", "height", "thickness")]
    holes = request["holes"]
    require(type(holes) is list and len(holes) <= 256, "expected 0 to 256 holes")
    normalized, areas, mx, my = [], [w*h], [w*w*h/2], [w*h*h/2]
    for i, hole in enumerate(holes):
        fields(hole, "x_mm", "y_mm", "diameter_mm")
        x = number(hole["x_mm"], "x_mm", 0, w)
        y = number(hole["y_mm"], "y_mm", 0, h)
        r = number(hole["diameter_mm"], "diameter_mm", 0.01, min(w, h))/2
        require(min(x, y, w-x, h-y) - r > 1e-8, f"hole {i} touches or crosses the boundary")
        for j, prior in enumerate(normalized):
            dx, dy = prior["x_mm"]-x, prior["y_mm"]-y
            d = sqrt(dx*dx + dy*dy)
            require(d - r - prior["diameter_mm"]/2 > 1e-8, f"holes {j} and {i} touch or overlap")
        area = -pi*r*r
        areas.append(area)
        mx.append(area*x)
        my.append(area*y)
        normalized.append(dict(x_mm=x, y_mm=y, diameter_mm=2*r))
    a = fsum(areas)
    require(a > 0, "no remaining material")
    part = dict(name=name, width_mm=w, height_mm=h, thickness_mm=t, holes=normalized)
    stats = dict(area_mm2=a, volume_mm3=a*t, centroid_mm=[fsum(mx)/a, fsum(my)/a, t/2],
                 hole_count=len(normalized), origin="lower_left", extrusion_axis="+Z")
    return part, stats


def dxf(part):
    """DXF AC1015. The 2D profile consists of one closed polyline and true circles."""
    w, h = part["width_mm"], part["height_mm"]
    rows = [0, "SECTION", 2, "HEADER", 9, "$ACADVER", 1, "AC1015",
            9, "$INSUNITS", 70, 4, 0, "ENDSEC", 0, "SECTION", 2, "ENTITIES",
            0, "LWPOLYLINE", 100, "AcDbEntity", 8, 0, 100, "AcDbPolyline", 90, 4, 70, 1]
    for x, y in ((0, 0), (w, 0), (w, h), (0, h)):
        rows.extend((10, x, 20, y))
    for hole in part["holes"]:
        rows.extend((0, "CIRCLE", 100, "AcDbEntity", 8, 0, 100, "AcDbCircle",
                     10, hole["x_mm"], 20, hole["y_mm"], 30, 0, 40, hole["diameter_mm"]/2))
    rows.extend((0, "ENDSEC", 0, "EOF"))
    return ("\r\n".join(map(str, rows)) + "\r\n").encode("ascii")


def coordinate(value):
    require(type(value) in (Decimal, int, float), "coordinate must be numeric")
    d = Decimal(str(value))
    require(d.is_finite() and len(d.as_tuple().digits) <= 64,
            "expected a finite coordinate with at most 64 significant digits")
    require(d.copy_abs() <= 10**9, "coordinate outside [-1e9, 1e9]")
    require(not d or float(d) != 0, "coordinate underflow")
    return d if d else Decimal(0)


def vector(values):
    require(type(values) is list and len(values)==3, "expected [x, y, z] in mm")
    return [coordinate(v) for v in values]


def box(obj):
    fields(obj, "min_mm", "max_mm")
    result = list(zip(vector(obj["min_mm"]), vector(obj["max_mm"])))
    require(all(b-a >= Decimal("0.000001") for a, b in result), "box has a reversed or tiny extent")
    return result


def overlap(request):
    """Test discrete translations. A positive result concerns the envelopes only."""
    fields(request, "schema", "fixed", "moving", "offsets_mm")
    offsets = request["offsets_mm"]
    require(type(offsets) is list and 1 <= len(offsets) <= 4096,
            "expected 1 to 4096 translation vectors")
    with localcontext() as context:
        # Each accepted nonzero coordinate has exponent >= -387 (64 digits,
        # smallest binary64 subnormal). Three spans fit in 3 * (387 + 10) digits.
        context.prec = 1280
        fixed, moving = box(request["fixed"]), box(request["moving"])
        worst = None
        hits = contacts = 0
        for index, raw in enumerate(offsets):
            offset = vector(raw)
            spans = [min(b, d+delta)-max(a, c+delta)
                     for (a,b),(c,d),delta in zip(fixed, moving, offset)]
            x, y, z = [max(Decimal(0), span) for span in spans]
            volume = x*y*z
            require(not volume or all(float(n) > 0 for n in (x, y, z, volume)),
                    "overlap extent or volume underflow")
            hits += int(volume > 0)
            contacts += int(min(spans) == 0)
            if worst is None or volume > worst[0]:
                worst = (volume, index, [float(x), float(y), float(z)])
        return dict(status="FAIL" if hits else "PASS", scope="discrete_axis_aligned_boxes",
                    poses=len(offsets), overlap_count=hits, touching_count=contacts,
                    maximum_overlap_mm3=float(worst[0]), worst_index=worst[1] if hits else None,
                    overlap_extents_mm=worst[2] if hits else None,
                    operator="<=", limit_mm3=0, native_interference_verified=False)
