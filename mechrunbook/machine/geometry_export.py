"""First-pose mesh, dimensioned layout and parts list. No external renderer."""
import csv
from io import StringIO
from math import cos, sin, tau, sqrt, fsum

from .geometry import I, add, body, cross, dot, rotate, scale, sub

CYLINDER_SIDES = 64
COLORS = ("#187e87", "#356398", "#975023", "#4a6b51", "#704889", "#a13749")


def _mesh(solid):
    """Two counterclockwise rings, closed with outward-facing triangles."""
    x, y, z = solid.half
    if solid.cylinder:
        angles = (tau*i/CYLINDER_SIDES for i in range(CYLINDER_SIDES))
        rim = [(x*cos(t), y*sin(t)) for t in angles]
    else:
        rim = [(-x, -y), (x, -y), (x, y), (-x, y)]
    vs = [add(solid.center, rotate(solid.axes, (u, v, w)))
          for w in (-z, z) for u, v in rim]
    n = len(rim)
    faces = []
    for i in range(n):
        j = (i+1) % n
        faces.extend(((i, j, n+j), (i, n+j, n+i)))
    for i in range(1, n-1):
        faces.extend(((0, i+1, i), (n, n+i, n+i+1)))
    return vs, faces


def _obj(meshes):
    lines = ["# MechRunbook | units mm | first pose | display mesh"]
    first = 1
    for name, (vs, faces) in meshes.items():
        lines.append("o " + name)
        lines.extend("v " + " ".join(format(v, ".17g") for v in pt) for pt in vs)
        lines.extend(f"f {first+a} {first+b} {first+c}" for a, b, c in faces)
        first += len(vs)
    return ("\n".join(lines) + "\n").encode("ascii")


def _bom(spec, instances, unit):
    out = StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["part", "shape", "dimensions_mm", "material", "quantity",
                     "basis", "unit_kg", "total_kg", "instances"])
    for name in sorted(unit):
        p = spec["parts"][name]
        uses = [k for k in sorted(instances) if instances[k] == name]
        dims = (" x ".join(map(str, p["size_mm"])) if p["shape"] == "box"
                else f'D{2*p["radius_mm"]} x {p["height_mm"]}')
        basis = "declared" if "mass_kg" in p else "density"
        writer.writerow([name, p["shape"], dims, p["material"], len(uses), basis,
                         unit[name], unit[name]*len(uses), " ".join(uses)])
    return out.getvalue().encode("utf-8-sig")


def _hull(points):
    """Monotone-chain convex hull of a projected primitive."""
    def chain(seq):
        line = []
        for pt in seq:
            while len(line) >= 2:
                a, b = line[-2:]
                if (b[0]-a[0])*(pt[1]-a[1]) > (b[1]-a[1])*(pt[0]-a[0]):
                    break
                line.pop()
            line.append(pt)
        return line[:-1]

    pts = sorted(set(points))
    return chain(pts) + chain(reversed(pts))


def _range(solids, unit):
    return (min(dot(b.center, unit)-b.extent(unit) for b in solids.values()),
            max(dot(b.center, unit)+b.extent(unit) for b in solids.values()))


def _point(x, y):
    return f"{x:.3f},{y:.3f}"


def _layout(title, x, y, u, v, solids, meshes, inks, iso=False):
    """Orthographic views with analytic overall dimensions in millimetres."""
    x1, x2 = _range(solids, u)
    y1, y2 = _range(solids, v)
    w, h = x2-x1, y2-y1
    ratio = min(574/w, 246/h)
    depth = cross(u, v)
    cx, cy = 342, 190
    left, right = cx-w*ratio/2, cx+w*ratio/2
    top, bottom = cy-h*ratio/2, cy+h*ratio/2
    lines = [
        f'<g transform="translate({x},{y})">',
        '<rect width="740" height="404" stroke="#cedbdf" fill="#fff"/>',
        f'<text x="23" y="33" class="label">{title}</text>',
    ]
    ordered = sorted(solids, key=lambda k: dot(solids[k].center, depth))
    for k in ordered:
        vs, faces = meshes[k]
        pts = [(left+(dot(p, u)-x1)*ratio, bottom-(dot(p, v)-y1)*ratio) for p in vs]
        if iso:
            # Translucent faces keep internal structure visible. These are
            # inspection views, not hidden-line or section drawings.
            for a, b, c in faces:
                normal = cross(sub(vs[b], vs[a]), sub(vs[c], vs[a]))
                if dot(normal, depth) <= 0:
                    continue
                alpha = (.16 if normal[2] > 0 else .34) if normal[0] < 0 else .24
                tri = " ".join(_point(*pts[i]) for i in (a, b, c))
                lines.append(f'<polygon points="{tri}" fill="{inks[k]}" opacity="{alpha}"/>')
        poly = " ".join(_point(*p) for p in _hull(pts))
        opacity = 0 if iso else .12
        lines.append(f'<polygon points="{poly}" stroke="{inks[k]}" stroke-width="1.6" '
                     f'fill="{inks[k]}" fill-opacity="{opacity}"><title>{k}</title></polygon>')
    if not iso:
        lines.extend([
            f'<path class="extension" d="M{left} {bottom+7}V351 M{right} {bottom+7}V351 '
            f'M{right+7} {top}H659 M{right+7} {bottom}H659"/>',
            f'<path class="dim" d="M{left} 345H{right} M653 {top}V{bottom}"/>',
            f'<text x="{cx}" y="376" class="number">{w:.7g}</text>',
            f'<text transform="translate(683,{cy}) rotate(-90)" class="number">{h:.7g}</text>',
        ])
    else:
        lines.append('<text x="23" y="377" class="meta">Translucent envelopes / first sample</text>')
    lines.append("</g>")
    return "\n".join(lines)


