"""A3 review drawings and unscaled DXF profiles of axisymmetric turned parts.

Lengths, face locations and line weights on the SVG are in paper mm. Both
orthographic views use the same linear scale. The auxiliary chamfer detail
is explicitly schematic. The meridian is shared with the solid builder.
"""
from math import floor, hypot, log10
from xml.etree.ElementTree import Element, SubElement, tostring

INK = "#152f40"
DIM = "#005f62"
NOTE = "#455e6f"
HOLD = "#8b401a"
RULE = "#97afb8"
LIGHT = "#ecf2f4"
MONO = "Consolas, DejaVu Sans Mono, monospace"
CY = 110
CX = 147.5
END = 349.5


def _n(x):
    return f"{x:.8f}".rstrip("0").rstrip(".") if x else "0"


def _g(parent, name, **props):
    return SubElement(parent, "g", id=name, **{
        "data-" + k.replace("_", "-"): str(v) for k, v in props.items()
    })


def _text(g, x, y, value, size=3.3, color=INK, anchor="start", bold=False, mono=False):
    node = SubElement(g, "text", x=_n(x), y=_n(y), fill=color, **{
        "font-size": _n(size), "text-anchor": anchor,
        "font-weight": "bold" if bold else "normal",
    })
    if mono:
        node.set("font-family", MONO)
    node.text = str(value)


def _line(g, a, b, color=INK, width=.25, dash=None):
    node = SubElement(g, "line", x1=_n(a[0]), y1=_n(a[1]), x2=_n(b[0]), y2=_n(b[1]),
                      stroke=color, **{"stroke-width": _n(width)})
    if dash:
        node.set("stroke-dasharray", dash)


def _box(g, x, y, w, h, color=INK, width=.3, fill="none"):
    SubElement(g, "rect", x=_n(x), y=_n(y), width=_n(w), height=_n(h),
               stroke=color, fill=fill, **{"stroke-width": _n(width)})


def _poly(g, vertices, fill, color=INK, width=.45):
    points = " ".join(_n(x)+","+_n(y) for x, y in vertices)
    SubElement(g, "polygon", points=points, stroke=color, fill=fill, **{"stroke-width": _n(width)})


def _arrow(g, tip, direction, color=DIM, length=3.2, half=.55):
    x, y = tip
    u, v = direction
    d = hypot(u, v)
    u, v = u/d, v/d
    _poly(g, (tip, (x+length*u+half*v, y+length*v-half*u),
              (x+length*u-half*v, y+length*v+half*u)), color, color, .08)


def _rings(profile):
    """Right projection. A nearer shoulder hides edges inside its radial span.

    The near chamfer transitions are visible. Further cylinders emerge only
    beyond the previous OD envelope or inside the previous bore envelope.
    Coincident circles are drawn once, preferring the visible edge.
    """
    end = max(x for x, r in profile)
    i = next(i for i, (x, r) in enumerate(profile) if x == end)
    outer = list(reversed(profile[:i+1]))
    inner = profile[i+1:]
    visible = {outer[0][1], inner[0][1]}
    for contour, sign in ((outer, 1), (inner, -1)):
        limit = sign*contour[0][1]
        for _, radius in contour[1:]:
            if sign*radius > limit:
                visible.add(radius)
                limit = sign*radius
    return [(r, r in visible) for r in sorted({r for x, r in profile}) if r > 0]


