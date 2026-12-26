"""A3 vector plotting in paper millimetres, with explicit text and geometry reserves."""
from math import dist, floor, hypot, log10
from unicodedata import east_asian_width
from xml.etree.ElementTree import Element, SubElement, fromstring, tostring

from .geometry import AXES, PLANES, extent
from ..solid.spec import require


INK, BLUE, PALE, GREY, LINE = "#142d40", "#006b76", "#e7f3f2", "#4b6275", "#a5b8be"
ORANGE = "#9a3d18"


def fmt(value):
    if value == 0:
        return "0"
    if abs(value) < 1e-7:
        return f"{value:.8g}"
    return f"{value:.8f}".rstrip("0").rstrip(".")


def _width(text):
    return sum(2 if east_asian_width(c) in "WF" else 1 for c in str(text))


def _overlap(a, b, tolerance=.1):
    return (min(a[2],b[2])-max(a[0],b[0]) > tolerance and
            min(a[3],b[3])-max(a[1],b[1]) > tolerance)


def _ratio(limit):
    p = 10**floor(log10(limit))
    return max(f*p for f in (1,1.25,1.6,2,2.5,3.2,4,5,6.25,8) if f*p <= limit*(1+1e-10))


def _scale(bounds, width, height):
    return _ratio(min(width/(bounds[2]-bounds[0]), height/(bounds[3]-bounds[1])))


def _mapping(bounds, x, y, scale):
    u, v = (bounds[0]+bounds[2])/2, (bounds[1]+bounds[3])/2
    return lambda p: (x+(p[0]-u)*scale, y-(p[1]-v)*scale)


def _rect(bounds, xy):
    x, b = xy(bounds[:2])
    r, y = xy(bounds[2:])
    return [x,y,r,b]


def _points(points, xy):
    return "M"+" ".join("%.4f,%.4f" % xy(p) for p in points)


def _segment_distance(center, a, b):
    u, v = b[0]-a[0], b[1]-a[1]
    den = u*u+v*v
    t = max(0,min(1,((center[0]-a[0])*u+(center[1]-a[1])*v)/den)) if den else 0
    return dist(center,[a[0]+t*u,a[1]+t*v])


def _leader_hits(a,b,box):
    left,right = 0.,1.
    for i in range(2):
        lo,hi = box[i]-.35,box[i+2]+.35
        delta = b[i]-a[i]
        if delta:
            p,q = sorted(((lo-a[i])/delta,(hi-a[i])/delta))
            left,right = max(left,p),min(right,q)
        elif not lo <= a[i] <= hi:
            return False
    return left <= right


