"""Attribute projected leaders to a visible first hit on their intended face."""
from math import dist

from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt

from .brep import BRepBuilderAPI_MakeVertex, PLANES, TOL, k
from .layout import advise
from .paper import segments


def _edge_gap(view,pt):
    """Paper-space distance to a visible polyline, excluding centre/hidden lines."""
    best=float("inf")
    for lines in view.visible.values():
        for line in lines:
            for a,b in segments(line):
                x,y=b[0]-a[0],b[1]-a[1]
                t=((pt[0]-a[0])*x+(pt[1]-a[1])*y)/max(1e-20,x*x+y*y)
                t=max(0,min(1,t))
                best=min(best,dist(pt,(a[0]+t*x,a[1]+t*y)))
    return best


class Visibility:
    def __init__(self,body,inventory,bounds):
        self.intersector=IntCurvesFace_ShapeIntersector()
        self.intersector.Load(body,1e-7)
        self.faces=[face for _,face in inventory]
        self.bounds=bounds
        self.report={}
        self.choices={}
        self.probes={}
        self.radii={}

    def _first(self,view,pt,ids):
        """Edge-on probes may hit the rim on an adjoining face. Require membership
        of that exact 3D hit in the selected trimmed face as well as the HLR test.
        """
        u,v,w=PLANES[view.code]
        low,high=self.bounds[w],self.bounds[w+3]
        origin=[0.,0.,0.]
        origin[u]=(pt[0]-view.offset[0])/view.ratio
        origin[v]=(view.offset[1]-pt[1])/view.ratio
        origin[w]=low-1 if w==1 else high+1
        direction=[0.,0.,0.]
        direction[w]=1 if w==1 else -1
        tool=self.intersector
        tool.Perform(gp_Lin(gp_Pnt(*origin),gp_Dir(*direction)),0,high-low+2)
        if not tool.IsDone() or not tool.NbPnt():
            return None
        first=tool.Pnt(min(range(1,tool.NbPnt()+1),key=tool.WParameter))
        vertex=BRepBuilderAPI_MakeVertex(first).Vertex()
        candidates=[]
        for j in ids:
            gap=k.BRepExtrema_DistShapeShape(vertex,self.faces[j])
            if gap.IsDone() and gap.Value()<=TOL:
                candidates.append(j)
        if len(candidates)!=1:
            return None
        edge_gap=_edge_gap(view,pt)
        if edge_gap>.035:
            return None
        return dict(view=view.code,face_index=candidates[0],paper_mm=list(pt),
                    first_hit_mm=list(first.Coord()),visible_edge_gap_paper_mm=edge_gap)

    def assess(self,views,found,pending):
        for name,row in found.items():
            ids=row["end_faces"] if row["kind"]=="slot" else [row["face_index"]]
            choices=[]
            examined={}
            for view,points in advise(views,row):
                if row["kind"]=="slot":
                    self.radii[name,view.code]=[view.anchor(p) for p in row["end_centers_mm"]]
                clear=[]
                for pt in points:
                    proof=self._first(view,pt,ids)
                    if proof is not None:
                        self.probes[name,view.code,pt]=proof
                        clear.append(pt)
                if clear:
                    choices.append((view,clear))
                examined[view.code]=dict(tested=len(points),visible=len(clear))
            self.choices[name]=choices
            self.report[name]=dict(views=examined,selected=None)
            if not choices:
                pending.append(["NO_VISIBLE_CONTOUR",name])

    def annotate(self,name,label,key,pending):
        # Never lose the dimension key, feature id or value on a crowded sheet.
        compact=" ".join(label.split()).replace("× ","×")
        options=[]
        for text,h in ((label,3.6),(compact,3.2)):
            for view,points in self.choices[name]:
                offer=view.offer(points,text,h=h,radii=self.radii.get((name,view.code),()))
                if offer:
                    options.append((offer[0],view,offer))
            if options:
                break
        if not options:
            pending.append(["UNPLACED",key])
            return
        _,view,offer=min(options,key=lambda candidate:candidate[0])
        view.commit(offer,text,key,name,h=h)
        self.report[name]["selected"]=self.probes[name,view.code,offer[2][0]]

