"""A3 review sheets. Geometry and annotation targets share the same projection.

Orthographic views share their horizontal axis. Thin sections or tight spaces
are expanded for legibility. Nominal dimensions always come from the model,
never from a measurement of the plotted outline.
"""
from math import hypot
from xml.etree.ElementTree import Element, SubElement, tostring

INK = "#152f43"
MUTED = "#435c70"
DIM = "#08655f"
MARK = "#964412"
RULE = "#a2b5bc"
LIGHT = "#eef4f6"
WHITE = "#ffffff"


def _n(value):
    """Model coordinates can have a fourth decimal at rib half-thickness."""
    return f"{value:.4f}".rstrip("0").rstrip(".") if value else "0"


def _group(parent, key, **fields):
    return SubElement(parent, "g", {"id": key, **{
        "data-" + k.replace("_", "-"): str(v) for k, v in fields.items()
    }})


def _text(parent, x, y, value, size=18, color=INK, anchor="start", bold=False):
    SubElement(parent, "text", x=_n(x), y=_n(y), fill=color, **{
        "font-size": str(size), "text-anchor": anchor, "font-weight": "bold" if bold else "normal"
    }).text = str(value)


def _box(parent, x, y, w, h, fill=LIGHT, stroke=INK, weight=3, **attrs):
    return SubElement(parent, "rect", x=_n(x), y=_n(y), width=_n(w), height=_n(h),
                      fill=fill, stroke=stroke, **{"stroke-width": str(weight)}, **attrs)


def _line(parent, a, b, color=RULE, weight=1.5, dashed=False):
    attrs = {"stroke-dasharray": "25 5 5 5"} if dashed else {}
    SubElement(parent, "line", x1=_n(a[0]), y1=_n(a[1]), x2=_n(b[0]), y2=_n(b[1]),
               stroke=color, **{"stroke-width": str(weight)}, **attrs)


def _poly(parent, pts, fill, color=INK, weight=2):
    SubElement(parent, "polygon", points=" ".join(f"{_n(x)},{_n(y)}" for x, y in pts),
               stroke=color, fill=fill, **{"stroke-width": str(weight)})


def _tip(parent, point, tail, color):
    """Filled arrow touching the indicated edge."""
    x, y = point
    dx, dy = tail[0] - x, tail[1] - y
    length = hypot(dx, dy)
    u, v = dx / length, dy / length
    _poly(parent, [point, (x + 15*u + 3*v, y + 15*v - 3*u),
                   (x + 15*u - 3*v, y + 15*v + 3*u)], color, color, 1)


def _dimension(parent, key, origin, span, gap, value, *, vertical=False, limits=None):
    """Local x runs along the dimension. Its extension lines reach +y."""
    g = _group(parent, key, mm=_n(value))
    x, y = origin
    g.set("transform", f"translate({_n(x)} {_n(y)})" + (" rotate(-90)" if vertical else ""))
    for end in (0, span):
        _line(g, (end, gap - 6), (end, -12), DIM)
        _tip(g, (end, 0), (span - end, 0), DIM)
    _line(g, (0, 0), (span, 0), DIM)
    mid = span / 2
    if limits is None:
        _text(g, mid, -11, _n(value), 22, DIM, "middle", True)
    else:
        low, high = limits
        _text(g, mid - 6, -15, _n(value), 26, DIM, "end", True)
        for pos, dev in ((-30, high), (-8, low)):
            sign = "+" if dev > 0 else ""
            _text(g, mid + 3, pos, sign + _n(dev), 18, DIM, bold=True)


def _heading(parent, y, label, x=70):
    _line(parent, (x, y - 6), (x + 20, y - 6), DIM, 4)
    _text(parent, x + 32, y, label, 18, DIM, bold=True)


