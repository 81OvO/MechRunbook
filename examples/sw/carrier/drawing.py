"""Self-contained reference drawing in SVG and layered 2D exchange geometry."""

from xml.etree.ElementTree import Element, SubElement, tostring


def n(value):
    return f"{value:.6f}".rstrip("0").rstrip(".") if value else "0"


def make_dxf(d, outline, holes):
    """R12 ASCII model space. One drawing unit is one millimetre."""
    tokens = []

    def emit(*pairs):
        for code, value in pairs:
            tokens.append(str(code))
            tokens.append(n(value) if isinstance(value, float) else str(value))

    layers = {"0": 7, "PROFILE": 7, "PAD": 4, "BORE": 1, "MOUNT": 3, "RELIEF": 5}
    emit((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1009"),
         (9, "$LUNITS"), (70, 2), (9, "$LUPREC"), (70, 4), (0, "ENDSEC"),
         (0, "SECTION"), (2, "TABLES"), (0, "TABLE"), (2, "LTYPE"), (70, 1),
         (0, "LTYPE"), (2, "CONTINUOUS"), (70, 0), (3, "Solid line"),
         (72, 65), (73, 0), (40, 0), (0, "ENDTAB"),
         (0, "TABLE"), (2, "LAYER"), (70, len(layers)))
    for label, color in layers.items():
        emit((0, "LAYER"), (2, label), (70, 0), (62, color), (6, "CONTINUOUS"))
    emit((0, "ENDTAB"), (0, "ENDSEC"), (0, "SECTION"), (2, "BLOCKS"), (0, "ENDSEC"),
         (0, "SECTION"), (2, "ENTITIES"), (999, "REFERENCE ONLY - UNITS MM"))
    emit((0, "POLYLINE"), (8, "PROFILE"), (66, 1), (10, 0), (20, 0), (30, 0), (70, 1))
    for x, y in outline:
        emit((0, "VERTEX"), (8, "PROFILE"), (10, x), (20, y), (30, 0))
    emit((0, "SEQEND"), (8, "PROFILE"))
    for hole in holes:
        layer = {"B": "BORE", "M": "MOUNT", "R": "RELIEF"}[hole.id[0]]
        rings = [(layer, hole.diameter_mm)]
        if layer == "BORE":
            rings.append(("PAD", d.pad_diameter))
        for label, diameter in rings:
            emit((0, "CIRCLE"), (8, label), (10, hole.x_mm), (20, hole.y_mm),
                 (30, 0), (40, diameter/2))
    emit((0, "ENDSEC"), (0, "EOF"))
    return "\r\n".join(tokens) + "\r\n"


INK = "#162e43"
TEAL = "#006963"
BLUE = "#185991"
LIGHT = "#bfd0d9"
SLATE = "#476273"
WHITE = "#ffffff"


def format_volume(value):
    if value < 0.001 or value >= 1e10:
        return f"{value:.5e} mm³"
    return f"{value:,.3f} mm³"


def make_svg(d, outline, holes, summary):
    svg = Element("svg", xmlns="http://www.w3.org/2000/svg", width="420mm", height="297mm",
                  viewBox="0 0 1680 1188", role="img")
    SubElement(svg, "title").text = "双轴承座 · 俯视与 A–A 剖视参考图"
    SubElement(svg, "desc").text = "第三角投影，尺寸单位毫米。材料与公差未定，禁止据此加工。"
    defs = SubElement(svg, "defs")
    hatch = SubElement(defs, "pattern", id="hatch", patternUnits="userSpaceOnUse",
                       width="12", height="12")
    SubElement(hatch, "path", d="M-1,1 L1,-1 M0,12 L12,0 M11,13 L13,11",
               stroke="#7899ac", **{"stroke-width": "1.35"})
    g = SubElement(svg, "g", **{"font-family": "Arial,Microsoft YaHei,SimHei,sans-serif"})

    def text(x, y, label, size=19, color=INK, anchor="start", bold=False, vertical=False):
        t = SubElement(g, "text", x=n(x), y=n(y), fill=color, **{
            "font-size": n(size), "font-weight": "700" if bold else "400", "text-anchor": anchor})
        if vertical:
            t.set("transform", f"rotate(-90 {n(x)} {n(y)})")
        t.text = label

    def box(x, y, width, height, fill):
        SubElement(g, "rect", x=n(x), y=n(y), width=n(width), height=n(height), fill=fill)

    def line(x1, y1, x2, y2, color=LIGHT, weight=1.5, dash=None):
        item = SubElement(g, "line", x1=n(x1), y1=n(y1), x2=n(x2), y2=n(y2), stroke=color,
                          **{"stroke-width": n(weight)})
        if dash:
            item.set("stroke-dasharray", dash)

    def poly(points, fill, stroke=INK, weight=3):
        data = " ".join(f"{n(x)},{n(y)}" for x, y in points)
        SubElement(g, "polygon", points=data, fill=fill, stroke=stroke, **{"stroke-width": n(weight)})

    def circle(x, y, r, stroke=INK, weight=2.7, fill=WHITE):
        SubElement(g, "circle", cx=n(x), cy=n(y), r=n(r), fill=fill, stroke=stroke,
                   **{"stroke-width": n(weight)})

    def arrow(x, y, dx, dy, color=BLUE):
        # Tip and two base corners. Unit vector points towards the measured end.
        poly([(x, y), (x-13*dx+3.3*dy, y-13*dy-3.3*dx),
              (x-13*dx-3.3*dy, y-13*dy+3.3*dx)], color, color, 0.7)

    def hd(x1, x2, y0, y, value, prefix=""):
        sign = 1 if y > y0 else -1
        for x in (x1, x2):
            line(x, y0+sign*4, x, y+sign*8, BLUE, 1.2)
        wide = x2 - x1 >= 45
        margin = 0 if wide else 27
        line(x1-margin, y, x2+margin, y, BLUE)
        a = 1 if wide else -1
        arrow(x1, y, -a, 0)
        arrow(x2, y, a, 0)
        text((x1+x2)/2, y-8, prefix+n(value), 20, BLUE, "middle", True)

    def vd(y1, y2, x0, x, value):
        sign = 1 if x > x0 else -1
        for y in (y1, y2):
            line(x0+sign*4, y, x+sign*8, y, BLUE, 1.2)
        wide = y2-y1 >= 45
        margin = 0 if wide else 27
        line(x, y1-margin, x, y2+margin, BLUE)
        a = 1 if wide else -1
        arrow(x, y1, 0, -a)
        arrow(x, y2, 0, a)
        text(x-9, (y1+y2)/2+1, n(value), 20, BLUE, "middle", True, True)

    box(0, 0, 1680, 1188, WHITE)
    SubElement(g, "rect", x="24", y="24", width="1632", height="1140", fill="none",
               stroke=INK, **{"stroke-width":"2"})
    box(25, 25, 1630, 74, INK)
    text(52, 74, "双轴承座", 32, WHITE, bold=True)
    text(222, 73, "双凸台底板    /    尺寸与孔位", 21, "#bedde0")
    text(1628, 72, "MechRunbook     /     CARRIER     01", 21, WHITE, "end", True)
    line(1114, 99, 1114, 1164, INK, 2)
    line(24, 849, 1114, 849, LIGHT)
    text(52, 151, "俯视图", 21, TEAL, bold=True)
    text(52, 888, "A–A   剖视图", 21, TEAL, bold=True)

    # Third angle. Top view shares the x scale and origin with the section below.
    scale = min(808/d.width, 530/d.height, 147/(d.thickness+d.pad_rise))
    smallest = min(d.chamfer, d.bore_diameter, d.relief_diameter, d.mount_diameter,
                   d.thickness, d.pad_rise, summary["minimum_clearance_mm"])
    if smallest*scale < 4:
        text(1082, 883, "细部过小，请核对孔表与数值。", 16, "#8d4124", "end", True)
    cx, cy = 575, 485
    X = lambda x: cx+x*scale
    Y = lambda y: cy-y*scale
    left, right = X(-d.width/2), X(d.width/2)
    top, bottom = Y(d.height/2), Y(-d.height/2)
    span = d.bearing_pitch/2
    pad, bore = d.pad_diameter/2, d.bore_diameter/2
    mx, my = d.mount_pitch_x/2, d.mount_pitch_y/2
    poly([(X(x), Y(y)) for x,y in outline], "#f4f8fa")
    for h in holes:
        if h.id[0] == "B":
            circle(X(h.x_mm), cy, pad*scale, TEAL, 3, "#d6ede9")
        circle(X(h.x_mm), Y(h.y_mm), h.diameter_mm*scale/2)
    axis = "20 5 3 5"
    line(cx, top-14, cx, bottom+14, SLATE, 1.3, axis)
    line(left-22, cy, right+22, cy, SLATE, 1.3, axis)
    for h in holes:
        x, y = X(h.x_mm), Y(h.y_mm)
        r = scale*(pad if h.id[0]=="B" else h.diameter_mm/2) + 9
        if h.id[0] != "R":
            line(x, y-r, x, y+r, SLATE, 1.2, axis)
        if h.id[0] != "B":
            line(x-r, y, x+r, y, SLATE, 1.2, axis)
    for x in (left-36, right+36):
        line(x, cy+27, x, cy, INK, 2.6)
        arrow(x, cy, 0, -1, INK)
        text(x, cy-11, "A", 18, INK, "middle", True)
    hd(left, right, top+d.chamfer*scale, 145, d.width)
    hd(X(-mx), X(mx), Y(my), 189, d.mount_pitch_x)
    hd(X(-span), X(span), cy+pad*scale, 814, d.bearing_pitch)
    vd(top, bottom, left+d.chamfer*scale, 87, d.height)
    vd(Y(my), Y(-my), X(mx), 1061, d.mount_pitch_y)
    # Section in y=0. Pairwise clearance keeps the other holes outside the cut.
    z0 = 1000 + (d.thickness+d.pad_rise)*scale/2
    z1, z2 = z0-d.thickness*scale, z0-(d.thickness+d.pad_rise)*scale
    for sign in (-1, 1):
        wall = [(d.width/2, z0), (d.width/2,z1), (span+pad,z1),
                (span+pad,z2), (span+bore,z2), (span+bore,z0)]
        poly([(X(x*sign), y) for x,y in wall], "url(#hatch)")
        x = X(sign*span)
        line(x, z2-17, x, z0+17, SLATE, 1.2, axis)
    mid = [(span-bore,z0), (span-bore,z2), (span-pad,z2), (span-pad,z1)]
    poly([(X(x),z) for x,z in mid] + [(X(-x),z) for x,z in reversed(mid)], "url(#hatch)")
    vd(z1, z0, left, 88, d.thickness)
    vd(z2, z0, right, 1061, d.thickness+d.pad_rise)
    line(X(span+pad)+4, z2, right+5, z2, BLUE, 1.2)
    hd(X(-span-pad), X(-span+pad), z2, 910, d.pad_diameter, "Ø")
    hd(X(span-bore), X(span+bore), z0, 1125, d.bore_diameter, "Ø")
    text(51, 1135, "单位  mm     /     第三角投影", 17, SLATE)

    # Reference data. These labels are usable without color or external fonts.
    def heading(y, title):
        box(1115, y, 540, 46, "#e4eff1")
        text(1141, y+31, title, 20, TEAL, bold=True)

    def fields(y, label, value):
        text(1141, y, label, 18, SLATE)
        text(1628, y, value, 19, INK, "end", True)

    heading(99, "01     外形与凸台")
    fields(181, "底板长 × 宽", f"{n(d.width)} × {n(d.height)}")
    fields(219, "底板厚度", n(d.thickness))
    fields(257, "等边倒角", f"4 × C{n(d.chamfer)}   /   45°")
    fields(295, "同心凸台", f"2 × Ø{n(d.pad_diameter)}    高 {n(d.pad_rise)}")
    fields(333, "两轴中心距", n(d.bearing_pitch))
    heading(356, "02     孔位表    /    均为通孔")
    for x, label in ((1141, "孔组"), (1304, "孔径"), (1440, "X"), (1550, "Y")):
        text(x, 439, label, 17, SLATE)
    for row, (group, dia, x, y) in enumerate([
            ("轴孔 × 2", d.bore_diameter, "±"+n(span), "0"),
            ("安装孔 × 4", d.mount_diameter, "±"+n(mx), "±"+n(my)),
            ("减重孔 × 2", d.relief_diameter, "0", "±"+n(d.relief_pitch/2))]):
        base = 484+row*50
        line(1140, base-32, 1628, base-32)
        for left_x, label in ((1141,group), (1304,"Ø"+n(dia)), (1440,x), (1550,y)):
            text(left_x, base, label, 17, INK, bold=True)
    text(1141, 635, "俯视图中心为原点，X 向右，Y 向上。", 17, SLATE)
    text(1141, 667, "安装孔取 X 与 Y 正负号的四种组合。", 17, SLATE)
    heading(695, "03     名义几何核算")
    fields(780, "理论体积", format_volume(summary["theoretical_volume_mm3"]))
    fields(823, "最小留边要求", n(d.min_web)+" mm")
    fields(866, "计算最小净距", f"{summary['minimum_clearance_mm']:.3f} mm")
    line(1114, 894, 1656, 894, INK, 2)
    text(1141, 938, "双轴承座    /    参考图", 25, INK, bold=True)
    text(1141, 980, "材料及尺寸公差未定，禁止据此加工。", 19, "#8d4124", bold=True)
    text(1141, 1016, "按标注尺寸读取，勿按屏幕比例量取。", 17, SLATE)
    line(1114, 1047, 1656, 1047, INK, 1.5)
    for x, name, value in ((1140, "图幅", "A3"), (1280,"单位","mm"), (1410,"投影","第三角"), (1558,"图页","1 / 1")):
        text(x, 1086, name, 17, SLATE)
        text(x, 1128, value, 21, INK, bold=True)
    return tostring(svg, encoding="unicode") + "\n"
