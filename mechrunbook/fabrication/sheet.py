"""Constant-width strips. All bends turn about parallel +Z axes."""
from math import ceil, cos, floor, pi, radians, sin, tan

from .geometry import overlap, part, prism
from ..solid.spec import require


def _table(model):
    thickness = model["thickness_mm"]
    rows, offset = [], 0
    for i, bend in enumerate(model["bends"]):
        radius, turn = bend["inside_radius_mm"], abs(radians(bend["angle_deg"]))
        offset += model["runs_mm"][i]
        allowance = turn*(radius+model["k_factor"]*thickness)
        setback = (radius+thickness)*tan(turn/2)
        rows.append(dict(bend, id=i+1, sequence=model["fold_order"].index(i+1)+1,
                         allowance_mm=allowance, outside_setback_mm=setback, deduction_mm=2*setback-allowance,
                         from_mm=offset, centre_mm=offset+allowance/2, to_mm=offset+allowance))
        offset += allowance
    return rows, offset+model["runs_mm"][-1]


def _dxf(rows, length, width):
    """Centre and tangent lines are annotations on separate, non-cut layers."""
    records = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1015",
               "9", "$INSUNITS", "70", "4", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]

    def line(layer, a, b, x, y):
        records.extend(["0", "LINE", "100", "AcDbEntity", "8", layer, "100", "AcDbLine"])
        for key, v in zip((10, 20, 30, 11, 21, 31), (a, b, 0, x, y, 0)):
            records.extend([str(key), f"{v:.9f}"])

    line("CUT", 0, 0, length, 0)
    line("CUT", length, 0, length, width)
    line("CUT", length, width, 0, width)
    line("CUT", 0, width, 0, 0)
    for row in rows:
        for x in (row["from_mm"], row["to_mm"]):
            line("TANGENT", x, 0, x, width)
        x = row["centre_mm"]
        line("BEND_UP" if row["angle_deg"] > 0 else "BEND_DOWN", x, 0, x, width)
    return ("\r\n".join(records+["0", "ENDSEC", "0", "EOF"])+"\r\n").encode("ascii")


def _perimeter(pieces):
    """Each leg stores its left and right tangent endpoints and optional arc midpoints."""
    result = [pieces[0]["starts"][0]]
    for row in pieces:
        end = row["ends"][0]
        result.append(dict(to=end, via=row["via"][0]) if row["via"] else end)
    result.append(pieces[-1]["ends"][1])
    for row in reversed(pieces):
        end = row["starts"][1]
        result.append(dict(to=end, via=row["via"][1]) if row["via"] else end)
    return result


def _pose(model, rows, fractions):
    """At each sample the neutral arc length stays fixed. A zero bend is straight."""
    p, heading = [0, 0], 0
    half = model["thickness_mm"]/2
    result = []

    def skins(origin, theta):
        x, y = origin
        return [[x-d*sin(theta), y+d*cos(theta)] for d in (half, -half)]

    def segment(name, length, turn=0, middle_radius=0):
        nonlocal p, heading
        starts, via, extra = skins(p, heading), None, []
        if turn:
            d = middle_radius if turn > 0 else -middle_radius
            cx, cy = p[0]-d*sin(heading), p[1]+d*cos(heading)

            def mid(theta):
                return [cx+d*sin(theta), cy-d*cos(theta)]

            lo, hi = sorted([heading, heading+turn])
            for q in range(ceil(lo*2/pi), floor(hi*2/pi)+1):
                theta = q*pi/2
                extra.extend(skins(mid(theta), theta))
            a = heading+turn/2
            via = skins(mid(a), a)
            heading += turn
            p = mid(heading)
        else:
            p = [p[0]+length*cos(heading), p[1]+length*sin(heading)]
        ends = skins(p, heading)
        xs, ys = zip(*(starts+ends+extra))
        result.append(dict(id=name, starts=starts, ends=ends, via=via, arc_length_mm=length,
                           box=[min(xs), min(ys), max(xs), max(ys)]))

    for i, run in enumerate(model["runs_mm"]):
        segment(f"Run{i+1}", run)
        if i < len(rows):
            row = rows[i]
            angle = radians(row["angle_deg"])*fractions[i]
            allowance = row["allowance_mm"]
            if fractions[i] == 1:
                radius = row["inside_radius_mm"]+half
            else:
                radius = allowance/abs(angle)+(1-2*model["k_factor"])*half if angle else 0
            segment(f"Bend{i+1}", radius*abs(angle) if angle else allowance, angle, radius)
    return result