def _sheet(spec, result, index):
    title, kind = (("焊接装配图", "Weld assembly"), ("底板加工图", "Base plate"),
                   ("横板加工图", "Transverse rib"))[index]
    code = result["bom"][index - 1]["part"] if index else result["assembly"]
    root = Element("svg", xmlns="http://www.w3.org/2000/svg", width="420mm", height="297mm",
                   viewBox="0 0 1680 1188", role="img",
                   **{"font-family": "Arial, Microsoft YaHei, Noto Sans CJK SC, sans-serif",
                      "stroke-linejoin": "round", "data-drawing": code,
                      "data-revision": spec["revision"]})
    SubElement(root, "title").text = f'{code} · {spec["revision"]} · {kind} / {title}'
    SubElement(root, "desc").text = (
        "Review only. Schematic third-angle views. Use written dimensions in mm. "
        "Thin features and tight spaces may be enlarged. 未指定通用公差，仅供评审，禁止量图。"
    )
    _box(root, 0, 0, 1680, 1188, WHITE, "none")
    _box(root, 40, 40, 1600, 1108, WHITE, INK, 3)
    _line(root, (40, 142), (1640, 142), INK, 2)
    _line(root, (1120, 142), (1120, 1022), INK, 2)
    _line(root, (40, 1022), (1640, 1022), INK, 2)
    _text(root, 70, 81, "MECHRUNBOOK    /    " + ("MACHINING" if index else "FABRICATION"),
          16, DIM, bold=True)
    _text(root, 70, 119, f"{title}    {kind}", 29, bold=True)
    _text(root, 1090, 84, "第三角法  /  THIRD ANGLE  ·  mm  ·  A3", 18, INK, "end", True)
    _text(root, 1090, 117, "示意图，禁止量图  /  NTS · Do not scale", 17, MUTED, "end")
    _text(root, 1152, 85, "仅供评审    REVIEW ONLY", 22, MARK, bold=True)
    _text(root, 1152, 117, "未经制造放行  /  Not released for production", 17, MARK)
    for x in (425, 570, 925, 1120):
        _line(root, (x, 1022), (x, 1148), INK, 2)
    refs = [
        (70, "图号   DRAWING", code),
        (452, "版次   REV", spec["revision"]),
        (597, "材料   MATERIAL", spec["material"]),
        (952, "数量   QTY / SET", result["bom"][index - 1]["qty"] if index else 1),
        (1152, "所属装配   ASSEMBLY" if index else "项目编号   PROJECT",
         (result["assembly"] or "独立零件  /  Standalone") if index else spec["drawing"])
    ]
    for x, key, value in refs:
        _text(root, x, 1067, key, 16, MUTED, bold=True)
        _text(root, x, 1116, value, 24, bold=True)
    return root


def _axon(parent, w, d, h):
    """Oblique orientation sketch using the same axes as the two views."""
    g = _group(parent, "orientation")
    k = min(390 / (w + .65*d), 200 / (.32*(w+d) + h))
    w, d, h = w * k, d * k, h * k
    x, y = 1380 - (w + .65*d)/2, 327 - (.32*(w-d) + h)/2
    a, b = (x, y), (x+w, y+.32*w)
    c, e = (x+w+.65*d, y+.32*(w-d)), (x+.65*d, y-.32*d)
    low = [(u, v+h) for u, v in (a, b, c)]
    _poly(g, (a, b, c, e), LIGHT)
    _poly(g, (a, b, low[1], low[0]), "#d5e3e8")
    _poly(g, (b, c, low[2], low[1]), "#aec6d0")


def _finish(parent, x, y, ra):
    g = _group(parent, "surface-finish", face="-Z", ra_max_um=_n(ra))
    point, elbow = (x, y), (x + 60, y + 80)
    _tip(g, point, elbow, MARK)
    _line(g, point, elbow, MARK, 2)
    x, y = elbow
    _line(g, elbow, (x + 262, y), MARK, 2)
    _line(g, (x + 18, y - 21), (x + 30, y), MARK, 3)
    _line(g, (x + 30, y), (x + 55, y - 44), MARK, 3)
    _line(g, (x + 55, y - 44), (x + 262, y - 44), MARK, 2)
    _text(g, x + 66, y - 14, f"Ra {_n(ra)} µm max", 21, MARK, bold=True)


