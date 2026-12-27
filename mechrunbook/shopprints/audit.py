"""Reread emitted SVG primitives. Reject changed content even outside labelled areas."""
from math import isfinite
from xml.etree.ElementTree import ParseError, fromstring

from ..solid.spec import require
from .paper import segments, text_box
from .ink import GUIDES, obstruction


def overlaps(a,b,pad=0.):
    return (a[0]<b[2]+pad and b[0]<a[2]+pad and a[1]<b[3]+pad and b[1]<a[3]+pad)


def hits(segment,box,margin=.25):
    a,b = segment
    t0,t1 = 0.,1.
    for i in (0,1):
        x,y = box[i]-margin,box[i+2]+margin
        d = b[i]-a[i]
        if abs(d)<1e-9:
            if not x<=a[i]<=y:
                return False
        else:
            lo,hi = sorted(((x-a[i])/d,(y-a[i])/d))
            t0,t1 = max(t0,lo),min(t1,hi)
            if t1<t0:
                return False
    return True


def crosses(first,second):
    def side(line,p):
        a,b = line
        return (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])
    return (side(first,second[0])*side(first,second[1]) < -1e-9
            and side(second,first[0])*side(second,first[1]) < -1e-9)


def interferes(first,second):
    if crosses(first,second):
        return True
    a,b=first
    dx,dy=b[0]-a[0],b[1]-a[1]
    length=(dx*dx+dy*dy)**.5
    if length<1e-6:
        return False
    # A collinear run is unreadable even without a strict transverse crossing.
    if any(abs((x-a[0])*dy-(y-a[1])*dx)>.12*length for x,y in second):
        return False
    left,right=sorted(((x-a[0])*dx+(y-a[1])*dy)/length for x,y in second)
    return min(length,right)-max(0,left)>.5


def _parse(data):
    require(type(data) is bytes and len(data)<=64*1024*1024 and b"<!" not in data
            and b"\x00" not in data, "expected bounded SVG with no declarations or entities")
    try:
        root = fromstring(data)
    except ParseError as exc:
        raise ValueError("unreadable SVG") from exc
    require(root.tag=="{http://www.w3.org/2000/svg}svg", "expected SVG")
    return root


def _diagram(root):
    labels,paths,leaders = [],[],[]
    guides,inked=[],[]
    for item in root:
        tag = item.tag.split("}")[-1]
        if tag=="text":
            name = item.get("data-key") or item.text or "?"
            x,y,h = (float(item.attrib[k]) for k in ("x","y","font-size"))
            require(all(isfinite(z) for z in (x,y,h)) and 0<h<1000, "invalid label")
            labels.append((name,text_box(x,y,item.text or "",h,item.get("text-anchor"))))
        if tag=="polyline":
            pts = [tuple(map(float,p.split(","))) for p in item.attrib["points"].split()]
            require(len(pts)>=2 and all(len(p)==2 and all(map(isfinite,p)) for p in pts), "invalid polyline")
            layer = item.get("data-layer","?")
            ext = (min(x for x,y in pts),min(y for x,y in pts),max(x for x,y in pts),max(y for x,y in pts))
            paths.append((layer,ext,pts))
            if layer in GUIDES or layer=="LEADER":
                pen=float(item.get("stroke-width","1"))
                require(isfinite(pen) and 0<pen<100,"invalid paper stroke width")
                ref=item.get("data-ref","")
                if layer in GUIDES:
                    guides.extend((layer,ref,s,pen) for s in segments(pts))
                elif item.get("data-role")=="leader":
                    inked.extend((ref,"shaft",s,pen,i==0) for i,s in enumerate(segments(pts)))
                elif len(pts)==3:
                    inked.extend((ref,"wing"+str(i),(pts[1],p),pen,True) for i,p in enumerate(pts[::2],1))
            if item.get("data-role")=="leader":
                leaders.extend((item.get("data-ref"),s) for s in segments(pts))
    require(len(labels)<=1024 and len(leaders)<=512,"too many labels or leaders")
    issues = []
    for i,(name,box) in enumerate(labels):
        if box[0]<10 or box[1]<10 or box[2]>584 or box[3]>410:
            issues.append(["OUT_OF_FRAME",name])
        for other,b in labels[i+1:]:
            if overlaps(box,b,.25):
                issues.append(["TEXT_OVERLAP",name,other])
        covered = set()
        for layer,ext,pts in paths:
            if (layer not in covered and overlaps(box,ext,.2)
                    and any(hits(s,box,.15) for s in segments(pts))):
                issues.append(["TEXT_OBSTRUCTION",name,layer])
                covered.add(layer)
    for i,(key,seg) in enumerate(leaders):
        for other,line in leaders[i+1:]:
            if key!=other and interferes(seg,line):
                issues.append(["LEADER_CROSSING",key,other])
        for layer,ext,points in paths:
            if (layer in ("DIM","CUT","MARK") and hits(seg,ext)
                    and any(interferes(seg,line) for line in segments(points))):
                issues.append(["LEADER_CROSSING",key,layer])
    # Diagnose an actual solid annotation first if it shares a dashed corridor.
    guides.sort(key=lambda g:g[0]=="CUT")
    for ref,role,stroke,pen,tip in inked:
        conflict=obstruction(stroke,pen,guides,tip=tip)
        if conflict:
            code="LEADER_CUT_ENVELOPE" if conflict[0]=="CUT" else "LEADER_INK_CLEARANCE"
            issues.append([code,ref,role,*conflict])
    return dict(issues=issues, texts=len(labels), paths=len(paths), leader_segments=len(leaders))