def _collision(k, pieces, width, clearance):
    cache, issues = {}, []
    checks = 0

    def solid(i):
        if i not in cache:
            cache[i] = prism(k, _perimeter([pieces[i]]), width)
        return cache[i]

    for i, first in enumerate(pieces):
        a, b, c, d = first["box"]
        for j in range(i+2, len(pieces)):
            other = pieces[j]
            x, y, u, v = other["box"]
            # For consecutive runs across a single bend, and bends separated by
            # one run, test actual contact without penalising a short local span.
            limit = clearance if j-i >= 3 else 0
            if max(x-c, a-u, y-d, b-v) > limit+1e-6:
                continue
            checks += 1
            s, t = solid(i), solid(j)
            distance = k.BRepExtrema_DistShapeShape(s, t)
            require(distance.IsDone(), "fold gap operation failed")
            gap = distance.Value()
            common = overlap(k, s, t) if gap < 1e-6 else 0
            if gap <= 1e-6 or gap < limit:
                issues.append(dict(code="FOLD_CONTACT" if gap <= 1e-6 else "FOLD_CLEARANCE",
                                   parts=[first["id"], other["id"]], gap_mm=gap, required_mm=limit,
                                   overlap_mm3=common))
    return issues, checks


def _process(k, model, rows, final):
    fractions = [0]*len(rows)
    history, issues = [], []
    for bend_id in model["fold_order"]:
        index = bend_id-1
        angle = rows[index]["angle_deg"]
        count = ceil(abs(angle)/10)
        checks = 0
        for n in range(1, count+1):
            fractions[index] = n/count
            if all(f == 1 for f in fractions):
                found, pairs = final
            else:
                pose = _pose(model, rows, fractions)
                found, pairs = _collision(k, pose, model["width_mm"], model["clearance_mm"])
            checks += pairs
            if found:
                issues.extend(dict(item, bend_id=bend_id, at_deg=angle*n/count) for item in found)
                break
        history.append(dict(bend_id=bend_id, step_deg=angle/count, samples=n,
                            narrow_pairs=checks, completed=n == count and not found))
        if found:
            break
    return history, issues


def fabricate(k, model, report, files):
    rows, length = _table(model)
    width, t = model["width_mm"], model["thickness_mm"]
    files["flat.dxf"] = _dxf(rows, length, width)
    headers = list(rows[0])
    csv = [",".join(headers)]+[",".join(str(row[key]) for key in headers) for row in rows]
    files["bends.csv"] = ("\n".join(csv)+"\n").encode("ascii")
    pieces = _pose(model, rows, [1]*len(rows))
    final = _collision(k, pieces, width, model["clearance_mm"])
    history, issues = _process(k, model, rows, final)
    report["issues"].extend(issues)
    if final[0] and not issues:
        report["issues"].extend(final[0])
    diagnostic = any(item["code"] == "FOLD_CONTACT" for item in final[0])
    volume = sum(p["arc_length_mm"] for p in pieces)*width*t
    report.update(width_mm=width, thickness_mm=t, k_factor=model["k_factor"], bends=rows,
                  flat_length_mm=length, blank_volume_mm3=length*width*t,
                  geometric_volume_mm3=volume, bend_sequence=history, final_issues=final[0],
                  representation="SEPARATE_DIAGNOSTIC_SEGMENTS" if diagnostic else "CONTINUOUS_STRIP",
                  scope="Straight parallel bend axes. Constant-thickness solid. Blank uses supplied K. "
                        "Final interference plus sampled neutral-length folds at up to 10 degree steps. "
                        "No press, tooling, springback, material validation or continuous path proof.")
    bodies, plan = {}, []
    groups = [[p] for p in pieces] if diagnostic else [pieces]
    for group in groups:
        name = group[0]["id"] if diagnostic else "Sheet"
        expected = sum(p["arc_length_mm"] for p in group)*width*t
        bodies[name], item = part(k, name, "sheet", expected, _perimeter(group), width)
        plan.append(item)
    return bodies, plan
