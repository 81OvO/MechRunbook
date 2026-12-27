"""A3 at 1:1. Generate the visible labels and their semantic references together."""
from html import escape
from .model import layout


def drawings(request):
    m,c = request["model"],request["checks"]
    r = layout(request)
    L,W,t,a,h,b = (m[k+"_mm"] for k in ("length","width","gauge","foot_width","foot_height","bolt_y"))
    u,H,F = m["home_mm"],m["ram_height_mm"],m["hole_mm"]/2
    s = (L-a)/2
    page,labels,paper = {},[],{}
    records = dict(revision=m["revision"],source_sha256=r["input_sha256"],annotations=labels,paper=paper)
    ink,accent,grey = "#183244","#08695f","#557384"
    def text(x,y,value,size=3.5,anchor="start",color=ink,bold=400,key=None,ref=None):
        if key:
            labels.append(dict(key=key,feature=ref,text=value))
        attr = f' id="{key}" data-ref="{ref}"' if key else ""
        out.append(f'<text{attr} x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
                   f'fill="{color}" font-weight="{bold}">{escape(str(value))}</text>')
    def line(x,y,X,Y,dash="",color=ink,w=.28,name=None):
        if name:
            group["protected_mm"][name] = [x,y,X,Y]
        attr = f' stroke-dasharray="{dash}"' if dash else ""
        out.append(f'<path d="M{x} {y}L{X} {Y}" stroke="{color}" stroke-width="{w}"{attr}/>')
    def rect(x,y,w,h,fill="none",stroke=ink):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" stroke-width=".42"/>')
    def circle(x,y,R,fill="none"):
        out.append(f'<circle cx="{x}" cy="{y}" r="{R}" fill="{fill}" stroke="{ink}" stroke-width=".4"/>')
    def start(n,title):
        out.clear()
        out.append('<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" viewBox="0 0 420 297" '
                   'font-family="Arial, sans-serif"><defs><pattern id="h" width="3" height="3" '
                   'patternTransform="rotate(35)" patternUnits="userSpaceOnUse">'
                   '<path d="M0 0V3" stroke="#668392" stroke-width=".38"/></pattern></defs>')
        rect(0,0,420,297,"white","white")
        rect(8,8,404,281)
        text(17,23,title,6.5,bold=700)
        text(400,22,f"DESIGN REVIEW     /     {n}   OF   2",4,"end",accent,700)
        line(8,30,412,30)
        line(8,268,412,268)
        line(256,30,256,268)
        text(17,277,"REV   "+m["revision"],4,bold=700,key="rev"+n,ref="model.revision")
        text(17,284,"SOURCE   "+r["input_sha256"][:24],3,color=grey)
        text(157,281,"A3    /    1 : 1    /    mm",4)
        text(400,281,"REVIEW ONLY     •     DO NOT MACHINE",4,"end",accent,700)
        paper[n] = dict(boxes_mm={},leaders_mm={},protected_mm={},gap_mm=.7)
        return paper[n]
    def finish(name):
        page[name] = ("\n".join(out)+"\n</svg>\n").encode()
    def notes(y,head,rows):
        line(264,y-7,404,y-7,color=grey)
        text(265,y,head,3.7,color=accent,bold=700)
        for i,(key,ref,value) in enumerate(rows):
            text(265,y+8*(i+1),value,3.55,key=key,ref=ref)
    def dimension(x,y,X,Y):
        line(x,y,X,Y)
        for p,q,sign in ((x,y,1),(X,Y,-1)):
            for d in (-.7,.7):
                line(p,q,p+(sign*3 if x!=X else d),q+(sign*3 if y!=Y else d))
    out=[]
    group = start("01","01    /    BRIDGE PLATE    +    FOOT INTERFACE")
    cx,cy = 130,105
    left,right,top,bottom = cx-L/2,cx+L/2,cy-W/2,cy+W/2
    text(17,42,"PLAN     /     +Z",3.5,color=grey,bold=700)
    rect(left,top,L,W)
    circle(cx,cy,F)
    line(cx-18,cy,cx+18,cy,"6 1 1 1",grey)
    line(cx,cy-18,cx,cy+18,"6 1 1 1",grey)
    for x,y in r["bolt_xy_mm"]:
        px,py=cx+x,cy-y
        for radius in [3.3,5.5]:
            circle(px,py,radius)
        line(px,py-8,px,py+8,"5 1 1 1",grey)
        line(px-8,py,px+8,py,"5 1 1 1",grey)
    for x in (left,right):
        line(x,bottom+1,x,168)
    dimension(left,164,right,164)
    text(cx,161,f"{L:g} ±0.10",3.8,"middle",key="length",ref="Bridge.blank.X")
    for y in (top,bottom):
        line(24,y,left-1,y)
    dimension(27,top,27,bottom)
    text(24,cy+1,f"{W:g}",3.8,"end",key="width",ref="Bridge.blank.Y")
    line(left-6,cy-b,right+6,cy-b,"10 2 2 2",accent)
    for xx in (left-9,right+9):
        text(xx,cy-b+1.3,"D",4,"middle",accent,700)
    text(cx,top-4,"B",4,"middle",accent,700)
    text(left-5,cy+2,"C",4,"middle",accent,700)
    text(17,184,"D–D     /     THROUGH THE TWO +Y COUNTERBORES",3.5,color=grey,bold=700)
    base=231
    rect(left,base-t,L,t,"url(#h)")
    for xx in (cx-s,cx+s):
        out.append(f'<path d="M{xx-5.5} {base-t}h11v6.5h-2.2V{base}h-6.6V{base-t+6.5}h-2.2z" fill="white" stroke="{ink}" stroke-width=".4"/>')
        line(xx,base-t-5,xx,base+4,"6 1 1 1",grey)
    for y,name in [(base-t,"top"),(base,"datum")]:
        line(right+1,y,248,y,name=name)
    dimension(238,base-t,238,base)
    # Carry the tolerance above the extension lines, even on thin stock.
    ty = base-t-7
    label = f"{t:g} ±{c['thickness_tol_mm']:g}"
    text(238,ty,label,3.8,"middle",key="thickness",ref="Bridge.blank.Z")
    group["boxes_mm"]["thickness"]=[219,ty-4,257,ty+1]
    line(238,ty+1.6,238,base-t)
    line(cx,base,cx,base+8)
    rect(cx-4,base+8,8,7)
    text(cx,base+13,"A",3.7,"middle",accent,700)
    text(17,259,"A   LOWER FACE       B   +Y EDGE FACE       C   −X EDGE FACE       •       XY FROM C AND B, INWARD",3.45)
    notes(45,"01    /    PLATE   •   BASIC COORDINATES",[
        ("bore","Bridge.centre",f"Ø{2*F:g} ±{c['hole_tol_mm']:g} THRU     X {L/2:g}    Y {W/2:g}"),
        ("xy","Bridge.pattern",f"4 POS    X {a/2:g} / {L-a/2:g}     Y {W/2-b:g} / {W/2+b:g}"),
        ("clear","Bridge.through","4 × Ø6.6 +0.10/0 THRU"),
        ("counterbore","Bridge.spot","4 × Ø11 +0.10/0    DEPTH 6.5 ±0.10 FROM TOP"),
        ("position","Bridge.pattern","ALL AXES    POSITION Ø0.15   | A | B | C"),
        ("edge","Bridge.blank",f"WIDTH ±0.10    /    DEBURR 0.1–0.3")])
    notes(112,"02    /    SURFACES   •   PROPOSED",[
        ("flat","Bridge.bottom",f"A    FLATNESS {c['flatness_mm']:g}"),
        ("parallel","Bridge.top",f"TOP    PARALLELISM {c['parallelism_mm']:g}    | A"),
        ("finish","Bridge.top",f"TOP    Ra {c['roughness_um']:g} µm"),
        ("stock","Bridge.blank",f"STEEL ASSUMED    {c['steel_kg_m3']:g} kg/m³   /   GRADE TBD")])
    notes(162,"03    /    2 FEET   •   INTERFACE PER FOOT",[
        ("feet","Foot.support",f"{a:g} × {W:g} × {h:g}   /   X,Y,Z    ±0.10"),
        ("footxy","Foot.thread",f"X {a/2:g}    Y {W/2-b:g} / {W/2+b:g}   FROM −X, +Y"),
        ("tap","Foot.thread","2 × M6 × 1    FULL THREAD DEPTH 16 ±0.30"),
        ("pilot","Foot.pilot","PILOT Ø5    DEPTH 20 ±0.30    FROM SEAT"),
        ("align","Foot.thread","POSITION Ø0.15   | SEAT | +Y | −X")])
    notes(220,"04    /    INSPECTION   •   EACH PART",[
        ("inspect","Bridge.pattern","CMM   DATUMS, XYZ, AXES, FORM AND STEPS"),
        ("gauge","Foot.thread","PLUG AND THREAD GAUGES   /   CHECK DEPTH"),
        ("texture","Bridge.top","PROFILOMETER ON BEARING FACE"),
        ("hold","Foot.support","HOLD   MATERIAL, COATING AND THREAD CLASS")])
    finish("plate.svg")

    group = start("02","02    /    GUIDED HEAD    +    BOLTED SEAT")
    text(17,42,"SECTION X = 0     /     LOOKING ALONG +X     /     HOME",3.5,color=grey,bold=700)
    center,ground=121,245
    yy = ground-h-t
    crown = ground-u-H
    sleeve = crown+m["sleeve_length_mm"]
    rr = m["ram_od_mm"]/2
    inner,outer = (m[k+"_mm"]/2 for k in ("ring_id","ring_od"))
    cap,so,si = m["cap_mm"],m["sleeve_od_mm"]/2,rr+m["sleeve_clearance_mm"]/2
    hatch="url(#h)"
    rect(center-W/2,crown-cap,W,cap,hatch)
    rect(center-rr,crown,2*rr,H,"#e0eaed")
    for sign in (-1,1):
        rect(center+(si if sign>0 else -so),crown,so-si,sleeve-crown,hatch)
        rect(center+(inner if sign>0 else -outer),yy-m["ring_height_mm"],outer-inner,m["ring_height_mm"],hatch)
        rect(center+(F if sign>0 else -W/2),yy,W/2-F,t,hatch)
        rect(center+(0 if sign>0 else -W/2),yy+t,W/2,h,"none","white")
    # Both feet lie outside this cut. Only show their projection.
    line(center-W/2,ground,center+W/2,ground,"3 1")
    for z in (center-W/2,center+W/2):
        line(z,ground,z,yy+t,"3 1")
    line(center,crown-cap-3,center,ground+4,"8 2 1 2",grey)
    for name,low,high,width in [("ring",yy-m["ring_height_mm"],yy,outer),
                               ("plate",yy,yy+t,W/2),("sleeve",crown,sleeve,so)]:
        for side in (-1,1):
            edge=center+side*width
            group["protected_mm"][name+str(side)] = [edge,low,edge,high]
        group["protected_mm"][name+".base"] = [center-width,high,center+width,high]
    def bubble(i,x,y,x1,y1,component):
        circle(x,y,5,"white")
        text(x,y+1.3,str(i),3.8,"middle",key="item"+str(i),ref=component)
        xx=x+(5 if x1>x else -5)
        line(xx,y,x1,y1,color=accent)
        circle(x1,y1,.55,accent)
        group["leaders_mm"][str(i)]=[xx,y,x1,y1]
    bubble(1,43,ground-h/2,center-W/2,ground-h/2,"Foot")
    bubble(2,43,yy+t/2,center-W/2,yy+t/2,"Bridge")
    bubble(3,43,crown+7,center-so,crown+7,"Guide")
    bubble(4,43,yy-m["ring_height_mm"]/2,center-outer,yy-m["ring_height_mm"]/2,"Ring")
    bubble(5,207,ground-u-2,center+rr,ground-u-2,"Ram")
    line(223,ground-u,244,ground-u)
    line(223,yy-m["ring_height_mm"],244,yy-m["ring_height_mm"])
    dimension(238,ground-u,238,yy-m["ring_height_mm"])
    text(234,ground-u+r["reach_mm"]/2+1,f'{r["reach_mm"]:g}',3.8,"end",key="contact",ref="Ram.face")
    text(17,259,"01   PROJECTED FEET, DASHED     /     UPRIGHTS OUTSIDE CUT     /     06   SEE DETAIL AT RIGHT",3.45)
    notes(45,"01    /    BILL OF MATERIALS    •    QTY    /    kg TOTAL",[
        ("bom"+str(i),k,f"{i:02d}    {k.upper()}    × {r['parts'][k]['qty']}     /     {r['parts'][k]['subtotal_kg']:.5f}")
        for i,k in enumerate(("Foot","Bridge","Guide","Ring","Ram","M6"),1)])
    notes(113,"02    /    EMPTY STROKE AND LOAD",[
        ("travel","Ram.limit",f"TRAVEL {m['stroke_mm']:g}    /    MIN RESERVE {r['reserve_mm']:.3f}"),
        ("load","Ring.base",f"TEST {request['force_N']:g} N    /    REACT INTO THE SEAT"),
        ("fastener","M6.shank",f"M6 × 25    /    PRELOAD {request['preload_N']:g} N EACH"),
        ("engage","Foot.thread","ENGAGEMENT %.3f TO %.3f" % tuple(r["engagement_mm"])),
        ("tool","M6.head",f"DRIVER Ø{request['tool_od_mm']:g}   /   BEFORE GUIDE ASSEMBLY")])
    text(265,172,"03    /    SCREW SECTION    •    THREAD ENVELOPE",3.7,color=accent,bold=700)
    bolt,seat=321,194
    for sign in [-1,1]:
        xx=bolt+sign*a/2
        rect(min(xx,bolt+sign*3.3),seat,a/2-3.3,t-6.5,hatch)
        rect(min(xx,bolt+sign*5.5),seat-6.5,a/2-5.5,6.5,hatch)
        rect(min(xx,bolt+sign*3),seat+t-6.5,a/2-3,16,hatch)
        rect(min(xx,bolt+sign*2.5),seat+t+9.5,a/2-2.5,4,hatch)
    rect(bolt-a/2,seat+t+13.5,a,2.5,hatch)
    rect(bolt-5,seat-6,10,6,"#dcece7")
    rect(bolt-3,seat,6,25,"#dcece7")
    bubble(6,361,177,bolt,seat-6,"M6")
    text(265,253,"CHECK HEAD RECESS, DEPTH AND RESIDUAL PRELOAD.",3.55)
    text(265,261,"NO THREAD OR GRIP STRENGTH APPROVAL.",3.55)
    finish("assembly.svg")
    return records,page