class Sheet:
    def __init__(self, spec, audit, kind):
        self.spec, self.audit = spec, audit
        self.labels, self.rects, self.obstacles, self.keys = [], [], [], set()
        self.svg = Element("svg", xmlns="http://www.w3.org/2000/svg", width="420mm", height="297mm",
                           viewBox="0 0 420 297")
        SubElement(self.svg,"title").text = spec["number"]+" / "+spec["title"]
        defs = SubElement(self.svg,"defs")
        pattern = SubElement(defs,"pattern",id="hatch",patternUnits="userSpaceOnUse",width="3",height="3")
        SubElement(pattern,"path",d="M0 3L3 0",stroke=BLUE,**{"stroke-width":".18"})
        self.box(0,0,420,297,"#ffffff","none")
        self.box(7,7,406,283,"none",INK,.48)
        self.box(7.3,7.3,5,23,BLUE,"none")
        self.line(7,30,413,30,INK,.42)
        self.line(7,259,413,259,INK,.42)
        self.text(17,15,"MECHRUNBOOK    /    "+kind,3.1,BLUE,True)
        self.text(17,24,spec["title"],5.8,INK,True)
        self.text(278,15,"DRAWING",2.8,GREY)
        self.text(278,24,spec["number"],4.5,INK,True)
        self.text(370,15,"REVISION",2.8,GREY)
        self.text(370,24,spec["revision"],4.5,INK,True)
        self.line(270,7,270,30)
        self.line(361,7,361,30)
        self.line(158,259,158,290)
        self.line(290,259,290,290)

    def text(self, x, y, value, size=3.1, color=INK, bold=False, anchor="start", ref=None):
        value = str(value)
        elem = SubElement(self.svg,"text",x=fmt(x),y=fmt(y),fill=color)
        elem.set("font-family","Consolas, DejaVu Sans Mono, Microsoft YaHei, monospace")
        elem.set("font-size",fmt(size))
        elem.set("text-anchor",anchor)
        if bold:
            elem.set("font-weight","bold")
        if ref:
            elem.set("data-ref",ref)
        elem.text = value
        width = _width(value)*size*.63
        start = x - (width/2 if anchor == "middle" else width if anchor == "end" else 0.)
        self.rects.append((ref or value[:40],[start,y-.89*size,start+width,y+.23*size]))

    def line(self,x,y,u,v,color=LINE,width=.24,dash=None):
        self.path(f"M{x} {y}L{u} {v}",color,width,dash)

    def path(self,d,color=INK,width=.32,dash=None,fill="none",clip=None):
        elem = SubElement(self.svg,"path",d=d,fill=fill,stroke=color)
        elem.set("stroke-width",fmt(width))
        elem.set("stroke-linejoin","round")
        elem.set("fill-rule","evenodd")
        if dash:
            elem.set("stroke-dasharray",dash)
        if clip:
            elem.set("clip-path","url(#"+clip+")")

    def box(self,x,y,width,height,fill="none",stroke=LINE,weight=.22):
        SubElement(self.svg,"rect",x=fmt(x),y=fmt(y),width=fmt(width),height=fmt(height),
                   fill=fill,stroke=stroke,**{"stroke-width":fmt(weight)})

    def circle(self,x,y,r,color=BLUE,fill="none",dash=None):
        elem = SubElement(self.svg,"circle",cx=fmt(x),cy=fmt(y),r=fmt(r),stroke=color,fill=fill)
        elem.set("stroke-width",".32")
        if dash:
            elem.set("stroke-dasharray",dash)

    def reserve(self,label,bounds):
        self.obstacles.append((label,bounds))

    def head(self,x,y,value,width):
        self.box(x,y-5,width,7,PALE,"none")
        self.text(x+2,y,value,3.1,BLUE,True)

    def draw(self, curves, xy, *, cut=False, clip=None):
        for key in ("hidden","visible"):
            if not curves[key]:
                continue
            d = " ".join(_points(line,xy)+("Z" if cut else "") for line in curves[key])
            if key == "hidden":
                self.path(d,GREY,.20,"2 1.2",clip=clip)
            else:
                self.path(d,INK,.42,fill="url(#hatch)" if cut else "none",clip=clip)

    def dimension(self,rect,axis,value,vertical=False):
        left,top,right,bottom = rect
        label = axis+" "+fmt(value)
        if vertical:
            x = left-5
            self.path(f"M{left-1} {top}H{x-1} M{left-1} {bottom}H{x-1} M{x} {top}V{bottom}",BLUE,.24)
            for y in (top,bottom):
                self.line(x-1.1,y+1.1,x+1.1,y-1.1,BLUE)
            self.text(x-2,(top+bottom)/2+1,label,2.85,BLUE,True,"end")
        else:
            y = bottom+5
            self.path(f"M{left} {bottom+1}V{y+1} M{right} {bottom+1}V{y+1} M{left} {y}H{right}",BLUE,.24)
            for x in (left,right):
                self.line(x-1.1,y+1.1,x+1.1,y-1.1,BLUE)
            self.text((left+right)/2,y+4,label,2.85,BLUE,True,"middle")

    def balloons(self,markers,anchor_x,y0,y1):
        markers.sort(key=lambda m:(m[2][1],m[2][0],m[0]))
        rect = self.obstacles[0][1]
        mid = (rect[0]+rect[2])/2
        slots = []
        for side in (False,True):
            group = [m for m in markers if (m[2][0] < mid-1) == side]
            gap = (y1-y0)/max(1,len(group))
            if gap < 9:
                self.audit.add("leader_capacity","labels",True)
            for i,marker in enumerate(group):
                y = y0+(i+.5)*gap
                if side and abs(y-(rect[1]+rect[3])/2)<8:
                    y -= min(16,gap*.33)
                slots.append((marker,[19 if side else anchor_x,y]))
        for (key,caption,start),auto in slots:
            self.keys.add(key)
            manual = self.spec["labels_mm"].get(key)
            candidates = [manual] if manual else [[auto[0],auto[1]+step] for step in
                         (0,-4,4,-8,8,-12,12,-16,16) if y0<=auto[1]+step<=y1]
            def cost(candidate):
                return sum(_leader_hits(start,candidate,box) for _,box in self.rects) + 10*sum(
                    _overlap([candidate[0]-4,candidate[1]-4,candidate[0]+4,candidate[1]+4],box)
                    for _,box in self.labels)
            pos = min(candidates or [auto],key=cost)
            if any(_leader_hits(start,pos,box) for _,box in self.rects):
                self.audit.add("leader_occlusion",key)
            x,y = pos
            radius = max(3.75,1.15*_width(caption)+1)
            boundary = [x-radius,y-radius,x+radius,y+radius]
            for name,box in self.obstacles+self.labels:
                if _overlap(boundary,box):
                    self.audit.add("balloon_occlusion",key,other=name)
            self.labels.append((key,boundary))
            self.line(*start,x,y,BLUE,.24)
            self.circle(*start,.58,BLUE,BLUE)
            self.circle(x,y,radius,BLUE,"white")
            self.text(x,y+1,caption,2.8,BLUE,True,"middle",ref="balloon."+key)
        for name in sorted(self.spec["labels_mm"].keys()-self.keys):
            self.audit.add("orphan_label",name)

    def finish(self,scope,scale,mass):
        self.text(14,269,"A3   /   mm   /   "+scope,3.25,INK,True)
        self.text(14,278,"Main view scale  "+fmt(scale)+" : 1",3.2,GREY)
        self.text(14,285,"Read dimensions. Do not scale the print.",2.95,GREY)
        self.text(165,269,"MODEL MASS   "+fmt(mass)+" kg",3.3,INK,True)
        self.line(165,276,177,276,INK,.45)
        self.text(181,277,"Visible edges",2.85,GREY)
        self.line(220,276,232,276,GREY,.25,"2 1")
        self.text(236,277,"Hidden edges",2.85,GREY)
        self.text(165,285,"Nominal geometry. Process capability pending.",2.9,GREY)
        self.text(297,278,"Design review only",3.2,ORANGE,True)
        self.text(297,285,"No production or safety release.",2.9,GREY)
        for i,(name,rect) in enumerate(self.rects):
            if rect[0]<8 or rect[1]<8 or rect[2]>412 or rect[3]>289:
                self.audit.add("text_overflow",name)
            for other,box in self.rects[:i]+self.obstacles:
                if _overlap(rect,box):
                    self.audit.add("text_occlusion",name,other=other)
        status = self.audit.status()
        self.text(297,269,"SHEET CHECK   "+status,4,BLUE if status=="PASS" else ORANGE,True)
        result = tostring(self.svg,encoding="utf-8")+b"\n"
        report = dict(paper_mm=[420,297],scale=scale,labels={key:box for key,box in self.labels},
                      geometry={key:box for key,box in self.obstacles},text_count=len(self.rects),
                      conflicts=[row for row in self.audit.issues if row["code"] in
                                 ("balloon_occlusion","leader_occlusion","text_overflow","text_occlusion")])
        return result, report