def profile_dxf(part, profile):
    """1:1 model space in mm, separate meridian and projection layers.

    Use MERIDIAN alone when revolving about +X. The SVG carries the
    controlling dimensions and review status.
    """
    length = max(x for x, r in profile)
    rmax = max(r for x, r in profile)
    center = length + 1.5*rmax
    layers = ("0", "MERIDIAN", "MIRROR", "END_VISIBLE", "END_HIDDEN", "AXIS")
    rows = [999, f"REVIEW ONLY / {part['id']} / REV {part['revision']} / SEE SVG FOR LIMITS",
            0, "SECTION", 2, "HEADER", 9, "$ACADVER", 1, "AC1015", 9, "$INSUNITS", 70, 4,
            0, "ENDSEC", 0, "SECTION", 2, "TABLES", 0, "TABLE", 2, "LAYER",
            100, "AcDbSymbolTable", 70, len(layers)]
    for key, color in zip(layers, (7, 7, 7, 7, 8, 4), strict=True):
        rows.extend((0, "LAYER", 100, "AcDbSymbolTableRecord", 100, "AcDbLayerTableRecord",
                     2, key, 70, 0, 62, color, 6, "CONTINUOUS"))
    rows.extend((0, "ENDTAB", 0, "ENDSEC", 0, "SECTION", 2, "ENTITIES"))
    for key, sign in (("MERIDIAN", 1), ("MIRROR", -1)):
        rows.extend((0, "LWPOLYLINE", 100, "AcDbEntity", 8, key, 100, "AcDbPolyline",
                     90, len(profile), 70, 1))
        for x, r in profile:
            rows.extend((10, _n(x), 20, _n(sign*r)))
    for radius, visible in _rings(profile):
        rows.extend((0, "CIRCLE", 100, "AcDbEntity", 8, "END_VISIBLE" if visible else "END_HIDDEN",
                     100, "AcDbCircle", 10, _n(center), 20, 0, 30, 0, 40, _n(radius)))
    rows.extend((0, "LINE", 100, "AcDbEntity", 8, "AXIS", 100, "AcDbLine",
                 10, _n(-.1*rmax), 20, 0, 30, 0, 11, _n(length+.1*rmax), 21, 0,
                 31, 0, 0, "ENDSEC", 0, "EOF"))
    return "\r\n".join(map(str, rows)) + "\r\n"


def _scale(length, diameter, rows):
    # Preferred ratios plus intermediate scales for thin rings and long shafts.
    bound = min((146 if rows == 4 else 166)/length, 80/diameter)
    decade = floor(log10(bound))
    factor = max(t for t in (1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10)
                 if t*10**decade <= bound*(1+1e-12))
    return round(factor*10**decade, 10)


def _views(svg, profile, left, scale):
    radius = max(r for x, r in profile)*scale
    defs = SubElement(svg, "defs")
    pattern = SubElement(defs, "pattern", id="hatch", patternUnits="userSpaceOnUse",
                         width="3.4", height="3.4")
    _line(pattern, (0, 3.4), (3.4, 0), NOTE, .18)
    section = _g(svg, "section-xx", scale=_n(scale), x0=_n(left), axis_y=CY)
    top = [(left+x*scale, CY-r*scale) for x, r in profile]
    if profile[-1][1]:
        _poly(section, top, "url(#hatch)")
        _poly(section, [(x, 2*CY-y) for x, y in top], "url(#hatch)")
    else:
        # A solid has no visible seam on the revolution axis.
        _poly(section, top[:-2]+[(x, 2*CY-y) for x, y in reversed(top[:-2])], "url(#hatch)")
    _line(section, (left-4, CY), (2*CX-left+4, CY), NOTE, .2, "9 1.4 1 1.4")
    end = _g(svg, "right-view", scale=_n(scale), from_axis="+X")
    for r, visible in _rings(profile):
        circle = SubElement(end, "circle", cx=_n(END), cy=_n(CY), r=_n(r*scale),
                            fill="none", stroke=INK if visible else NOTE,
                            **{"stroke-width": ".45" if visible else ".22", "data-r-mm": _n(r)})
        if not visible:
            circle.set("stroke-dasharray", "2.3 1.25")
    t = radius + 4
    _line(end, (END-t, CY), (END+t, CY), NOTE, .2, "9 1.4 1 1.4")
    _line(end, (END, CY-t), (END, CY+t), NOTE, .2, "9 1.4 1 1.4")
    for sign in (-1, 1):
        y = CY+sign*(radius+8)
        _line(end, (END, y), (END, y-sign*6), INK, .6)
        _line(end, (END-10, y), (END, y), INK, .35)
        _arrow(end, (END, y), (-1, 0), INK, 3.7, .7)
        _text(end, END-12, y+1.2, "X", 4, INK, "end", True)