def _part(spec, result, index):
    root = _sheet(spec, result, index)
    row = result["bom"][index - 1]
    base = index == 1
    w, d = (row["x_mm"], row["y_mm"]) if base else (row["y_mm"], row["x_mm"])
    h = row["z_mm"]
    scale = min(792/w, 458/(d+h))
    width = max(420, w*scale)
    depth, height = (max(36, min(422, v*scale)) for v in (d, h))
    spare = 458 - depth - height
    x, top = 580 - width/2, 316 + spare/4
    front = top + depth + 130 + spare/3
    right = x + width
    _heading(root, 192, "俯视图   TOP     /     +Z")
    _heading(root, top + depth + 65, "主视图   FRONT     /     " + ("−Y" if base else "+X"))
    _box(root, x, top, width, depth, id="plan")
    _box(root, x, front, width, height, id="front")
    limits = (spec["lower_mm"], spec["upper_mm"]) if base else None
    _dimension(root, "dim-x" if base else "dim-y", (x, top-66), width, 66, w, limits=limits)
    for key, y, size, value in (("dim-y" if base else "dim-x", top, depth, d),
                                 ("dim-z", front, height, h)):
        _dimension(root, key, (x-62, y+size), size, 62, value, vertical=True)
    if base:
        _finish(root, 521, front + height, spec["ra_um"])
    _heading(root, 192, "方向示意   ORIENTATION", 1152)
    _axon(root, width, depth, height)
    _text(root, 1380, 475, "主视方向  /  Front axes     " +
          ("→ +X      ↑ +Z" if base else "→ +Y      ↑ +Z"), 18, MUTED, "middle")
    _line(root, (1120, 510), (1640, 510))
    _heading(root, 557, "公称尺寸   NOMINAL SIZES", 1152)
    for i, axis in enumerate("xyz"):
        y = 605 + i*41
        _text(root, 1152, y, axis.upper(), 20, DIM, bold=True)
        _text(root, 1210, y, (("长度  Length", "宽度  Width", "厚度  Thickness") if base else
                              ("厚度  Thickness", "宽度  Width", "高度  Height"))[i])
        _text(root, 1608, y, _n(row[axis+"_mm"]), 21, INK, "end", True)
    _line(root, (1120, 715), (1640, 715))
    _heading(root, 764, "成品检查   FINAL CHECKS" if base else "装配要求   FIT-UP", 1152)
    if base:
        notes = [
            f'长度范围  /  X    {_n(result["length_min_mm"])} – {_n(result["length_max_mm"])} mm',
            f'底面  /  −Z    Ra {_n(spec["ra_um"])} µm max',
        ]
    else:
        notes = ["沿宽度两端齐平  /  Both Y ends flush", "定位与焊接详见装配图  /  See assembly"]
    for y, note in zip((819, 864), notes):
        _text(root, 1152, y, note, 19, MARK)
    _line(root, (1120, 905), (1640, 905))
    _text(root, 1152, 954, "未指定通用公差，制造前须补充。", 18)
    _text(root, 1152, 987, "Define general tolerances before manufacture.", 17, MUTED)
    return root


def _balloon(parent, instance, target, direction):
    g = _group(parent, "balloon-" + instance["id"], part=instance["part"], item=instance["item"])
    x, y = target[0] + 55*direction, target[1] + 68
    _line(g, target, (x, y), DIM, 2)
    SubElement(g, "circle", cx=_n(target[0]), cy=_n(target[1]), r="4", fill=DIM)
    SubElement(g, "circle", cx=_n(x), cy=_n(y), r="20", fill=WHITE,
               stroke=DIM, **{"stroke-width": "2.5"})
    _text(g, x, y+7, instance["item"], 21, DIM, "middle", True)
    _text(g, x+30, y+6, instance["id"], 17, MUTED, bold=True)


def _joint(parent, result):
    """Enlarge a single T joint and key its two fillets to the run table."""
    welds = result["welds"]
    leg, length = _n(welds[0]["leg_mm"]), _n(welds[0]["length_mm"])
    g = _group(parent, "joint", leg_mm=leg, length_mm=length, sides="both")
    _heading(g, 192, "双面连续角焊   BOTH SIDES", 1152)
    _text(g, 1152, 230, "R1 + R2    /    等焊脚   Equal legs", 18, MUTED)
    _box(g, 1160, 409, 440, 40)
    _box(g, 1468, 270, 52, 139, "#cbdde3")
    for x, sign in ((1468, -1), (1520, 1)):
        _poly(g, [(x, 409), (x, 377), (x+32*sign, 409)], "#edc39e", MARK)
    arrow, elbow = (1452, 393), (1397, 322)
    _line(g, arrow, elbow, MARK, 2.5)
    _tip(g, arrow, elbow, MARK)
    _line(g, elbow, (1152, 322), MARK, 2.5)
    for sign in (-1, 1):
        _poly(g, [(1256, 322), (1256, 322+sign*32), (1288, 322)], "none", MARK, 2.5)
        _text(g, 1246, 329+sign*21, "z" + leg, 20, MARK, "end", True)
        _text(g, 1300, 329+sign*21, length, 20, MARK, bold=True)
    _text(g, 1152, 491, "沿全宽连续  /  Full width, Y = 0 to " + length, 18)
    _line(g, (1120, 525), (1640, 525))
    _heading(g, 574, "焊缝位置   NOMINAL ROOTS", 1152)
    _text(g, 1152, 614, "X 自左端起  /  X from left end", 17, MUTED)
    for x, label in zip((1152, 1260, 1365, 1483), ("ID", "RIB", "SIDE", "X   (mm)")):
        _text(g, x, 661, label, 16, MUTED, bold=True)
    for i, run in enumerate(welds):
        y = 701 + 40*i
        _line(g, (1152, y-27), (1608, y-27), RULE, 1)
        for x, label in zip((1152, 1260, 1365, 1483),
                            (run["id"], run["rib"], run["side"], _n(run["x_mm"]))):
            _text(g, x, y, label, 19, MARK if x == 1152 else INK, bold=x == 1152)
    _line(g, (1152, 834), (1608, 834), RULE, 1)
    _text(g, 1152, 878, "总焊长  /  Total     " + _n(result["weld_total_mm"]) + " mm",
          20, MARK, bold=True)
    _line(g, (1120, 909), (1640, 909))
    _text(g, 1152, 953, "待定焊接工艺、收缩补偿和通用公差。", 18)
    _text(g, 1152, 985, "WPS, shrinkage and general tolerances open.", 17, MUTED)