def _svg(solids, meshes, instances, unit, status, t_s, omitted):
    code = {pid: COLORS[i % len(COLORS)] for i, pid in enumerate(sorted(unit))}
    inks = {k: code[pid] for k, pid in instances.items()}
    mass = fsum(unit[pid] for pid in instances.values())
    color = "#12674f" if status == "PASS" else "#ad342c"
    x, y, z = I
    return "\n".join([
        '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1080" viewBox="0 0 1600 1080">',
        '<title>Assembly envelope, first sample</title>',
        '<defs><style>text{font-family:Arial,sans-serif;fill:#152f42}'
        '.label{font-size:17px;font-weight:700;letter-spacing:1.6px}'
        '.number{font-size:19px;text-anchor:middle}'
        '.meta{font-size:17px;fill:#466175}'
        '.extension{stroke:#8299a6;stroke-width:1;fill:none}'
        '.dim{stroke:#33556b;stroke-width:1.2;fill:none;marker-start:url(#end);marker-end:url(#end)}'
        '</style><marker id="end" viewBox="0 0 8 8" refX="4" refY="4" '
        'markerWidth="8" markerHeight="8" orient="auto"><path d="M1 7L7 1" '
        'stroke="#33556b" stroke-width="1.5"/></marker></defs>',
        '<rect width="1600" height="1080" fill="#f3f7f8"/>',
        '<text x="50" y="66" font-size="39" font-weight="700">Assembly envelope</text>',
        f'<text x="51" y="109" class="meta">MECHRUNBOOK   /   mm   /   t = {t_s:.7g} s   /   '
        f'{len(unit)} parts   /   {len(instances)} bodies   /   {mass:.7g} kg</text>',
        f'<text x="1548" y="63" style="fill:{color}" font-size="24" font-weight="700" '
        f'text-anchor="end">SCENE   /   SAMPLED CHECK   {status}</text>',
        f'<text x="1548" y="109" class="meta" text-anchor="end">{omitted} excluded pairs   /   NTS</text>',
        _layout("01   PLAN   X / Y", 50, 148, x, y, solids, meshes, inks),
        _layout("02   ISOMETRIC", 810, 148, scale((1,-1,0), 1/sqrt(2)),
                scale((1,1,2), 1/sqrt(6)), solids, meshes, inks, True),
        _layout("03   FRONT   X / Z", 50, 572, x, z, solids, meshes, inks),
        _layout("04   RIGHT   Y / Z", 810, 572, y, z, solids, meshes, inks),
        '<text x="50" y="1028" class="meta">Overall dimensions from analytic primitives. '
        'See bom.csv for part sizes and instance IDs.</text>',
        '<text x="1548" y="1028" text-anchor="end" class="label">NOT FOR FABRICATION</text>',
        "</svg>\n",
    ]).encode("utf-8")


def export(spec, simulation):
    from .scene import _prepare
    from .geometry import locate
    from .step import step
    nodes, instances, _, unit, _ = _prepare(spec)
    first = spec["frames"][0]
    xyz, axes = locate(nodes, first["q"])
    solids = {k: body(spec["parts"][instances[k]], xyz[k], axes[k]) for k in sorted(instances)}
    meshes = {k: _mesh(b) for k, b in solids.items()}
    return {
        "assembly.obj": _obj(meshes),
        "assembly.step": step(meshes),
        "drawing.svg": _svg(solids, meshes, instances, unit, simulation["status"],
                            first["t_s"], len(spec.get("exclude", []))),
        "bom.csv": _bom(spec, instances, unit),
    }