def _limits(parent, key, row, diameter=False):
    g = _g(parent, "dim-"+key, nominal_mm=_n(row["nominal_mm"]),
           lower_mm=_n(row["lower_mm"]), upper_mm=_n(row["upper_mm"]))
    base = ("Ø" if diameter else "") + _n(row["nominal_mm"])
    upper, lower = [("+" if a > 0 else "") + _n(a) for a in (row["upper_mm"], row["lower_mm"])]
    label = SubElement(g, "g")
    w0 = 2.16*len(base)
    w1 = 1.75*max(len(upper), len(lower))
    _text(label, 0, 1.25, base, 3.55, DIM, bold=True, mono=True)
    _text(label, w0+.8, -.6, upper, 2.8, DIM, mono=True)
    _text(label, w0+.8, 2.45, lower, 2.8, DIM, mono=True)
    return g, label, w0+.8+w1


def _span(g, x1, x2, y):
    flip = x2-x1 < 8
    for x, sign in ((x1, 1), (x2, -1)):
        _arrow(g, (x, y), (-sign if flip else sign, 0))
    pad = 4.7 if flip else 0
    _line(g, (x1-pad, y), (x2+pad, y), DIM)


def _axial(svg, part, profile, left, scale):
    g = _g(svg, "axial-dimensions")
    seg = part["segments"]
    dims = part["dimensions"]
    stations = [0]
    for s in seg:
        stations.append(round(stations[-1] + dims[s["length"]]["nominal_mm"], 3))
    xs = [left + z*scale for z in stations]
    # Interior bore shoulders may be the only physical edge at a station.
    for x, z in zip(xs, stations, strict=True):
        r = max(r for xp, r in profile if round(xp, 3) == z)
        _line(g, (x, CY-r*scale-1), (x, 42 if z in (0, stations[-1]) and len(seg) > 1 else
                                     53 if len(seg) > 2 else 64), DIM, .2)
    for i, s in enumerate(seg):
        key = s["length"]
        group, label, w = _limits(g, key, dims[key])
        width = 1.9*len(key)+2+w
        a, b = xs[i:i+2]
        y = 66 - 11*min(i, len(seg)-i-1)
        _span(group, a, b, y)
        if b-a >= width+2:
            start = (a+b-width)/2
        elif i < len(seg)/2:
            start = a-5-width
            _line(group, (start-1, y), (a, y), DIM)
        else:
            start = b+5
            _line(group, (b, y), (start+width+1, y), DIM)
        # Break only the witness behind a displaced label on a short land.
        if start < a or start > b:
            mask = Element("rect", x=_n(start-.3), y=_n(y-8.1), width=_n(width+.6),
                           height="6.7", fill="white")
            group.insert(0, mask)
        _text(group, start, y-3.5, key, 3, NOTE, bold=True, mono=True)
        label.set("transform", f"translate({_n(start+width-w)} {y-4.6})")
    if len(seg) > 1:
        total = _g(g, "overall-reference", nominal_mm=_n(stations[-1]))
        _span(total, xs[0], xs[-1], 44)
        _text(total, CX if xs[-1]-xs[0] >= 33 else xs[-1]+6, 42.3,
              f"({_n(stations[-1])}) REF", 3.3, DIM,
              "middle" if xs[-1]-xs[0] >= 33 else "start", True)
        if xs[-1]-xs[0] < 33:
            _line(total, (xs[-1], 44), (xs[-1]+34, 44), DIM)


