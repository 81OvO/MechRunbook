"""Third-angle review sheet with geometric associations and signed design deviations."""
from .intent import AXES, axis, number, width
from .layout import CELLS, TITLES, View, place, scale, targets
from .paper import GREY, INK, OCHRE, TEAL, Paper, rect
from ..solid.spec import require


def frame(paper,request,ratio,source):
    paper.path("FRAME",rect(10,10,584,410))
    paper.line("FRAME",441,10,441,365)
    paper.line("FRAME",10,365,584,365)
    paper.line("GRID",225,10,225,365)
    paper.line("GRID",10,187.5,441,187.5)
    for x in (223,331,441,522):
        paper.line("FRAME",x,365,x,410)
    assembly = "instances" in request
    part = next(iter(request["parts"].values()))
    typ = "ASSEMBLY" if assembly else "PART"
    paper.text(17,375,"MECHRUNBOOK    /    "+typ+"    /    DESIGN REVIEW",3.6,"start",TEAL,True)
    paper.text(17,391,request["title"],6.9,"start",INK,True,"title",request["drawing"])
    paper.text(17,403,"NOT FOR PRODUCTION   /   VERIFY PROCESS AND INSPECTION PLAN",3.5,"start",OCHRE,True)
    paper.text(230,375,"DRAWING",3.3,"start",GREY)
    paper.text(230,391,request["drawing"],5.8,"start",INK,True,"drawing",source)
    paper.text(230,403,"INPUT   "+source[:16].upper(),3.3,"start",GREY)
    paper.text(338,375,"REVISION",3.3,"start",GREY)
    paper.text(338,391,request["revision"],6,"start",INK,True,"revision",source)
    paper.text(338,403,"MATERIAL    "+("SEE BOM" if assembly else part.get("material","UNSPECIFIED")),
               3.7,"start",INK,True,"material",source)
    scale_label = number(ratio)+" : 1" if ratio>=1 else "1 : "+number(1/ratio)
    paper.text(448,375,"DRAWING SCALE",3.3,"start",GREY)
    paper.text(448,391,scale_label,5.8,"start",INK,True)
    paper.text(448,403,"THIRD ANGLE",3.6,"start",GREY,True)
    paper.text(529,375,"SHEET   1 / 1",3.3,"start",GREY)
    paper.text(529,391,"A2",6,"start",INK,True)
    paper.text(529,403,"UNITS   mm",3.6,"start",GREY,True)


def deviation(row):
    if row["kind"]=="slot_radius":
        return "REF  WIDTH / 2"
    a,b = row["tolerance_mm"]
    if a==-b:
        return "±"+number(b)
    def signed(v):
        return ("+" if v>0 else "")+number(v)
    return signed(a)+" / "+signed(b)


def dim_value(row):
    if row["kind"]=="slot_radius":
        return "2× R"+number(row["nominal_mm"])
    repeated = len(row["targets"])
    prefix = ((str(repeated)+"× " if repeated>1 else "")+"Ø") if row["kind"]=="diameter" else ""
    return prefix+number(row["nominal_mm"])