def _table(parent, rows):
    _line(parent, (40, 858), (1120, 858), INK, 2)
    columns = (70, 168, 428, 517, 746, 1025)
    labels = ("序号  NO.", "图号  PART", "NAME", "材料  MATERIAL", "尺寸  X × Y × Z", "QTY")
    for x, label in zip(columns, labels):
        _text(parent, x, 895, label, 16, MUTED, bold=True)
    for i, row in enumerate(rows):
        g = _group(parent, "bom-" + str(row["item"]), part=row["part"], qty=row["qty"])
        y = 945 + 52*i
        _line(g, (40, y-34), (1120, y-34), RULE, 1)
        dims = " × ".join(_n(row[k+"_mm"]) for k in "xyz")
        fields = (row["item"], row["part"], row["name"], row["material"], dims, row["qty"])
        for x, value in zip(columns, fields):
            _text(g, x, y, value, 17, DIM if x == 70 else INK, bold=x in (70, 1025))


def _assembly(spec, result):
    root = _sheet(spec, result, 0)
    base, *instances = result["instances"]
    ribs = spec["ribs"]
    # Keep side clearances for the four leaders, even at extreme aspect ratios.
    left, right, middle = 184, 976, 580
    scale = (right - left)/spec["length_mm"]
    width = min(120, max(24, ribs["thickness_mm"]*scale))
    outside = min(290-width, max(120, instances[0]["x_mm"]*scale))
    starts = (left+outside, right-outside-width)
    depth = min(178, max(86, spec["width_mm"]*scale*.60))
    height = min(144, max(82, ribs["height_mm"]*scale))
    base_height = min(55, max(24, spec["thickness_mm"]*scale))
    y = 381 - depth/2
    _heading(root, 192, "俯视图   TOP     /     +Z")
    _text(root, 1090, 192, "端距至中心面   /   End to centre plane", 18, MUTED, "end")
    _box(root, left, y, right-left, depth, id="plan-B1")
    _box(root, left, 776, right-left, base_height, id="front-B1")
    _balloon(root, base, (middle, y+depth-19), 0)
    for inst, x, direction in zip(instances, starts, (-1, 1), strict=True):
        c = x + width/2
        start = left if direction < 0 else c
        end = c if direction < 0 else right
        key = inst["id"]
        _box(root, x, y, width, depth, "#cbdde3", id="plan-"+key)
        _box(root, x, 776-height, width, height, "#cbdde3", id="front-"+key)
        _line(root, (c, y-17), (c, y+depth+14), MUTED, 1.5, True)
        _dimension(root, "offset-"+key, (start, 247), end-start, y-247, ribs["offset_mm"])
        _balloon(root, inst, (c, y+depth-19), direction)
    _heading(root, 605, "主视图   FRONT     /     −Y")
    _text(root, 1090, 605, "两端齐平   /   Y faces flush", 18, MUTED, "end")
    edges = [p for x in starts for p in (x, x+width)]
    for run, x in zip(result["welds"], edges, strict=True):
        sign = -1 if run["side"] == "-X" else 1
        g = _group(root, run["id"], rib=run["rib"], side=run["side"], x_mm=_n(run["x_mm"]))
        _poly(g, [(x, 776), (x+sign*17, 776), (x, 759)], "#edc39e", MARK)
        anchor, elbow = (x+sign*8.5, 767.5), (x+sign*44, 724)
        _line(g, anchor, elbow, MARK, 2)
        _tip(g, anchor, elbow, MARK)
        _line(g, elbow, (x+sign*92, 724), MARK, 2)
        _text(g, x+sign*68, 714, run["id"], 19, MARK, "middle", True)
    _table(root, result["bom"])
    _joint(root, result)
    return root


def render(spec, result) -> dict[str, str]:
    """Render a normalized request and its computed result as self-contained SVG."""
    sheets = {"base.svg": _part(spec, result, 1)}
    if spec["ribs"]:
        sheets["rib.svg"] = _part(spec, result, 2)
        sheets["assembly.svg"] = _assembly(spec, result)
    return {name: tostring(sheet, encoding="unicode") + "\n" for name, sheet in sheets.items()}

