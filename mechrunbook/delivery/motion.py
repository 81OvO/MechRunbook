"""Planar pin constraints, input mobility and nonzero retained configurations."""
from math import cos, dist, hypot, radians, remainder, sin

from ..sw.validation import fields, number, require
from ..verification.inputs import rows
from .records import text


def _rank(matrix, columns, threshold=1e-9):
    # Partial pivoting after scaling rotational columns by a reference length.
    a = [row.copy() for row in matrix]
    rank,sign = 0,1
    for c in range(columns):
        if rank == len(a):
            break
        i = max(range(rank,len(a)),key=lambda k:abs(a[k][c]))
        if abs(a[i][c]) <= threshold:
            continue
        if i != rank:
            a[rank],a[i] = a[i],a[rank]
            sign *= -1
        row = a[rank]
        if row[c] < 0:
            sign *= -1
        for other in a[rank+1:]:
            if other[c]:
                factor = other[c]/row[c]
                for k in range(c+1,columns):
                    other[k] -= factor*row[k]
        rank += 1
    return rank,sign if rank == len(a) == columns else 0


def _joint_matrix(pose, plan, moving):
    n = 3*len(moving)
    length = max(1.,max(hypot(*p) for pin in plan["pins"] for p in pin["xy_mm"]))
    matrix,errors = [],[]
    for pin in plan["pins"]:
        xrow,yrow = [0.]*n,[0.]*n
        locations = []
        for sign,key,local in zip((1,-1),pin["refs"],pin["xy_mm"]):
            x,y,z,angle = pose[key]
            u,v = local
            c,s = cos(radians(angle)),sin(radians(angle))
            dx,dy = u*c-v*s,u*s+v*c
            locations.append((x+dx,y+dy))
            if key != plan["ground"]:
                k = moving[key]*3
                xrow[k],xrow[k+2] = sign,-sign*dy/length
                yrow[k+1],yrow[k+2] = sign,sign*dx/length
        matrix.extend([xrow,yrow])
        errors.append(dist(*locations))
    free = n-_rank(matrix,n)[0]
    for key in plan["drivers"]:
        row = [0.]*n
        row[3*moving[key]+2] = 1.
        matrix.append(row)
    rank,sign = _rank(matrix,n)
    return dict(dof=free,locked_dof=n-rank,branch=sign,max_gap_mm=max(errors))


def _change(a,b):
    return remainder(a[3]-b[3],360)


def _retained(a,b,plan):
    return (max(dist(a[k][:3],b[k][:3]) for k in a) <= plan["tolerance_mm"] and
            max(abs(_change(a[k],b[k])) for k in a) <= plan["tolerance_deg"])


def motion(record, plan, leaves, issue, reopen, add):
    fields(record,"method","initial","segments","saved")
    require(record["method"] in ("viewport","manual","api"),"unknown motion evidence method")
    segments = rows(record["segments"],"segments",0,128)
    drivers,ground = plan["drivers"],plan["ground"]
    initial,saved = record["initial"],record["saved"]
    poses = [initial]
    for step in segments:
        fields(step,"driver","direction","pose")
        require(type(step["direction"]) is int and step["direction"] in (-1,1),"expected signed movement")
        add(text(step["driver"]) in drivers,"motion.driver")
        poses.append(step["pose"])
    poses.extend([saved,issue["reopened"],reopen["reopened"]])
    for pose in poses:
        require(type(pose) is dict and len(pose) <= 64,"expected pose map")
        for vector in pose.values():
            for v in rows(vector,"xyza",4,4):
                number(v,"pose coordinate",-1e7,1e7)
    result = dict(method=record["method"],segments=len(segments))
    pins = {k for pin in plan["pins"] for k in pin["refs"]}
    if (not 2 <= len(leaves) <= 24 or pins != leaves.keys() or ground not in leaves
            or not set(drivers) <= leaves.keys() or any(p.keys() != leaves.keys() for p in poses)):
        add(False,"motion.occurrences")
        return result

    moving = {k:i for i,k in enumerate(sorted(set(leaves)-{ground}))}
    checks = [_joint_matrix(p,plan,moving) for p in poses]
    result["positions"] = checks
    add(all(row["max_gap_mm"] <= plan["tolerance_mm"] for row in checks),"motion.closure")
    add(all(row["dof"] == plan["dof"] and row["locked_dof"] == 0 for row in checks),"motion.mobility")
    signs = {r["branch"] for r in checks}
    add(len(signs)==1 and 0 not in signs,"motion.branch_or_redundancy")
    for pose in poses:
        add(_retained({ground:initial[ground]},pose,plan),"motion.ground")
        add(all(abs(pose[k][2]-initial[k][2]) <= plan["tolerance_mm"] for k in leaves),"motion.axial")
    previous,seen,changes = initial,set(),[]
    for step in segments:
        pose,key = step["pose"],step["driver"]
        delta = [_change(pose[k],previous[k]) for k in drivers]
        if key in drivers:
            add(plan["min_motion_deg"] <= step["direction"]*delta[drivers.index(key)] < 180,"motion.travel")
            seen.add((key,step["direction"]))
        changes.append(delta)
        previous = pose
    rank,_ = _rank(changes,len(drivers),plan["tolerance_deg"])
    add(rank == plan["dof"],"motion.independence")
    add(seen == {(k,i) for k in drivers for i in (-1,1)},"motion.bidirectional")
    add(_retained(previous,saved,plan),"motion.saved")
    for key,stage in (("issue",issue),("reopen",reopen)):
        add(_retained(saved,stage["reopened"],plan),key+".retention")
    travel = max(abs(_change(saved[k],initial[k])) for k in drivers)
    add(travel >= plan["min_motion_deg"],"motion.zero_save")
    return dict(result,input_rank=rank,measured_deg=changes,saved_travel_deg=travel)
