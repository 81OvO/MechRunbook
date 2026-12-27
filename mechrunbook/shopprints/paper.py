"""Shared SVG and DXF geometry in physical A2 paper millimetres."""
from math import cos, dist, pi, sin
from xml.etree.ElementTree import Element, SubElement, tostring

from .intent import width
from .ink import GUIDES

INK = "#152c40"
TEAL = "#006b6a"
GREY = "#587084"
OCHRE = "#a34a20"
RULE = "#99b0b9"
# stroke width in mm, SVG colour, dash pattern, DXF colour index
LAYERS = {
    "VISIBLE": (.45, INK, "", 7), "HIDDEN": (.2, GREY, "2.3 1.3", 8),
    "CENTRE": (.17, TEAL, "7 1.1 1 1.1", 4), "HATCH": (.17, GREY, "", 8),
    "DIM": (.23, TEAL, "", 4), "LEADER": (.25, TEAL, "", 4),
    "FRAME": (.42, INK, "", 7), "GRID": (.18, RULE, "", 8),
    "CUT": (.32, OCHRE, "9 1.5 2 1.5", 1), "MARK": (.33, OCHRE, "", 1)
}


def fmt(x):
    return str(round(x,4)) if abs(x)>=.00005 else "0"


def text_box(x,y,s,h,anchor="middle"):
    w = width(s)*h*.61
    a = x - (w/2 if anchor=="middle" else w if anchor=="end" else 0)
    return (a-.33,y-h*.93,a+w+.33,y+h*.27)


def segments(pts):
    return zip(pts,pts[1:])


def circle(x,y,r):
    return [(x+r*cos(i*pi/32),y+r*sin(i*pi/32)) for i in range(65)]


def rect(x,y,u,v):
    return [(x,y),(u,y),(u,v),(x,v),(x,y)]


def arrow(tip,tail,size=2.9):
    dx,dy = ((b-a)/max(1e-9,dist(tip,tail))*size for a,b in zip(tip,tail))
    x,y = tip[0]+dx,tip[1]+dy
    return [(x-dy*.16,y+dx*.16),tip,(x+dy*.16,y-dx*.16)]


class Paper:
    def __init__(self,request,source):
        self.root = Element("svg",xmlns="http://www.w3.org/2000/svg",width="594mm",height="420mm",
                            viewBox="0 0 594 420",**{"data-revision":request["revision"],
                            "data-source":source,"data-drawing":request["drawing"]})
        SubElement(self.root,"title").text = request["drawing"]+" / "+request["title"]
        SubElement(self.root,"rect",x="0",y="0",width="594",height="420",fill="white")
        self.boxes, self.paths, self.texts, self.leaders = [], [], [], []
        self.guides=[]

    def path(self,layer,points,ref="",kind=""):
        if len(points)<2:
            return
        thickness,color,dashes,_ = LAYERS[layer]
        attrs = {"data-layer":layer, "stroke-width":fmt(thickness),"stroke-linejoin":"round"}
        if ref:
            attrs["data-ref"]=ref
        if kind:
            attrs["data-role"]=kind
        if dashes:
            attrs["stroke-dasharray"]=dashes
        SubElement(self.root,"polyline",points=" ".join(fmt(x)+","+fmt(y) for x,y in points),
                   fill="none",stroke=color,**attrs)
        self.paths.append((layer,points))
        if layer in GUIDES:
            self.guides.extend((layer,ref,seg,thickness) for seg in segments(points))
        if kind=="leader":
            self.leaders.extend(segments(points))

    def line(self,layer,x,y,u,v):
        self.path(layer,[(x,y),(u,v)])

    def text(self,x,y,s,h=3.3,anchor="middle",color=INK,bold=False,key="",ref=""):
        label = str(s)
        attrs = {"xml:space":"preserve","font-family":"Consolas,DejaVu Sans Mono,Microsoft YaHei,monospace",
                 "font-size":fmt(h),"text-anchor":anchor,"textLength":fmt(width(label)*h*.61),
                 "lengthAdjust":"spacingAndGlyphs"}
        if key:
            attrs.update({"data-key":key,"data-ref":ref})
        if bold:
            attrs["font-weight"]="bold"
        SubElement(self.root,"text",x=fmt(x),y=fmt(y),fill=color,**attrs).text=label
        self.boxes.append(text_box(x,y,label,h,anchor))
        self.texts.append((x,y,label,h,anchor))

    def svg(self):
        return tostring(self.root,encoding="utf-8",xml_declaration=True)+b"\n"

    def dxf(self):
        """ASCII AC1015, paper-space coordinates in model space, Y up, plotted at 1:1."""
        records = []
        def pairs(*args):
            records.extend(map(str,args))
        pairs(0,"SECTION",2,"HEADER",9,"$ACADVER",1,"AC1015",9,"$INSUNITS",70,4,
              9,"$EXTMIN",10,0,20,0,30,0,9,"$EXTMAX",10,594,20,420,30,0,0,"ENDSEC")
        pairs(0,"SECTION",2,"TABLES",0,"TABLE",2,"LTYPE",70,3)
        for name,pattern in (("CONTINUOUS",[]),("DASHED",[2.3,-1.3]),("CENTER",[7,-1.1,1,-1.1])):
            pairs(0,"LTYPE",100,"AcDbSymbolTableRecord",100,"AcDbLinetypeTableRecord",2,name,
                  70,0,3,name,72,65,73,len(pattern),40,sum(map(abs,pattern)))
            for length in pattern:
                pairs(49,length,74,0)
        pairs(0,"ENDTAB",0,"TABLE",2,"LAYER",70,len(LAYERS)+1)
        for name,(weight,_,_,aci) in {**LAYERS,"TEXT":(.25,INK,"",7)}.items():
            lt = "DASHED" if name=="HIDDEN" else "CENTER" if name in ("CUT","CENTRE") else "CONTINUOUS"
            pairs(0,"LAYER",100,"AcDbSymbolTableRecord",100,"AcDbLayerTableRecord",2,name,70,0,
                  62,aci,6,lt,370,min((18,20,25,30,35,40,50),key=lambda x:abs(100*weight-x)))
        pairs(0,"ENDTAB",0,"ENDSEC",0,"SECTION",2,"ENTITIES")
        for layer,points in self.paths:
            pairs(0,"LWPOLYLINE",100,"AcDbEntity",8,layer,100,"AcDbPolyline",90,len(points),70,128)
            for x,y in points:
                pairs(10,fmt(x),20,fmt(420-y))
        for x,y,s,h,anchor in self.texts:
            value = "".join(c if " "<=c<="~" and c not in "\\%" else f"\\U+{ord(c):04X}" for c in s)
            pairs(0,"TEXT",100,"AcDbEntity",8,"TEXT",100,"AcDbText",10,fmt(x),20,fmt(420-y),
                  30,0,40,fmt(.73*h),1,value,72,{"middle":1,"start":0,"end":2}[anchor],
                  11,fmt(x),21,fmt(420-y),31,0,100,"AcDbText",73,0)
        pairs(0,"ENDSEC",0,"EOF")
        return ("\n".join(records)+"\n").encode("ascii")