def examine(data, expected=None):
    root = _parse(data)
    report = _diagram(root)
    if expected is None or data==expected:
        return report
    problems = report["issues"]
    wanted = _parse(expected)
    for tag in ("data-revision","data-drawing","data-source"):
        if root.get(tag)!=wanted.get(tag):
            problems.append(["STALE",tag])
    fields = {e.get("data-key"):e for e in wanted if e.get("data-key")}
    observed = set()
    for e in root.iter():
        key = e.get("data-key")
        if key is None:
            continue
        if key in observed:
            problems.append(["DUPLICATE",key])
        observed.add(key)
        if key not in fields:
            problems.append(["EXTRA",key])
            continue
        ref = fields[key]
        if ref.get("data-ref") != e.get("data-ref"):
            problems.append(["WRONG_REFERENCE",key])
        if ref.text!=e.text:
            problems.append(["BOM_MISMATCH" if key.startswith("bom.") else "CONFLICT",key])
        if any(ref.get(k)!=e.get(k) for k in ("x","y","font-size","text-anchor","transform")):
            problems.append(["LABEL_MOVED",key])
    problems.extend(["MISSING",key] for key in sorted(fields.keys()-observed))
    def anchors(tree):
        groups={}
        for line in tree.iter():
            if line.get("data-role")=="leader":
                groups.setdefault(line.get("data-ref",""),[]).append(line.get("points"))
        return groups
    original,received=anchors(wanted),anchors(root)
    for name in sorted(original.keys()|received.keys()):
        if original.get(name)!=received.get(name):
            problems.append(["LEADER_CHANGED",name])
    def structure(tree):
        return [(t.tag,t.attrib,t.text,len(t),t.tail) for t in tree.iter()]
    if any(t.tag.endswith("}text") and not t.get("data-key") for t in root.iter()):
        expected_count=sum(t.tag.endswith("}text") and not t.get("data-key") for t in wanted.iter())
        extra=sum(t.tag.endswith("}text") and not t.get("data-key") for t in root.iter())-expected_count
        if extra>0:
            problems.append(["EXTRA","unlabelled",extra])
    if structure(root)!=structure(wanted):
        problems.append(["SVG_CONTENT_CHANGED"])
    return report

