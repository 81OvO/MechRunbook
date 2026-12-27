"""Straight RHS members with independent end cuts and placed solid fillet welds."""
from itertools import combinations
from math import isclose, radians, sqrt, tan

from ..solid.spec import require
from .design import cross, dot, unit, vector_add
from .geometry import overlap, part


def _member(k, row):
    w, h, t = row["section_mm"]
    start, end = row["trim_mm"]
    length = row["length_mm"]
    left, right = [tan(radians(v)) for v in row["mitre_deg"]]
    a, b = -w/2, w/2
    s1, s2 = start+left*a, start+left*b
    e1, e2 = length-end+right*a, length-end+right*b
    entry, stop = min(s1, s2), max(e1, e2)
    # In this view x spans the stock and y follows the member. An offset
    # internal slot continues beyond both oblique planes to leave open ends.
    outline = [[a, s1], [b, s2], [b, e2], [a, e1]]
    cavity = [[a+t, entry-1], [b-t, entry-1], [b-t, stop+1], [a+t, stop+1]]
    x, axis = row["width_axis"], row["axis"]
    normal = unit(cross(x, axis))
    origin = vector_add(row["start_mm"], normal, -h/2)
    volume = (w*h-(w-2*t)*(h-2*t))*row["cut_length_mm"]
    solid, data = part(k, row["id"], "member", volume, outline, h, origin, normal, x, (cavity, t, h-2*t))
    cut = dict(row, quantity=1, stock_span_mm=stop-entry, end_planes_mm=[[s1, s2], [e1, e2]],
               short_edge_mm=min(e1-s1, e2-s2), long_edge_mm=max(e1-s1, e2-s2), volume_mm3=volume)
    return solid, data, cut


def _seat(k, row, leg, body):
    """Intersect the whole rectangular leg face with the actual member shell."""
    from OCP.TopAbs import TopAbs_SHELL
    length, size, axis = row["length_mm"], row["leg_mm"], row["axis"]
    face = k.sketch([[0, 0], [length, 0], [length, size], [0, size]])
    placement = k.gp_Trsf()
    placement.SetDisplacement(k.gp_Ax3(), k.gp_Ax3(k.gp_Pnt(*row["start_mm"]),
                              k.gp_Dir(*cross(axis, leg)), k.gp_Dir(*axis)))
    side = k.BRepBuilderAPI_Transform(face, placement, True).Shape()
    shells = list(k.subshapes(body, TopAbs_SHELL))
    require(len(shells) == 1, "member shell count")
    op = k.BRepAlgoAPI_Common(side, shells[0])
    require(op.IsDone(), "weld contact failed")
    area = k.GProp_GProps()
    k.BRepGProp.SurfaceProperties_s(op.Shape(), area)
    return area.Mass()


def _weld(k, row, bodies):
    size, length = row["leg_mm"], row["length_mm"]
    x, b, axis = row["a_dir"], row["b_dir"], row["axis"]
    sign = 1 if dot(cross(axis, x), b) > 0 else -1
    outline = [[0, 0], [size, 0], [0, sign*size]]
    volume = size**2*length/2
    solid, data = part(k, row["id"], "weld", volume, outline, length, row["start_mm"], axis, x)
    first, second = row["members"]
    areas = [_seat(k, row, x, bodies[first]), _seat(k, row, b, bodies[second])]
    matched = all(isclose(v, size*length, rel_tol=1e-7) for v in areas)
    seam = dict(row, throat_mm=size/sqrt(2), expected_each_mm2=size*length,
                contact_mm2=areas, seated=matched, volume_mm3=volume)
    return solid, data, seam


def _lists(cuts, welds, files):
    items = ["id,qty,width_mm,height_mm,wall_mm,start_trim_mm,end_trim_mm,start_mitre_deg,end_mitre_deg,"
             "cut_length_mm,short_edge_mm,long_edge_mm,stock_span_mm,volume_mm3"]
    for c in cuts:
        values = [c["id"], 1, *c["section_mm"], *c["trim_mm"], *c["mitre_deg"], c["cut_length_mm"],
                  c["short_edge_mm"], c["long_edge_mm"], c["stock_span_mm"], c["volume_mm3"]]
        items.append(",".join(map(str, values)))
    files["cutlist.csv"] = ("\n".join(items)+"\n").encode("ascii")
    items = ["id,member_a,member_b,x1_mm,y1_mm,z1_mm,x2_mm,y2_mm,z2_mm,length_mm,leg_mm,throat_mm,"
             "volume_mm3,a_contact_mm2,b_contact_mm2,seated"]
    for w in welds:
        values = [w["id"], *w["members"], *w["start_mm"], *w["end_mm"], w["length_mm"], w["leg_mm"],
                  w["throat_mm"], w["volume_mm3"], *w["contact_mm2"], w["seated"]]
        items.append(",".join(map(str, values)))
    files["welds.csv"] = ("\n".join(items)+"\n").encode("ascii")


def fabricate(k, model, report, files):
    bodies, plan, cuts, welds = {}, [], [], []
    graph = {}
    for row in model["members"]:
        name = row["id"]
        graph[name] = set()
        bodies[name], data, cut = _member(k, row)
        plan.append(data)
        cuts.append(cut)
    for row in model["welds"]:
        name = row["id"]
        bodies[name], data, seam = _weld(k, row, bodies)
        plan.append(data)
        welds.append(seam)
        if seam["seated"]:
            a, b = row["members"]
            graph[a].add(b)
            graph[b].add(a)
        else:
            report["issues"].append(dict(code="WELD_CONTACT", weld=name))
    connected = set()
    pending = [next(iter(graph))]
    while pending:
        current = pending.pop()
        if current not in connected:
            connected.add(current)
            pending.extend(graph[current]-connected)
    if len(connected) < len(graph):
        report["issues"].append(dict(code="DISCONNECTED_FRAME", outside_first=sorted(graph.keys()-connected)))
    boxes = {name: k.bounds(body) for name, body in bodies.items()}
    candidates = 0
    for first, second in combinations(bodies, 2):
        a, b = boxes[first], boxes[second]
        if all(min(a[i+3], b[i+3])-max(a[i], b[i]) > 1e-7 for i in range(3)):
            candidates += 1
            common = overlap(k, bodies[first], bodies[second])
            if common > 1e-7:
                report["issues"].append(dict(code="FRAME_OVERLAP", parts=[first, second], overlap_mm3=common))
    _lists(cuts, welds, files)
    report.update(cutlist=cuts, welds=welds, home_pairs=len(bodies)*(len(bodies)-1)//2,
                  narrow_pairs=candidates, total_stock_span_mm=sum(c["stock_span_mm"] for c in cuts),
                  total_weld_length_mm=sum(w["length_mm"] for w in welds),
                  geometric_volume_mm3=sum(item["volume_mm3"] for item in plan),
                  scope="Nominal straight, sharp-corner hollow sections and triangular fillet welds. "
                        "Static overlap, weld face seating and connectivity. No kerf, stock nesting, "
                        "access, distortion, fatigue, load capacity or weld process qualification.")
    return bodies, plan
