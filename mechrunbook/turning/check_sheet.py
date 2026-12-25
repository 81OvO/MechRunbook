"""Cross-check generated annotations and profiles before accepting a delivery."""
from math import dist
from xml.etree import ElementTree

from ..solid.spec import require


def _meridian(dxf):
    # Only the generated ASCII subset is supported. Never parse external DXF files.
    lines = dxf.splitlines()
    groups = list(zip(lines[::2], lines[1::2], strict=True))
    start = groups.index(("0", "LWPOLYLINE")) + 1
    end = next(i for i in range(start, len(groups)) if groups[i][0] == "0")
    items = groups[start:end]
    require(("8", "MERIDIAN") in items and ("70", "1") in items, "DXF missing closed MERIDIAN")
    points = [[float(v) for k, v in items if k == code] for code in ("10", "20")]
    return [list(xr) for xr in zip(*points, strict=True)]


def _section(groups, expected):
    section, end = groups["section-xx"], groups["right-view"]
    scale = float(section.get("data-scale"))
    require(scale > 0 and float(end.get("data-scale")) == scale, "inconsistent SVG scale")
    x0, y0 = float(section.get("data-x0")), float(section.get("data-axis-y"))
    top = [(x0+x*scale, y0-r*scale) for x, r in expected]
    mirror = [(x, 2*y0-y) for x, y in top]
    outlines = [top, mirror] if expected[-1][1] else [top[:-2]+mirror[:-2][::-1]]
    polys = section.findall("{*}polygon")
    require(len(polys) == len(outlines), "wrong SVG section count")
    for poly, outline in zip(polys, outlines, strict=True):
        xy = [tuple(map(float, s.split(","))) for s in poly.get("points").split()]
        require(len(xy) == len(outline) and all(dist(a, b) < 1e-6 for a, b in zip(xy, outline, strict=True)),
                "SVG section differs from STEP meridian")
    circles = sorted(float(node.get("r")) for node in end.findall("{*}circle"))
    radii = sorted({r*scale for x, r in expected if r})
    require(len(circles) == len(radii) and all(abs(a-b) < 1e-6 for a, b in zip(circles, radii, strict=True)),
            "SVG end-view radii differ from STEP")
    return scale


def check(part, report, svg, dxf):
    """Compare drawn numeric marks and scaled vectors against the checked meridian."""
    require(_meridian(dxf) == report["profile"], "DXF meridian differs from STEP")
    root = ElementTree.fromstring(svg)
    groups = {e.get("id"):e for e in root.iter() if e.get("id")}
    scale = _section(groups, report["profile"])
    dims = part["dimensions"]
    require({k[4:] for k in groups if k.startswith("dim-")} == dims.keys(),
            "SVG dimension coverage mismatch")
    for key, size in dims.items():
        group = groups["dim-"+key]
        diameter = report["dimensions"][key]["role"] in ("od", "id_mm")
        shown = [e.text for e in group.findall("./{*}g/{*}text")][:3]
        require(len(shown) == 3 and shown[0].startswith("Ø") == diameter,
                f"missing SVG size label {key}")
        shown[0] = shown[0].removeprefix("Ø")
        for field, text in zip(("nominal_mm", "upper_mm", "lower_mm"), shown, strict=True):
            require(float(text) == size[field] == float(group.get("data-"+field.replace("_", "-"))),
                    f"incorrect SVG mark {key}.{field}")

    bore = part["segments"][0]["id_mm"] is not None
    c = groups["dim-"+part["chamfer"]]
    require(int(c.get("data-count")) == (4 if bore else 2)
            and float(c.get("data-angle-tol-deg")) == part["angle_tol_deg"], "SVG chamfer mismatch")
    require(groups["datum-a"].get("data-feature") == part["datum_axis"]
            and groups["datum-b"].get("data-face") == part["datum_face"], "SVG datum mismatch")
    for name in ("perpendicularity", "parallelism", "total-runout"):
        key = "runout" if name == "total-runout" else name
        limit = part[key+"_mm"]
        if limit is not None:
            control = groups["control-"+name]
            require(float(control.get("data-tolerance-mm")) == limit, "SVG control mismatch")
    for s in part["segments"]:
        mark = groups["segment-"+s["id"]]
        values = [e.text for e in mark.findall("{*}text")]
        require(values[:3] == [s["id"], s["length"], s["od"]]
                and (not bore or (values[4] == s["id_mm"] and float(values[5]) == dims[s["id_mm"]]["ra_um"]))
                and float(values[3]) == dims[s["od"]]["ra_um"] and float(values[6]) == dims[s["length"]]["ra_um"],
                "SVG station or roughness mismatch")
    title = [e.text for e in groups["title-block"].findall("{*}text")]
    require(all(part[key] in title for key in ("id", "revision", "material", "condition", "process")),
            "incomplete SVG title block")
    return dict(dimensions=sorted(dims), section_scale=scale, dxf_meridian_checked=True,
                svg_section_checked=True, end_radii_checked=True, visual_inspection="NOT_PERFORMED")
