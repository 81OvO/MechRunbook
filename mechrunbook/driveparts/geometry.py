"""Construct exactly one local part or one explicit bearing compound."""
from math import cos, pi, sin, sqrt

from ..solid.bundle import _kernel
from ..solid.spec import require
from .model import describe
from .tooth import wheel


def _boolean(k, op, base, tool):
    operation = k.BOOLEAN[op](base, tool)
    require(operation.IsDone(), "failed " + op)
    solids = list(k.subshapes(operation.Shape(), k.TopAbs_SOLID))
    require(len(solids) == 1, "disconnected or empty component")
    return k.TopoDS.Solid(solids[0])


def _cylinder(k, diameter, width, z=0):
    return k.make(dict(op="cylinder", radius=diameter/2, height=width, origin=[0, 0, z]), {})


def _revolve(k, profile):
    return k.make(dict(op="revolve", profile=profile), {})


def _annulus(k, d):
    r, R, w = d["bore_mm"]/2, d["outer_mm"]/2, d["width_mm"]
    return _revolve(k, [[r, 0], [R, 0], [R, w], [r, w]])


def _bearing(k, d):
    from OCP.BRep import BRep_Builder
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere
    from OCP.TopoDS import TopoDS_Compound

    p, w = d["ball_pitch_mm"]/2, d["width_mm"]
    r, g, n = d["ball_radius_mm"], d["groove_radius_mm"], d["ball_count"]
    m, offset = w/2, .45*r
    dz = sqrt(g*g-offset*offset)
    builder, group = BRep_Builder(), TopoDS_Compound()
    builder.MakeCompound(group)
    for sign, face in [(-1, d["bore_mm"]/2), (1, d["outer_mm"]/2)]:
        land = p + sign*offset
        ring = _revolve(k, [[face, 0], [land, 0], [land, m-dz],
                            {"via": [p+sign*g, m], "to": [land, m+dz]}, [land, w], [face, w]])
        builder.Add(group, ring)
    for i in range(n):
        angle = 2*pi*i/n
        center = k.gp_Pnt(p*cos(angle), p*sin(angle), m)
        builder.Add(group, BRepPrimAPI_MakeSphere(center, r).Shape())
    return group


def _seal(k, d):
    r, R, w = d["bore_mm"]/2, d["outer_mm"]/2, d["width_mm"]
    t = R-r
    return _revolve(k, [[R, 0], [R, w], [R-.22*t, w], [R-.22*t, .24*w],
                        [r+.38*t, .24*w], [r+.22*t, .82*w], [r, .5*w],
                        [r, .38*w], [r+.32*t, 0]])


def _shaft(k, a):
    journals = a["journals"]
    profile = [[0, 0]]
    for row in journals:
        start, stop = row["z_mm"]
        r = row["diameter_mm"]/2
        if profile[-1][0] == r:
            # Equal neighbouring diameters form a single cylindrical face.
            profile.pop()
        else:
            profile.append([r, start])
        profile.append([r, stop])
    profile.append([0, journals[-1]["z_mm"][1]])
    part = _revolve(k, profile)
    for slot in a["keyways"]:
        x, X = slot["x_mm"]
        z, Z = slot["z_mm"]
        y = slot["floor_y_mm"]
        tool = k.BRepPrimAPI_MakeBox(k.gp_Pnt(x, y, z), X-x, slot["journal_radius_mm"]-y+1, Z-z).Shape()
        part = _boolean(k, "cut", part, tool)
    return part


def _gear(k, d, detailed):
    width, bore = d["width_mm"], d["bore_mm"]
    blank = wheel(k, d) if detailed else _cylinder(k, d["pitch_diameter_mm"], width)
    if not bore:
        return blank
    if "keyway" in d:
        x, y = d["keyway"]["width_mm"]/2, bore/2+d["keyway"]["depth_mm"]
        h = sqrt((bore/2)**2-x*x)
        tool = k.make(dict(op="extrude", height=width+2, origin=[0, 0, -1], profile=[
            [-x, h], {"via": [0, -bore/2], "to": [x, h]}, [x, y], [-x, y]]), {})
    else:
        tool = _cylinder(k, bore, width+2, -1)
    return _boolean(k, "cut", blank, tool)


def _support(k, d):
    span, h, w = d["span_mm"], d["height_mm"], d["width_mm"]
    part = k.BRepPrimAPI_MakeBox(k.gp_Pnt(-span/2, -h/2, 0), span, h, w).Shape()
    part = _boolean(k, "cut", part, _cylinder(k, d["bore_mm"], w+2, -1))
    pitch = d["pitch_mm"]/2
    for x in (-pitch, pitch):
        drill = k.make(dict(op="cylinder", radius=d["hole_mm"]/2, height=h+2,
                            origin=[x, -h/2-1, w/2], axis=[0, 1, 0]), {})
        part = _boolean(k, "cut", part, drill)
    return part


def _hex(k, d, detailed, bolt):
    radius = d["across_corners_mm"]/2
    width = d["head_height_mm"] if bolt else d["width_mm"]
    z = -width if bolt else 0
    if detailed:
        profile = [[radius*cos(i*pi/3), radius*sin(i*pi/3)] for i in range(6)]
        blank = k.make(dict(op="extrude", height=width, origin=[0, 0, z], profile=profile), {})
    else:
        blank = _cylinder(k, 2*radius, width, z)
    if bolt:
        r, length = d["diameter_mm"]/2, d["length_mm"]
        chamfer = min(.14*r, .2*length)
        stem = (_revolve(k, [[0, 0], [r, 0], [r, length-chamfer], [r-chamfer, length], [0, length]])
                if detailed else _cylinder(k, 2*r, length))
        return _boolean(k, "fuse", blank, stem)
    return _boolean(k, "cut", blank, _cylinder(k, d["bore_mm"], width+2, -1))


def _make(k, record):
    d, a = record["dimensions"], record["datums"]
    kind, detailed = record["kind"], record["detail"] == "detailed"
    if kind == "gear":
        return _gear(k, d, detailed)
    if kind == "shaft":
        return _shaft(k, a)
    if kind == "key":
        w = d["width_mm"]
        return k.BRepPrimAPI_MakeBox(k.gp_Pnt(-w/2, 0, 0), w, d["height_mm"], d["length_mm"]).Shape()
    if kind == "support":
        return _support(k, d)
    if kind in ("bolt", "nut"):
        return _hex(k, d, detailed, kind == "bolt")
    if kind == "bearing" and detailed:
        return _bearing(k, d)
    if kind == "seal" and detailed:
        return _seal(k, d)
    return _annulus(k, d)


def construct(k, record):
    try:
        body = _make(k, record)
        require(not body.IsNull() and k.BRepCheck_Analyzer(body).IsValid(), "invalid component topology")
        return body
    except Exception as exc:
        raise ValueError(f"cannot construct {record['kind']}: {exc}") from exc


def shape(spec, *, detail):
    """A local OCCT shape. No global placement, host CAD or file writes."""
    record = describe(spec, detail=detail)
    return construct(_kernel(), record)
