"""Paper-space tests, in mm. Inputs are explicit vector observations, not verdicts."""
from math import dist, isfinite
from ..solid.spec import fields, require


def point_gap(x,y,line):
    a,b,c,d = line
    u,v = c-a,d-b
    t = min(1,max(0,((x-a)*u+(y-b)*v)/(u*u+v*v)))
    return dist((x,y),(a+t*u,b+t*v))


def _side(x,y,line):
    a,b,c,d = line
    return (c-a)*(y-b)-(d-b)*(x-a)


def _cross(p,q):
    return (_side(*p[:2],q)*_side(*p[2:],q)<0 and _side(*q[:2],p)*_side(*q[2:],p)<0)


def box_gap(box,line):
    x,y,u,v = box
    corners = [(x,y),(x,v),(u,v),(u,y)]
    def gap(a,b):
        return dist((a,b),(min(u,max(x,a)),min(v,max(y,b))))
    if any(_cross(line,(*a,*b)) for a,b in zip(corners,corners[1:]+corners[:1])):
        return 0
    return min(gap(*line[:2]),gap(*line[2:]),*(point_gap(*c,line) for c in corners))


def inspect(detail):
    """Check the supplied subset of glyph extents, leaders and protected lines."""
    fields(detail, {"boxes_mm","leaders_mm","protected_mm","gap_mm"})
    valid = lambda n:type(n) in (int,float) and abs(n)<=1e5 and isfinite(n)
    pad = detail["gap_mm"]
    require(valid(pad) and 0<pad<=10,"invalid paper clearance")
    boxes,leaders,lines = [detail[k+"_mm"] for k in ("boxes","leaders","protected")]
    for items in (boxes,leaders,lines):
        require(type(items) is dict and len(items)<=512,"bounded map required")
        for key,row in items.items():
            require(type(key) is str and 0<len(key)<=80 and type(row) is list and len(row)==4
                    and all(valid(v) for v in row) and dist(row[:2],row[2:])>1e-7, "invalid primitive")
    require(lines and (boxes or leaders),"incomplete paper evidence")
    issues, nearest = [], None
    for key,(x,y,u,v) in boxes.items():
        require(x<u and y<v, "expected ordered box")
        for other,(a,b,c,d) in boxes.items():
            if other>key and x<c and u>a and y<d and v>b:
                issues.append(["TEXT_OVERLAP",key,other])
        for other,line in list(lines.items())+list(leaders.items()):
            gap = box_gap([x,y,u,v],line)
            nearest = gap if nearest is None else min(nearest,gap)
            if gap<pad:
                issues.append(["TEXT_CLEARANCE",key,other])
    for name,lead in leaders.items():
        for other,line in lines.items():
            if _cross(lead,line):
                issues.append(["LEADER_CROSSING",name,other])
    return dict(status="FAIL" if issues else "SCREENED", issues=issues, nearest_mm=nearest,
                scope="Supplied rectangles and linear segments only. Strict interior crossings. No release.")


def compare(reference, received):
    """Compare identified drawing properties, including duplicate or unexpected keys."""
    fields(received, {"revision","source_sha256","annotations","paper"})
    issues = []
    for key in ["revision","source_sha256"]:
        if received[key]!=reference[key]:
            issues.append(["STALE",key])
    expected = {r["key"]:r for r in reference["annotations"]}
    seen = set()
    require(type(received["annotations"]) is list and len(received["annotations"])<=256,"annotation list")
    for r in received["annotations"]:
        fields(r,{"key","feature","text"})
        k = r["key"]
        require(all(type(v) is str for v in r.values()),"annotation values")
        if k in seen:
            issues.append(["DUPLICATE",k])
        seen.add(k)
        if k not in expected:
            issues.append(["EXTRA",k])
        else:
            if r["feature"]!=expected[k]["feature"]:
                issues.append(["WRONG_REFERENCE",k])
            if r["text"]!=expected[k]["text"]:
                issues.append(["CONFLICT",k])
    issues.extend(["MISSING",k] for k in sorted(expected.keys()-seen))
    fields(received["paper"],set(reference["paper"]))
    measurements = {}
    for view,group in received["paper"].items():
        measurements[view] = inspect(group)
        issues.extend([view,*p] for p in measurements[view]["issues"])
        if group != reference["paper"][view]:
            issues.append(["LAYOUT_CHANGED",view])
    return dict(status="FAIL" if issues else "SCREENED", issues=issues, views=measurements,
                engineering_release=False, native_status="NOT_RUN")