def _diameters(svg, part, left, scale, role, sign):
    dims = part["dimensions"]
    x = 0
    features = {}
    for s in part["segments"]:
        key = s[role]
        end = x+dims[s["length"]]["nominal_mm"]
        if key:
            features[key] = (features.get(key, (x,))[0], end)
        x = end
    outer = CX-left
    start = outer + (48 if outer < 38 else 13)
    g = _g(svg, "outer-diameters" if sign < 0 else "inner-diameters")
    # Smaller dimensions go nearest the part so outer witnesses miss the
    # inner numeric labels. Move labels on small circles below all witnesses.
    for i, key in enumerate(sorted(features, key=lambda k: dims[k]["nominal_mm"])):
        a, b = features[key]
        chamfer = dims[part["chamfer"]]["nominal_mm"]
        x1 = left + (a+(chamfer if not a else 0))*scale
        x2 = left + (b-(chamfer if b == x else 0))*scale
        origin = x1 if sign < 0 else x2
        r = dims[key]["nominal_mm"]*scale/2
        u = CX + sign*(start+14.5*i)
        group, label, width = _limits(g, key, dims[key], True)
        group.set("data-role", role)
        for y, d in ((CY-r, 1), (CY+r, -1)):
            _line(group, (origin+sign*.7, y), (u+sign*1.5, y), DIM, .2)
            _arrow(group, (u, y), (0, d if r >= 4 else -d))
        offset = 4.4 if r < 4 else 0
        id_width = 1.9*len(key)+2
        outside = width+3 > 2*r
        inline = width+id_width+3 <= 2*r
        bottom = 153+width if outside else CY+(width-(id_width if inline else 0))/2
        shift = 7.5 if outside and key == part["datum_axis"] else 4.5
        label.set("transform", f"translate({_n(u-shift)} {_n(bottom)}) rotate(-90)")
        _line(group, (u, CY-r-offset), (u, bottom+1 if outside else CY+r+offset), DIM)
        if inline:
            _text(label, -id_width, 1.1, key, 3, NOTE, bold=True, mono=True)
        else:
            _text(group, u-2, 192, key, 3.15, DIM, "middle", True, True)
        if key == part["datum_axis"]:
            datum = _g(group, "datum-a", feature=key)
            _poly(datum, [(u-1.6, CY+r), (u+1.6, CY+r), (u, CY+r+3)], INK)
            _line(datum, (u, CY+r+3), (u, 161), INK, .35)
            _box(datum, u-3.5, 161, 7, 7, INK, .38, "white")
            _text(datum, u, 166, "A", 4, INK, "middle", True)


def _control(g, x, y, symbol, value, datum):
    """Horizontal geometric tolerance frame centered on y."""
    _box(g, x, y-3.5, 29, 7, INK, .35, "white")
    for dx in (7, 22):
        _line(g, (x+dx, y-3.5), (x+dx, y+3.5), INK, .35)
    _text(g, x+14.5, y+1.2, _n(value), 3.3, INK, "middle", True, True)
    _text(g, x+25.5, y+1.2, datum, 3.7, INK, "middle", True)
    if symbol == "perpendicularity":
        _line(g, (x+1, y+2), (x+6, y+2), INK, .4)
        _line(g, (x+3.5, y+2), (x+3.5, y-2.2), INK, .4)
    elif symbol == "parallelism":
        for dx in (1.3, 3.6):
            _line(g, (x+dx, y+2.2), (x+dx+2, y-2.2), INK, .4)
    else:
        _line(g, (x+.9, y+2), (x+3.6, y+2), INK, .38)
        for dx in (.9, 3.6):
            tip = (x+dx+2.25, y-2.15)
            _line(g, (x+dx, y+2), tip, INK, .38)
            _arrow(g, tip, (-2.25, 4.15), INK, 1.95, .47)