def schedule(p,request,bom,dims,labels,section,issues,pending):
    y=21.
    def header(heading):
        nonlocal y
        p.text(447,y,heading,4,"start",TEAL,True)
        y+=3
        p.line("FRAME",441,y,584,y)
        y+=7
    def record(content,key="",ref="",bold=False):
        nonlocal y
        require(width(content)<=58,"register entry too long")
        p.text(447,y,content,3.45,"start",INK if not bold else GREY,bold,key,ref)
        y+=7
    if "instances" in request:
        header("BILL OF MATERIALS")
        if len(bom)>29:
            columns=(len(bom)+1)//2
            for i,r in enumerate(bom):
                x=446+69*(i//columns)
                n=i%columns
                if not n:
                    p.text(x,y,"ITEM  PART NUMBER             QTY",2.95,"start",GREY,True)
                name=r["part"]
                padded=name+" "*(24-width(name))
                row=f"{r['item']:>3}   {padded}{r['quantity']:>4}"
                p.text(x,y+6*(n+1),row,2.95,"start",INK,False,"bom."+str(r["item"]),name)
            y+=6*(columns+1)+5
        else:
            record("ITEM  PART NUMBER                QTY   MATERIAL",bold=True)
            for r in bom:
                name = r["part"]
                padded = name+" "*(25-width(name))
                row = f"{r['item']:>3}   {padded}{r['quantity']:>5}   {r['material']}"
                record(row,"bom."+str(r["item"]),name)
        y+=4
    if dims:
        header("DESIGN DIMENSIONS   /   mm")
        record("KEY        NOMINAL          DEVIATIONS        REF.",bold=True)
    for i,row in enumerate(dims):
        ident = row["id"]
        reference = row["axis"]
        if row["kind"]!="span":
            reference = ("/".join(labels[k] for k in row["targets"][:3])
                         +("+" if len(row["targets"])>3 else ""))
        value = dim_value(row)
        content = (ident+" "*(11-width(ident))+value+" "*max(1,17-width(value))+
                   deviation(row)+" "*max(1,18-width(deviation(row)))+reference)
        record(content,"spec."+str(i),row["id"]+"."+row["kind"]+"."+"/".join(row["targets"]))
    if labels:
        y+=4
        header("FEATURES   /   Ra in µm")
        record("KEY   TARGET           SURFACE     DATUM   Ra",bold=True)
        for name,symbol in labels.items():
            f = request["features"][name]
            face = ("PLANE" if f["kind"]=="plane" else "SLOT THRU" if f["kind"]=="slot"
                    else "BORE" if f["side"]=="internal" else "OD")
            text = (f"{symbol:<6}"+name+" "*(17-width(name))+f"{face+' '+f['axis']:<12}"+
                    f"{f.get('datum','-'):<8}"+(number(f["ra_um"]) if "ra_um" in f else "-"))
            record(text,"surface."+symbol,name)
    controls = request.get("controls",[])
    if controls:
        y+=4
        header("GEOMETRIC REQUIREMENTS   /   mm")
        for i,c in enumerate(controls):
            row = (labels[c["feature"]]+"   |  "+c["kind"].upper()+"  |  "+number(c["mm"])+
                   ("  |  "+"  |  ".join(c["datums"]) if c["datums"] else ""))
            p.path("GRID",rect(445,y-4.5,580,y+1.5))
            record(row,"control."+str(i),c["feature"])
    if request.get("notes"):
        y+=4
        header("TECHNICAL NOTES")
        for i,note in enumerate(request["notes"],1):
            record(f"{i:02}. "+note,"note."+str(i),"technical")
    require(y<=335,"register full, use a separate detail drawing or split the assembly")
    p.line("FRAME",441,337,584,337)
    p.text(447,345,"A–A    "+section["axis"]+" = "+number(section["at_mm"])+" mm",3.4,"start",OCHRE,True,
           "section","A-A")
    p.text(447,353,"CUT AREA    "+number(round(section["area_mm2"],4))+" mm²",3.4,"start",GREY)
    status = "INPUT CONFLICT" if issues else "CHECK OPEN ITEMS" if pending else "REVIEW AGAINST MODEL"
    p.text(447,361,status,3.3,"start",OCHRE,True)


def draw(request,source,bodies,bounds,found,dims,bom,issues,pending,inventory):
    from . import brep
    from .visibility import Visibility
    spec = request.get("section")
    if not spec:
        hole = next((r for r in found.values() if r.get("side")=="internal"),None)
        code = "XZ" if not hole or hole["axis"]!="Y" else "XY"
        w = brep.PLANES[code][2]
        at = hole["center_mm"][w] if hole else (bounds[w]+bounds[w+3])/2
    else:
        w = axis(spec["axis"])
        code = next(k for k,p in brep.PLANES.items() if p[2]==w)
        at = spec["at_mm"]
    ratio=scale(bounds,code)
    for key,row in found.items():
        if row["kind"]=="slot" and row["width_mm"]*ratio<1.5:
            pending.append(["SMALL_FEATURE",key])
        if row["kind"]=="cylinder" and row["diameter_mm"]*ratio<1.5:
            pending.append(["SMALL_FEATURE",key])
    error=max(1e-7,.025/ratio)
    p=Paper(request,source)
    frame(p,request,ratio,source)
    views,report={},{}
    for name,title in TITLES.items():
        view=views[name]=View(p,name,name,bounds,ratio)
        x,y,_,_=view.cell
        p.text(x+6,y+9,title,3.55,"start",GREY,True)
        paths,report[name]=brep.projection(bodies,name,bounds,error)
        for key,lines in paths["hidden"].items():
            for line in lines:
                p.path("HIDDEN",[view.xy(pt) for pt in line],key)
        view.outline(paths["visible"])
        for row in found.values():
            if row["kind"]=="cylinder":
                view.centre(row)
            if row["kind"]=="slot" and row["axis"] not in name:
                view.slot_axes(row)
    contours,section=brep.section(bodies,code,at,bounds,error)
    section_view=views["AA"]=View(p,"AA",code,bounds,ratio)
    section_view.outline(contours,True)
    if not contours:
        pending.append(["EMPTY_CUT"])
    if section["tangent_instances"]:
        pending.append(["TANGENT_CUT",section["tangent_instances"]])
    x,y,_,_=CELLS["AA"]
    p.text(x+6,y+9,"04   SECTION A–A  /  "+code,3.55,"start",OCHRE,True)
    views["XZ" if w==2 else "XY"].cutting_line(AXES[w],at)
    labels={key:"F"+str(i) for i,key in enumerate(request.get("features",{}),1)}
    if found:
        sight=Visibility(next(iter(bodies.values())),inventory,bounds)
        sight.assess(views,found,pending)
    # Smaller driving dimensions are nearest to the body. Outer overall dimensions follow.
    for row in sorted(dims,key=lambda r:r["nominal_mm"]):
        if row["kind"] in ("diameter","slot_radius"):
            continue
        pref = {"X":["XZ","XY"],"Y":["YZ","XY"],"Z":["XZ","YZ"]}[row["axis"]]
        points=[]
        if row["kind"]=="distance":
            points=[found[k].get("center_mm",found[k]["point_mm"]) for k in row["targets"]]
            # Prefer a view where both witnesses are visible, including the walls
            # of through features already declared as individual planar faces.
            targets_visible=[{v.code for v,_ in sight.choices[k]} for k in row["targets"]]
            pref.sort(key=lambda name:sum(name not in names for names in targets_visible))
            for k in row["targets"]:
                if found[k]["kind"]=="slot":
                    pref=[code for code in pref if found[k]["axis"] not in code]
        if row["kind"] in ("slot_length","slot_width"):
            target=found[row["feature"]]
            pref=[code for code in pref if target["axis"] not in code]
            for end in row["ends_mm"]:
                pt=target["center_mm"].copy()
                pt[axis(row["axis"])]=end
                points.append(pt)
        if row["kind"]=="length":
            target=found[row["feature"]]
            i=axis(row["axis"])
            for end in row["ends_mm"]:
                pt=target["center_mm"].copy()
                pt[i]=end
                points.append(pt)
        if not any(views[name].dimension(row,row["id"]+"  "+dim_value(row),points) for name in pref):
            pending.append(["UNPLACED","dim."+row["id"]])
    tagged=set()
    for row in dims:
        if row["kind"] in ("diameter","slot_radius"):
            key=row["feature"]
            tag=labels[key]
            if row["kind"]=="slot_radius":
                label=row["id"]+" ("+dim_value(row).replace(" ","")+") "+tag
            else:
                label=row["id"]+"  "+dim_value(row)+"  "+tag
            sight.annotate(key,label,"dim."+row["id"],pending)
            tagged.add(key)
    for key,row in found.items():
        if key in tagged:
            continue
        d=request["features"][key].get("datum")
        label=labels[key]+("  ["+d+"]" if d else "")
        if row["kind"]=="slot":
            label+="  2× R"+number(row["end_radii_mm"][0])+" REF"
        sight.annotate(key,label,"tag."+key,pending)
    isolated=[]
    if "instances" in request:
        for item in bom:
            choices=[]
            for view in views.values():
                lines=[line for k in item["instances"] for line in view.visible.get(k,[])]
                if lines:
                    choices.append((view,targets(lines)))
            n=str(item["item"])
            if not place(choices,n,"balloon."+n,item["part"],[],True):
                isolated.append(item)
    from .details import details
    pages,records=details(request,source,isolated,bodies)
    if records:
        p.text(194,375,"SEE ITEM DETAILS",3.2,color=OCHRE,bold=True,key="supplement",ref="details")
    schedule(p,request,bom,dims,labels,section,issues,pending)
    drawing=dict(views=report,section=section,ratio=ratio,deflection_mm=error,feature_keys=labels)
    drawing["isolated_items"]=records
    if found:
        drawing["leaders"]=sight.report
    return p,drawing,pages