def _notes(p,spec,x,y,width,capacity):
    p.head(x,y,"TECHNICAL REQUIREMENTS",width)
    if len(spec["notes"]) > capacity:
        p.audit.add("notes_capacity","notes",True)
    for i,note in enumerate((spec["notes"] or ["Pending engineering input"])[:capacity]):
        p.text(x+2,y+8+6*i,note,2.8,GREY)


def _schedule(p,spec,measured):
    p.head(277,39,"DIMENSIONS    /    SIGNED DEVIATIONS   mm",130)
    for x,name in ((279,"REF"),(300,"TYPE"),(317,"NOMINAL"),(348,"LOWER"),(378,"UPPER")):
        p.text(x,47,name,2.75,GREY,True)
    claims = spec["dimensions"]
    if len(claims)>12:
        p.audit.add("dimension_capacity","schedule",True)
    for i,row in enumerate(claims[:12]):
        y = 54+i*6.4
        key, dev = row["ref"],row["deviations_mm"]
        p.text(279,y,key,2.9,BLUE,True)
        p.text(300,y,{"machining":"M","functional":"F","reference":"REF"}[row["role"]],2.85,GREY)
        p.text(317,y,fmt(row["nominal_mm"]),2.9,ref="dim."+key)
        if dev is None:
            p.text(348,y,"REF" if row["role"]=="reference" else "OPEN",2.8,GREY)
        else:
            for x,value in zip((348,378),dev):
                p.text(x,y,("+" if value>0 else "")+fmt(value),2.9)
        p.line(277,y+1.7,407,y+1.7,LINE,.13)
    p.text(279,133,"M machining    F functional    Cn.D diameter",2.65,GREY)
    p.head(277,142,"DATUMS AND GEOMETRIC CONTROLS   mm",130)
    p.text(279,150,"   ".join(k+" = "+v for k,v in sorted(spec["datums"].items())) or "Datums pending",3.1,BLUE,True)
    if len(spec["controls"])>4:
        p.audit.add("control_capacity","controls",True)
    for i,row in enumerate(spec["controls"][:4]):
        y = 157.5+i*7.6
        p.text(279,y,row["feature"],3,BLUE,True)
        p.box(296,y-4.8,78+len(row["datums"])*9,6.7,"none",INK)
        p.text(298,y,row["kind"].upper(),2.9)
        p.line(345,y-4.8,345,y+1.9,INK)
        p.text(348,y,fmt(row["limit_mm"]),3)
        for j,datum in enumerate(row["datums"]):
            p.line(374+9*j,y-4.8,374+9*j,y+1.9,INK)
            p.text(378.5+9*j,y,datum,3,INK,True,"middle")
    p.head(277,190,"MATERIAL AND FINISH",130)
    p.text(279,198,spec["material"] or "Material pending",3.1,INK,True)
    if len(spec["finish"])>4:
        p.audit.add("finish_capacity","finish",True)
    for i,row in enumerate(spec["finish"][:4]):
        x,y = 279+(i%2)*63,205+(i//2)*6
        p.path(f"M{x} {y-2}l1.6 2.4 3.8 -5.1h4",BLUE,.29)
        p.text(x+11,y,row["feature"]+"  Ra "+fmt(row["ra_um"])+" um",2.85)
    _notes(p,spec,277,221,130,5)


def part(spec,measured,views,cut,mass,audit):
    p = Sheet(spec,audit,"PART DRAWING")
    code = spec["views"]["primary"]
    u, v, w = PLANES[code]
    bounds = measured["bounds_mm"]
    size, round_axis = measured["size_mm"], measured["round_axis"]
    main = [bounds[i] for i in (u,v,u+3,v+3)]
    scale = _scale(main,122,73)
    xy = _mapping(main,104,89,scale)
    box = _rect(main,xy)
    p.line(270,30,270,259,INK,.34)
    p.line(7,146,270,146)
    p.line(192,30,192,259)
    p.text(14,39,"01   PRIMARY   /   "+code,3.1,GREY,True)
    p.text(186,39,"MODEL "+spec["geometry_sha256"][:14],2.75,GREY,False,"end")
    p.text(198,39,"02   ISOMETRIC",3.1,GREY,True)
    p.text(14,155,"03   SECTION A-A   /   "+AXES[v]+" = "+fmt(cut["at_mm"])+" mm",3.1,GREY,True)
    p.text(198,155,"04   DETAIL B",3.1,GREY,True)
    p.draw(views["primary"],xy)
    p.reserve("primary",box)
    if round_axis != AXES[w]:
        p.dimension(box,AXES[u],size[u])
        p.dimension(box,AXES[v],size[v],True)
    cut_y = xy([0,cut["at_mm"]])[1]
    if cut["interior"]:
        p.line(box[0]-2,cut_y,box[2]+2,cut_y,BLUE,.23,"4 1 1 1")
        for x,dx in ((box[0],-3),(box[2],3)):
            p.path(f"M{x-1} {cut_y-2}l1 2 1 -2Z",BLUE,.2,fill=BLUE)
            p.text(x+dx,cut_y-3,"A",2.7,BLUE,True,"middle")
    else:
        audit.add("cut_outside_solid","section_mm")
    markers = []
    for key,row in measured["faces"].items():
        if row["kind"]=="cylinder" and row["axis"]==AXES[w]:
            c = row["center_mm"]
            x,y = xy([c[u],c[v]])
            for a,b in ((2,0),(0,2)):
                p.line(x-a,y-b,x+a,y+b,BLUE,.21)
            r = row["diameter_mm"]*scale/2
            markers.append((key,key,(x+(-.8 if x<104 else .8)*r,y-.6*r)))
        elif row["kind"]=="cylinder":
            audit.add("axis_needs_another_view",key,True)
        elif row["kind"]=="plane" and key[-1].isdigit():
            axis = AXES.index(row["axis"])
            if axis==w:
                continue
            point = [main[0],main[1]]
            point[(u,v).index(axis)] = row["coordinate_mm"]
            markers.append((key,key,xy(point)))
    p.balloons(markers,181,53,121)
    p.text(104,142,"Location origins   "+AXES[u]+"-  /  "+AXES[v]+"-",2.75,GREY,False,"middle")
    iso = extent(views["iso"])
    p.draw(views["iso"],_mapping(iso,231,90,_scale(iso,62,81)))
    p.reserve("isometric",[198,48,264,133])
    section = views["section"]
    if section["visible"]:
        bounds2 = extent(section)
        s = _scale(bounds2,122,65)
        coord = _mapping(bounds2,104,201,s)
        box2 = _rect(bounds2,coord)
        p.reserve("section",box2)
        p.draw(section,coord,cut=True)
        if abs(size[w]-(bounds2[3]-bounds2[1])) < 1e-6:
            p.dimension(box2,AXES[w],size[w],True)
        levels = [key for key in measured["faces"] if key[0]==AXES[w] and key[-1].isdigit()]
        for i,key in enumerate(levels):
            value = measured["faces"][key]["coordinate_mm"]
            found = [point for line in section["visible"] for point in line if abs(point[1]-value)<1e-6]
            if not found:
                audit.add("level_not_visible_in_section",key,True)
                continue
            hit = coord(max(found))
            y = 180+10*i
            p.circle(*hit,.6,BLUE,BLUE)
            p.line(*hit,169,y-1,BLUE)
            p.text(171,y,key,3,BLUE,True)
        p.text(14,251,"Scale "+fmt(s)+" : 1     Cut area "+fmt(cut["area_mm2"])+" mm2",3,GREY)
    else:
        audit.add("empty_section","section_mm")
        p.text(14,200,"No section material",3.4,ORANGE,True)
    detail = spec["views"]["detail"]
    center, radius = detail["center_mm"],detail["radius_mm"]
    detail_scale = 29/radius
    if detail_scale <= scale or not any(_segment_distance(center,a,b) < radius
            for line in views["primary"]["visible"] for a,b in zip(line,line[1:])):
        audit.add("empty_or_unmagnified_detail","detail")
    else:
        p.circle(*xy(center),radius*scale,BLUE,"none","1.25 1")
        cx,cy = xy(center)
        p.line(cx,48,cx,cy-radius*scale,BLUE,.22,"1.25 1")
        p.text(cx,47,"B",3,BLUE,True,"middle")
    clip = SubElement(p.svg,"clipPath",id="detail")
    SubElement(clip,"circle",cx="231",cy="202",r="29")
    p.draw(views["primary"],lambda t:(231+(t[0]-center[0])*detail_scale,
                                      202-(t[1]-center[1])*detail_scale),clip="detail")
    p.circle(231,202,29)
    p.reserve("detail",[202,173,260,231])
    p.text(231,241,"B   "+fmt(round(detail_scale,4))+" : 1",3,BLUE,True,"middle")
    p.text(231,249,"Center "+fmt(center[0])+" / "+fmt(center[1]),2.65,GREY,False,"middle")
    _schedule(p,spec,measured)
    blob, layout = p.finish(code+"  |  "+AXES[w]+" normal",scale,mass)
    values = [t.text for t in fromstring(blob).iter() if t.get("data-ref","").startswith("dim.")]
    require(values == [fmt(r["nominal_mm"]) for r in spec["dimensions"][:12]], "dimension text mismatch")
    return blob, dict(layout,section=cut,detail_scale=detail_scale)


def assembly(spec, measured, views, ledger, parts, catalog, audit):
    p = Sheet(spec,audit,"ASSEMBLY DRAWING")
    code = measured["primary"]
    u,v,w = PLANES[code]
    bounds = measured["bounds_mm"]
    main = [bounds[i] for i in (u,v,u+3,v+3)]
    scale = _scale(main,167,80)
    xy = _mapping(main,129,91,scale)
    box = _rect(main,xy)
    p.line(249,30,249,259,INK,.34)
    p.line(7,151,249,151)
    p.text(14,39,"01   ARRANGEMENT   /   "+code+"    AT JOINT ZERO",3.2,GREY,True)
    p.text(14,160,"02   ISOMETRIC   /   STATIC CONFIGURATION",3.2,GREY,True)
    p.draw(views[code],xy)
    p.reserve("assembly",box)
    p.dimension(box,AXES[u],measured["size_mm"][u])
    p.dimension(box,AXES[v],measured["size_mm"][v],True)
    markers = []
    for name,item in ledger["instances"].items():
        center = item["centroid_mm"]
        markers.append((name,str(catalog[item["part"]]["item"]),xy([center[u],center[v]])))
    p.balloons(markers,233,48,139)
    iso = extent(views["iso"])
    p.draw(views["iso"],_mapping(iso,127,207,_scale(iso,210,72)))
    p.reserve("isometric",[19,168,237,247])
    p.head(255,39,"PARTS LIST   /   REBUILT FROM OCCURRENCES",152)
    for x,title in ((257,"IT"),(268,"PART"),(314,"DRAWING / REV"),(359,"QTY"),(374,"TOTAL kg")):
        p.text(x,48,title,2.95,GREY,True)
    if len(catalog) > 8:
        audit.add("bill_capacity","bom",True)
    for i,(name,row) in enumerate(list(catalog.items())[:8]):
        y = 56+8*i
        p.text(257,y,row["item"],3,BLUE,True)
        p.text(268,y,name,2.9)
        p.text(314,y,parts[name]["number"]+" / "+parts[name]["revision"],2.9)
        p.text(359,y,row["quantity"],3)
        p.text(374,y,fmt(row["mass_kg"]),3)
        p.line(255,y+2,407,y+2,LINE,.16)
    p.head(255,125,"INSTANCE ORIGINS   /   "+ledger["frame"]+"   mm",152)
    for x,title in ((257,"IT"),(268,"INSTANCE"),(316,"X"),(346,"Y"),(376,"Z")):
        p.text(x,134,title,2.95,GREY,True)
    if len(ledger["instances"])>9:
        audit.add("placement_capacity","placements",True)
    for i,(name,item) in enumerate(sorted(ledger["instances"].items())[:9]):
        y = 142+7.3*i
        p.text(257,y,catalog[item["part"]]["item"],3,BLUE,True)
        p.text(268,y,name,2.9)
        for x,value in zip((316,346,376),item["xyz_mm"]):
            p.text(x,y,fmt(value),2.9)
        p.line(255,y+2,407,y+2,LINE,.15)
    _notes(p,spec,255,213,152,6)
    return p.finish(code+"  |  "+AXES[w]+" normal",scale,ledger["mass_kg"])

