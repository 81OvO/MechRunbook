"""A3 third-angle review sheet with orthographic dimensions in model mm."""
from xml.etree.ElementTree import Element, SubElement, tostring


def _number(n):
    return f"{n:.6g}" if abs(n) >= 1e-7 else "0"


def _ratio(n):
    return f"{n:g} : 1" if n >= 1 else f"1 : {1/n:g}"


def sheet(req, views, measured):
    svg = Element("svg", xmlns="http://www.w3.org/2000/svg", width="420mm",
                  height="297mm", viewBox="0 0 420 297")
    SubElement(svg, "title").text = f'{req["number"]} / {req["title"]} / Review only'
    ink, blue, grey, faint = "#162e42", "#056b76", "#4e6676", "#b8c9cf"

    def text(x, y, value, size=3.3, color=ink, bold=False, anchor="start", parent=svg):
        item = SubElement(parent, "text", x=str(x), y=str(y), fill=color)
        item.set("text-anchor", anchor)
        item.set("font-size", str(size))
        item.set("font-family", "Consolas,DejaVu Sans Mono,Microsoft YaHei,monospace")
        if bold:
            item.set("font-weight", "bold")
        item.text = str(value)

    def path(d, color=ink, width=0.3, dash=None, parent=svg):
        item = SubElement(parent, "path", d=d, fill="none", stroke=color)
        item.set("stroke-width", str(width))
        item.set("stroke-linejoin", "round")
        if dash:
            item.set("stroke-dasharray", dash)

    def dimension(cx, cy, span, label, vertical):
        # Tick marks keep both endpoints unambiguous even on thin parts.
        group = SubElement(svg, "g", transform=f"translate({cx} {cy}) rotate({-90 if vertical else 0})")
        h = span/2
        path(f"M{-h} 0H{h}", blue, 0.24, parent=group)
        for k in (-h, h):
            witness = "-1.7V8" if vertical else "-8V1.7"
            path(f"M{k} {witness} M{k-1.1} 1.1l2.2 -2.2", blue, 0.25, parent=group)
        text(0, -2.1, label, 3.5, blue, True, "middle", group)

    SubElement(svg, "rect", width="420", height="297", fill="#ffffff")
    path("M7 7H413V290H7Z M7 29H413 M7 264H413 M310 29V264", ink, 0.48)
    path("M160 29V264 M7 148H310 M310 84H413 M310 200H413 M218 264V290 M310 264V290", faint, 0.25)
    text(14, 16, "MECHRUNBOOK   /   PART REVIEW", 3.1, blue, True)
    text(14, 24, req["title"], 5.7, ink, True)
    text(310, 16, "DRAWING", 3, grey)
    text(310, 24, req["number"], 4.8, ink, True)
    text(378, 16, "REV", 3, grey)
    text(378, 24, req["revision"], 4.8, ink, True)
    sizes, faces = measured["size_mm"], measured["cylinders"]
    for name, cx, cy, caption in (("top", 87, 88, "01   TOP   /   X Y"),
                                   ("front", 87, 209, "02   FRONT   /   X Z"),
                                   ("right", 235, 209, "03   RIGHT   /   Y Z"),
                                   ("iso", 235, 88, "04   ISOMETRIC")):
        paths, ((u0, u1), (v0, v1)), scale, axes = views[name]
        text(14 if cx == 87 else 166, 37 if cy == 88 else 156, caption, 3.1, grey, True)
        if name == "iso":
            text(304, 37, _ratio(scale), 3.1, grey, anchor="end")
        dx, dy = (u1-u0)*scale, (v1-v0)*scale

        def xy(u, v):
            return cx+(u-(u0+u1)/2)*scale, cy-(v-(v0+v1)/2)*scale

        for kind in ("hidden", "visible"):
            curves = paths[kind]
            if curves:
                segments = ["M"+" ".join("%.4f,%.4f" % xy(*p) for p in line) for line in curves]
                if kind == "hidden":
                    path(" ".join(segments), grey, 0.25, "2 1")
                else:
                    path(" ".join(segments), ink, 0.46)
        if name == "top":
            dimension(cx, cy+dy/2+10, dx, "X  "+_number(sizes[0]), False)
        if name in ("top", "front"):
            i = axes[1]
            dimension(cx-dx/2-10, cy, dy, "XYZ"[i]+"  "+_number(sizes[i]), True)
        if axes:
            for cyl in faces:
                if cyl["axis"] != "XYZ"[3-sum(axes)] or cyl["angle_span_deg"] < 359.999:
                    continue
                p = cyl["axis_endpoints_mm"][0]
                x, y = xy(p[axes[0]], p[axes[1]])
                h = min(4, cyl["diameter_mm"]*scale*0.3)
                path(f"M{x-h} {y}h{2*h} M{x} {y-h}v{2*h}", blue, 0.2)

    text(316, 39, "MEASURED EXTENTS   /   mm", 3.6, ink, True)
    for x, label in zip((316, 331, 358, 384), ("AXIS", "MIN", "MAX", "SIZE")):
        text(x, 48, label, 3, grey)
    for i, axis in enumerate("XYZ"):
        y = 57 + i*9
        text(316, y, axis, 3.5, blue, True)
        for x, val in zip((331, 358, 384), (measured["min_mm"][i], measured["max_mm"][i], sizes[i])):
            text(x, y, _number(val), 3.25, ink, x == 384)
    text(316, 94, "CYLINDRICAL FACES   /   mm", 3.6, ink, True)
    for x, label in zip((316, 331, 356, 371), ("SIDE", "DIA", "AXIS", "CENTER U / V")):
        text(x, 103, label, 3, grey)
    for i, face in enumerate(faces[:8]):
        y = 112+i*8
        axis, p = face["axis"], face["axis_endpoints_mm"][0]
        uv = " / ".join(_number(v) for a, v in zip("XYZ", p) if a != axis) if axis else "see JSON"
        side = "INT" if face["side"] == "internal" else "EXT"
        text(316, y, side+("*" if face["angle_span_deg"] < 359.999 else ""), 3.1, blue, True)
        text(331, y, _number(face["diameter_mm"]), 3.1)
        text(356, y, axis or "OBL", 3.1)
        text(371, y, uv if len(uv) <= 19 else "see JSON", 3)
    if not faces:
        text(316, 113, "No analytic cylinders", 3.2, grey)
    text(316, 179, f"{min(8, len(faces))} of {len(faces)} shown. Full data in result.json", 3, blue)
    text(316, 187, "Center axes follow XYZ, omitting face axis.", 3, grey)
    text(316, 194, "* Partial angular span. OBL = oblique.", 3, grey)
    text(316, 211, "SUPPLIED NOTES   /   UNVERIFIED", 3.5, ink, True)
    for i, note in enumerate(req.get("notes") or ["None"]):
        text(316, 222+8*i, note, 3.05, grey)
    text(14, 274, "THIRD ANGLE   /   A3   /   mm", 3.4, ink, True)
    text(14, 283, "Orthographic scale  "+_ratio(views["top"][2])+"   at 100% print", 3.4, grey)
    path("M126 273h14", ink, 0.46)
    text(144, 274, "Visible", 3.2)
    path("M126 282h14", grey, 0.25, "2 1")
    text(144, 283, "Hidden", 3.2)
    text(224, 274, "MODEL DIMENSIONS", 3.3, blue, True)
    text(224, 283, "Use values. Do not scale the sheet.", 3.25, grey)
    text(316, 274, "REVIEW ONLY", 4.1, "#934616", True)
    text(316, 283, "No manufacturing or safety approval.", 3.25, grey)
    return tostring(svg, encoding="unicode")+"\n"