def _face_controls(svg, part, left, profile, scale):
    for side, sign in (("left", -1), ("right", 1)):
        base = part["datum_face"] == side
        kind = "perpendicularity" if base else "parallelism"
        grp = _g(svg, "control-"+kind, face=side, tolerance_mm=_n(part[kind+"_mm"]))
        x = CX + sign*(CX-left)
        # Extend from actual end edge. Leaders point inward on narrow washers.
        z = 0 if sign < 0 else max(u for u, r in profile)
        r = max(r for u, r in profile if u == z)
        _line(grp, (x, CY+r*scale+.8), (x, 183), INK, .23)
        d = sign if CX-left < 38 else -sign
        _control(grp, x+(7 if d > 0 else -36), 179, kind, part[kind+"_mm"], "A" if base else "B")
        _line(grp, (x, 179), (x+7*d, 179))
        _arrow(grp, (x, 179), (d, 0), INK)
        _text(grp, x+21.5*d, 190, side.upper()+" END", 2.9, NOTE, "middle", True)
        if base:
            datum = _g(grp, "datum-b", face=side)
            _poly(datum, [(x, 162.4), (x, 165.6), (x+3*d, 164)], INK)
            _line(datum, (x+3*d, 164), (x+8*d, 164), INK, .35)
            _box(datum, x+(8 if d > 0 else -15), 160.5, 7, 7, INK, .38, "white")
            _text(datum, x+11.5*d, 165.4, "B", 4, INK, "middle", True)


def _chamfers(svg, part):
    key = part["chamfer"]
    row = part["dimensions"][key]
    bore = bool(part["segments"][0]["id_mm"])
    g, label, width = _limits(svg, key, row)
    g.set("data-count", "4" if bore else "2")
    g.set("data-angle-tol-deg", _n(part["angle_tol_deg"]))
    _line(g, (287, 164), (412, 164), RULE)
    _text(g, 292, 171, "端部倒角   END CHAMFERS", 3.4, DIM, bold=True)
    _text(g, 407, 171, "OD + ID  /  4×" if bore else "OD  /  2×", 3.45, DIM, "end", True)
    # Enlarged 45° geometry, with both leg length and angle defined.
    for a, b in [((301, 187), (311, 177)),
                 ((311, 177), (320, 177))]:
        _line(g, a, b, INK, .45)
    _line(g, (301, 187), (301, 193), INK, .45)
    _line(g, (301, 177), (311, 177), NOTE, .2, "1 .8")
    _line(g, (301, 177), (301, 187), NOTE, .2, "1 .8")
    _line(g, (306, 182), (316, 190), DIM)
    _arrow(g, (306, 182), (10, 8))
    _line(g, (316, 190), (322, 190), DIM)
    _text(g, 293, 181, "NTS", 2.6, NOTE, "middle")
    _text(g, 324, 181, key, 3.2, NOTE, bold=True, mono=True)
    label.set("transform", "translate(338 179.8)")
    _text(g, 340+width, 181, f"× 45° ±{_n(part['angle_tol_deg'])}°", 3.5, DIM, bold=True)
    _text(g, 324, 187.5, "轴向长度，角度相对轴线    /    Axial leg, angle to axis", 3, NOTE)
    _text(g, 324, 193, f"Ra {_n(row['ra_um'])} µm max    /    BOTH ENDS", 3.1, INK)


def _finish_table(svg, part):
    dims = part["dimensions"]
    g = _g(svg, "finish-table")
    _text(g, 13, 203.5, "表面粗糙度   SURFACE FINISH", 3.55, DIM, bold=True)
    for a, b in [((75, 201), (77, 204.5)), ((77, 204.5), (80.5, 198.5)),
                 ((80.5, 198.5), (99, 198.5))]:
        _line(g, a, b, INK, .35)
    _text(g, 81, 203.3, "Ra max", 3.1, INK, bold=True)
    _text(g, 157, 203.5, f"左端面  LEFT    Ra {_n(part['left_ra_um'])} µm", 3.2, INK, "end", True)
    columns = [19, 39, 60, 80, 100, 120, 144]
    for col, name in zip(columns, ("SEG", "L", "OD", "Ra", "ID", "Ra", "RIGHT Ra"), strict=True):
        _text(g, col, 213, name, 3.1, NOTE, "middle", True)
    for x in (29, 49, 90, 130):
        _line(g, (x, 207), (x, 254), RULE, .2)
    for i, s in enumerate(part["segments"]):
        y = 222+i*9.1
        line = _g(g, "segment-"+s["id"], length=s["length"], od=s["od"], bore=s["id_mm"] or "")
        _line(line, (8, y-5.7), (162, y-5.7), RULE, .18)
        row = [s["id"], s["length"], s["od"], _n(dims[s["od"]]["ra_um"]), s["id_mm"] or "–",
               _n(dims[s["id_mm"]]["ra_um"]) if s["id_mm"] else "–", _n(dims[s["length"]]["ra_um"])]
        for j, (x, label) in enumerate(zip(columns, row, strict=True)):
            _text(line, x, y, label, 3.35, DIM if j in (1, 2, 4) else INK, "middle", True, True)
    if len(part["segments"]) < 4:
        _line(g, (8, 244), (162, 244), RULE, .18)
        _box(g, 8.2, 244.3, 153.5, 9.3, "none", 0, "white")
        _text(g, 13, 250, "按轴段从左往右读取  /  Read segments from the left end.", 3.2, NOTE)


