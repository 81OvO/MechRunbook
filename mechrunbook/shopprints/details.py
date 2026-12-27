"""Additional, explicitly isolated item views for concealed assembly components."""
from math import ceil

from .intent import number
from .layout import ratio
from .paper import GREY, INK, OCHRE, TEAL, Paper, arrow, circle, rect


def details(request,source,items,bodies):
    from . import brep
    pages,records={},[]
    count=ceil(len(items)/12)
    for n in range(count):
        page=Paper(request,source)
        page.path("FRAME",rect(10,10,584,410))
        page.text(16,24,request["drawing"]+"   /   "+request["revision"],5,"start",INK,True)
        page.text(296,24,"ISOLATED ITEMS    /    SEE ASSEMBLY BOM",5,color=TEAL,bold=True)
        page.text(578,24,f"DETAILS   {n+1} / {count}",4,"end",GREY)
        page.line("FRAME",10,32,584,32)
        page.line("FRAME",10,392,584,392)
        page.text(16,403,"ITEM IDENTIFICATION ONLY    /    NOT FOR PRODUCTION",3.6,"start",OCHRE,True)
        page.text(578,403,"INPUT    "+source[:16].upper(),3.6,"end",GREY)
        for i in range(1,4):
            page.line("GRID",10,32+90*i,584,32+90*i)
        for i in (1,2):
            page.line("GRID",10+574*i/3,32,10+574*i/3,392)
        tag=f"details-{n+1:02}"
        for j,item in enumerate(items[12*n:12*n+12]):
            number_id=str(item["item"])
            part=item["part"]
            key=item["instances"][0]
            body=bodies[key]
            x,y=10+(j%3)*574/3,32+(j//3)*90
            bounds=brep.k.bounds(body)
            spans=[b-a for a,b in zip(bounds,bounds[3:])]
            code=max(brep.PLANES,key=lambda a:spans[brep.PLANES[a][0]]*spans[brep.PLANES[a][1]])
            u,v,_=brep.PLANES[code]
            factor=ratio(min(119/spans[u],50/spans[v]))
            paths,report=brep.projection({key:body},code,bounds,.025/factor)
            def transform(p):
                return (x+107+factor*(p[0]-(bounds[u]+bounds[u+3])/2),
                        y+48-factor*(p[1]-(bounds[v]+bounds[v+3])/2))
            visible=[]
            for layer in ("hidden","visible"):
                for curve in paths[layer][key]:
                    pts=[transform(pt) for pt in curve]
                    if layer=="visible":
                        visible.extend(pts)
                        visible.extend(((p[0]+q[0])/2,(p[1]+q[1])/2) for p,q in zip(pts,pts[1:]))
                    page.path(layer.upper(),pts,key)
            tip=min(visible,key=lambda p:(p[0],abs(p[1]-y-48)))
            tail=(x+24,tip[1])
            page.path("LEADER",[tip,tail],part,"leader")
            page.path("LEADER",arrow(tip,tail),part)
            page.path("LEADER",circle(x+19,tip[1],5),part)
            page.text(x+19,tip[1]+1.1,number_id,3.6,color=TEAL,bold=True,key="balloon."+number_id,ref=part)
            page.text(x+6,y+10,part+"   /   QTY "+str(item["quantity"]),4,"start",INK,True,"part."+number_id,part)
            page.text(x+183,y+10,code+"    "+number(factor)+" : 1",3.4,"end",TEAL)
            page.text(x+6,y+84,"INSTANCE   "+key,3.4,"start",GREY,False,"instance."+number_id,key)
            records.append(dict(page=tag,item=item["item"],part=part,instance=key,projection=code,
                                ratio=factor,visible=report["visible"][key],hidden=report["hidden"][key]))
        pages[tag]=page
    return pages,records

