"""Derived section through both support centres, plus the edited plate plan."""
from .design import validate


def sheet(request, report):
    p = validate(request["model"])
    c = request["checks"]
    f = lambda x: format(x, ".6g")
    L, W, a, h, t = [p[k] for k in ("length","width","foot_width","foot_height","gauge")]
    home = report["home_mm"]
    z = h+t
    top = home+p["ram_height"]
    band = top-p["sleeve_length"]
    d, r = p["ram_od"]/2, p["hole"]/2
    colors = ["#86a5bd", "#eab763", "#63c3b1", "#7bade6", "#b6bece"]
    parts = list(report["parts"])
    elems = ['<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="960" viewBox="0 0 1440 960">',
             '<rect width="1440" height="960" fill="#fff"/>',
             '<defs><marker id="a" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto-start-reverse">'
             '<path d="M0 0 6 3 0 6z" fill="#33526a"/></marker>']
    add = elems.append
    for i, color in enumerate(colors):
        add(f'<pattern id="p{i}" width="9" height="9" patternUnits="userSpaceOnUse" '
            f'patternTransform="rotate({45 if i%2 else -45})"><rect width="9" height="9" fill="{color}" '
            'fill-opacity=".32"/><path d="M0 0V9" stroke="'+color+'" stroke-width="2.6"/></pattern>')
    add('</defs><g font-family="Arial, sans-serif" fill="#142f47">')

    def text(x,y,value,size=18,anchor="start",color="#142f47",weight=400):
        add(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
            f'fill="{color}" font-weight="{weight}">{value}</text>')

    def line(x,y,u,v,dash="",arr=False,w=1.3):
        extra = ' marker-start="url(#a)" marker-end="url(#a)"' if arr else ""
        if dash:
            extra += f' stroke-dasharray="{dash}"'
        add(f'<path d="M{x} {y}L{u} {v}" stroke="#33526a" stroke-width="{w}"{extra}/>')

    def box(x,y,b,q,color,stroke="none"):
        add(f'<rect x="{x}" y="{y}" width="{b}" height="{q}" fill="{color}" stroke="{stroke}" stroke-width="1.8"/>')

    def leader(k,x,y,bx,by):
        ex = bx + (32 if bx < x else -32)
        add(f'<path d="M{x} {y}L{ex} {by}H{bx}" fill="none" stroke="#142f47" stroke-width="1.5"/>')
        add(f'<circle cx="{x}" cy="{y}" r="3" fill="#142f47"/><circle cx="{bx}" cy="{by}" r="15" fill="#142f47"/>')
        text(bx,by+6,k+1,17,"middle","#fff",600)

    box(0,0,1440,88,"#142f47")
    text(42,54,"Bearing bridge   /   design review",32,color="#fff",weight=600)
    text(1398,52,report["revision"]+"   ·   mm   /   kg   ·   NTS",20,"end","#fff")
    line(735,110,735,887)
    text(42,137,"01     Centre section   ·   unloaded home",21,weight=600)
    text(774,137,"02     Bridge   ·   plan",21,weight=600)
    S = min(470/L, 500/(top+p["cap"]))
    X = lambda x: 364+S*x
    Y = lambda y: 674-S*y
    def section(k,x,y,b,q):
        box(X(x),Y(y+q),b*S,q*S,f"url(#p{k})","#24394b")
    for sign in (-1,1):
        def pair(k,x0,x1,y0,y1):
            section(k, x0 if sign>0 else -x1, y0, x1-x0, y1-y0)
        pair(0,L/2-a,L/2,0,h)
        pair(1,r,L/2,h,z)
        pair(2,p["ring_id"]/2,p["ring_od"]/2,z,z+p["ring_height"])
        pair(4,L/2-a,L/2,z,top)
        pair(4,d+p["sleeve_clearance"]/2,p["sleeve_od"]/2,band,top)
    section(3,-d,home,d*2,p["ram_height"])
    section(4,-L/2,top,L,p["cap"])
    line(364,Y(top+p["cap"])-11,364,697,"20 4 3 4")
    leader(4,X(a/2-L/2),Y((top+z)/2),79,278)
    leader(3,X(0),Y((home+top)/2),644,320)
    leader(2,X(-(p["ring_id"]+p["ring_od"])/4),Y(z+p["ring_height"]/2),79,457)
    leader(1,X((p["ring_od"]+L)/4),Y(h+t/2),644,549)
    leader(0,X((a-L)/2),Y(h/2),79,637)
    line(X(-L/2),680,X(-L/2),726)
    line(X(L/2),680,X(L/2),726)
    line(X(-L/2),713,X(L/2),713,arr=True)
    text(364,741,f(L),17,"middle")
    text(42,778,"03     Travel budget   ·   fixed home Z "+f(home),20,weight=600)
    for i,(name,row) in enumerate(report["cases"].items()):
        x=42+i*226
        text(x,813,name.upper()+"   /   "+f(row["travel_mm"])+" mm",15,weight=600)
        text(x,843,"Reach   "+f(row["to_contact_mm"]),17)
        text(x,871,"Reserve   "+f(row["reserve_mm"]),17,color="#98450d" if row["issues"] else "#086355")
    scale = min(409/L,186/W)
    A, B, U, V = 1056-L*scale/2, 296-W*scale/2, L*scale, W*scale
    box(A,B,U,V,"#fdf6e7","#24394b")
    add(f'<circle cx="1056" cy="296" r="{r*scale}" fill="white" stroke="#24394b" stroke-width="2"/>')
    line(A-12,296,A+U+12,296,"18 4 3 4")
    line(1056,B-12,1056,B+V+12,"18 4 3 4")
    line(A,165,A,B-3)
    line(A+U,165,A+U,B-3)
    line(A,174,A+U,174,arr=True)
    text(1056,165,f(L),17,"middle")
    for y in (B,B+V):
        line(801,y,A-3,y)
    line(811,B,811,B+V,arr=True)
    text(798,302,f(W),17,"end")
    line(1056+.7071*r*scale,296-.7071*r*scale,1275,238)
    text(1291,235,"Ø"+f(2*r),18,weight=600)
    text(1291,262,"±"+f(c["hole_tol_mm"]),16)
    text(1291,286,"THRU",15)
    text(774,429,"Plate   "+f(t)+" ±"+f(c["thickness_tol_mm"])+"     /     Datum A on underside     /     Steel "+f(c["steel_kg_m3"])+" kg/m³",17)
    text(774,461,"A flatness "+f(c["flatness_mm"])+"     /     Top parallel to A "+f(c["parallelism_mm"])+"     /     Top Ra "+f(c["roughness_um"])+" µm",17)
    line(774,486,1398,486)
    text(774,527,"04     Assembly   ·   nominal blanks",21,weight=600)
    for x,v in [(774,"ITEM"),(867,"PART"),(1102,"QTY"),(1212,"VOLUME / EA"),(1355,"kg")]:
        text(x,571,v,14,weight=600)
    for i,name in enumerate(parts):
        row=report["parts"][name]
        y=612+44*i
        box(774,y-16,18,18,colors[i])
        text(812,y,i+1)
        text(867,y,name)
        text(1122,y,row["qty"],anchor="middle")
        text(1300,y,format(row["volume_mm3"],".1f"),anchor="end")
        text(1385,y,format(row["subtotal_kg"],".3f"),anchor="end")
    line(774,812,1398,812)
    text(774,851,"Incl. test ring   /   volumes in mm³",17)
    text(1385,851,format(report["total_kg"],".3f")+" kg",20,"end",weight=600)
    box(0,902,1440,58,"#edf2f5")
    text(42,937,"Proposed stroke is a calculation only. Dimensions and face requirements are design assumptions. No release.",17)
    text(1398,937,report["input_sha256"][:16],16,"end")
    add("</g></svg>")
    return ("\n".join(elems)+"\n").encode()