def _requirements(svg, part):
    g = _g(svg, "inspection")
    _text(g, 167, 203.5, "基准与检验   DATUMS & INSPECTION", 3.55, DIM, bold=True)
    _text(g, 167, 215, "A", 3.8, INK, bold=True)
    _text(g, 174, 215, "圆柱轴线   Axis of "+part["datum_axis"], 3.4, INK, bold=True)
    _text(g, 229, 215, "B", 3.8, INK, bold=True)
    side = "左端面  Left end" if part["datum_face"] == "left" else "右端面  Right end"
    _text(g, 236, 215, side, 3.4, INK, bold=True)
    if part["runout_mm"] is not None:
        frame = _g(g, "control-total-runout", except_feature=part["datum_axis"],
                   tolerance_mm=_n(part["runout_mm"]))
        _control(frame, 167, 226, "runout", part["runout_mm"], "A")
        _text(frame, 200, 225, "其余各圆柱面分别控制全跳动", 3.25, INK, bold=True)
        _text(frame, 200, 230.4, "Total runout on each other cylinder", 3.15, NOTE)
    else:
        _text(g, 167, 227, "单一圆柱面   /   No secondary cylinder for runout", 3.3, NOTE)
    _text(g, 167, 241, "以 20 °C 为尺寸检测基准，量具能力待现场确认。", 3.35)
    _text(g, 167, 248, "Inspect at 20 °C per inspection.csv. Confirm gauge capability.", 3.2, NOTE)

    _text(g, 292, 203.5, "技术要求   TECHNICAL NOTES", 3.55, DIM, bold=True)
    _text(g, 292, 215, "按标注审图，括号内为参考值，禁止量图。", 3.3)
    _text(g, 292, 221, "Use stated values. Parentheses denote reference only.", 3.12, NOTE)
    _text(g, 292, 229.5, "Ra 为上限，RIGHT Ra 指该段右侧平面。", 3.3)
    _text(g, 292, 235.5, "Ra limits in µm. RIGHT Ra covers the right station face.", 3.12, NOTE)
    _text(g, 292, 244, "工厂复核台肩根部、毛刺处理与检测可达性。", 3.3)
    _text(g, 292, 250, "Review root relief, deburring and inspection access.", 3.12, NOTE)


def _frame(svg, part, status, scale):
    g = _g(svg, "sheet-frame")
    _box(g, 0, 0, 420, 297, "none", 0, "white")
    _box(g, 8, 196, 404, 11, "none", 0, LIGHT)
    _box(g, 8, 8, 404, 281, INK, .65)
    for y in (26, 196, 254):
        _line(g, (8, y), (412, y), INK, .45)
    _line(g, (287, 26), (287, 289), INK, .35)
    _line(g, (162, 196), (162, 289), INK, .35)
    _line(g, (8, 207), (412, 207), RULE, .2)
    _text(g, 13, 15, "MECHRUNBOOK    /    TURNING", 3.4, DIM, bold=True)
    _text(g, 13, 22, "车削件工程图   PART DRAWING", 4.15, INK, bold=True)
    _text(g, 106, 19.5, part["title"], 5.7, INK, bold=True, mono=True)
    _text(g, 282, 19.5, part["id"]+"  /  "+part["revision"], 4.65, DIM, "end", True, True)
    _line(g, (287, 8), (287, 26), INK, .35)
    _text(g, 292, 15, "仅供审图    REVIEW ONLY", 4.15, HOLD, bold=True)
    _text(g, 292, 22, "未经制造放行    NOT RELEASED FOR PRODUCTION", 3.5, HOLD, bold=True)
    _text(g, 13, 34, "01    X–X   轴向全剖   LONGITUDINAL SECTION", 3.5, DIM, bold=True)
    _text(g, 282, 34, "轴向   +X  →", 3.3, NOTE, "end", True)
    _text(g, 292, 34, "02    右视图   RIGHT END", 3.5, DIM, bold=True)
    _text(g, 407, 34, "FROM  +X", 3.3, NOTE, "end", True)
    for x, name, dash in ((292, "Visible", None), (332, "Hidden", "2.3 1.25"), (372, "Axis", "7 1.4 1 1.4")):
        _line(g, (x, 44), (x+12, 44), NOTE, .2 if dash else .45, dash)
        _text(g, x+15, 45, name, 3.1, NOTE)
    t = _g(g, "title-block")
    _line(t, (8, 271.5), (412, 271.5), INK, .3)
    for x in (74, 225, 253, 337, 374):
        _line(t, (x, 254), (x, 271.5), INK, .3)
    ratio = f"{_n(scale)} : 1" if scale >= 1 else f"1 : {_n(1/scale)}"
    for i, (x, key, value) in enumerate(((13, "材料   MATERIAL", part["material"]),
                          (79, "状态   CONDITION", part["condition"]),
                          (167, "图号   DRAWING", part["id"]),
                          (230, "版次   REV", part["revision"]),
                          (258, "单位   UNIT", "mm"),
                          (292, "比例   SCALE", ratio),
                          (342, "图幅   SIZE", "A3"),
                          (379, "页码   SHEET", "1 / 1"),
                          (13, "工艺   PROCESS", part["process"]),
                          (167, "投影   PROJECTION", "第三角法   THIRD ANGLE    /    100% PRINT"),
                          (292, "整套设计筛查   SET SCREENING", status+"    /    REVIEW ONLY"))):
        lower = i >= 8
        y = 277.5 if lower else 260
        _text(t, x, y, key, 3, NOTE, bold=True)
        _text(t, x, y+7.5, value, 3.95, HOLD if lower and x == 292 else INK,
              bold=True, mono=not (lower and x == 167))


def sheet(part: dict, profile: list[list[float]], screening_status: str) -> str:
    """Render a complete normalized part and its meridian, without a CAD runtime."""
    length = max(x for x, r in profile)
    diameter = 2*max(r for x, r in profile)
    rows = max(len({s[key] for s in part["segments"]}) for key in ("od", "id_mm"))
    scale = _scale(length, diameter, rows)
    left = CX - length*scale/2
    svg = Element("svg", xmlns="http://www.w3.org/2000/svg", width="420mm", height="297mm",
                  viewBox="0 0 420 297", role="img", **{
                      "font-family": "Arial, Microsoft YaHei, Noto Sans CJK SC, sans-serif",
                      "stroke-linejoin": "round", "data-drawing": part["id"],
                      "data-revision": part["revision"], "data-scale": _n(scale),
                      "data-screening": screening_status})
    SubElement(svg, "title").text = f"{part['id']} / {part['revision']} / {part['title']}"
    SubElement(svg, "desc").text = (
        "A3 third angle. Linear dimensions in mm. Use written values only. "
        "REVIEW ONLY. No production or safety approval.")
    _frame(svg, part, screening_status, scale)
    _views(svg, profile, left, scale)
    _axial(svg, part, profile, left, scale)
    _diameters(svg, part, left, scale, "od", -1)
    _diameters(svg, part, left, scale, "id_mm", 1)
    _face_controls(svg, part, left, profile, scale)
    _chamfers(svg, part)
    _finish_table(svg, part)
    _requirements(svg, part)
    return tostring(svg, encoding="unicode")+"\n"

