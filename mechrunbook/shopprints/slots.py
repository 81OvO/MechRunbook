"""Through obrounds identified by two matching inner wires and shared wall topology."""
from math import dist, isclose, pi

from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Line
from OCP.TopAbs import TopAbs_WIRE

from .brep import AXES, TOL, TopoDS, k


def _wire(wire, normal):
    """Recover two opposite straight segments and two outward semicircular ends.

    A periodic seam can split a semicircle. Sum the trimmed angles at each
    centre and check every piece on the outside of its tangent station.
    """
    edges, rails, arcs, centres = [], [], [], []
    for raw in k.subshapes(wire,k.TopAbs_EDGE):
        edge=TopoDS.Edge(raw)
        c=BRepAdaptor_Curve(edge)
        p,q=c.FirstParameter(),c.LastParameter()
        start,end=c.Value(p).Coord(),c.Value(q).Coord()
        if c.GetType()==GeomAbs_Line:
            rails.append((start,end))
            edges.append((edge,"plane",dist(start,end)))
        elif c.GetType()==GeomAbs_Circle:
            arc=c.Circle()
            if abs(arc.Axis().Direction().Coord()[normal])<1-1e-10 or q-p>pi+TOL:
                return None
            centre=arc.Location().Coord()
            if all(dist(centre,other)>TOL for other in centres):
                centres.append(centre)
            arcs.append((centre,arc.Radius(),q-p,[start,c.Value((p+q)/2).Coord(),end]))
            edges.append((edge,"cylinder",arc.Radius()*(q-p)))
        else:
            return None
    if len(centres)!=2 or len(rails)!=2:
        return None
    directions=[i for i in range(3) if abs(centres[0][i]-centres[1][i])>TOL]
    if len(directions)!=1 or normal in directions:
        return None
    u=directions[0]
    v=3-u-normal
    a,b=sorted(centres,key=lambda x:x[u])
    r=arcs[0][1]
    if r<=TOL or b[u]-a[u]<1e-5:
        return None
    radii=[]
    for centre,sign in ((a,-1),(b,1)):
        pieces=[s for s in arcs if dist(s[0],centre)<=TOL]
        if not pieces or abs(sum(s[2] for s in pieces)-pi)>TOL:
            return None
        for _,radius,_,points in pieces:
            if abs(radius-r)>TOL or any(sign*(p[u]-centre[u]) < -TOL for p in points):
                return None
        radii.append(pieces[0][1])
    sides=[]
    for start,end in rails:
        lo,hi=sorted([start,end],key=lambda p:p[u])
        if max(abs(lo[u]-a[u]),abs(hi[u]-b[u]),abs(lo[v]-hi[v]))>TOL:
            return None
        sides.append(lo[v])
    sides.sort()
    if abs(sides[0]-(a[v]-r))>TOL or abs(sides[1]-(a[v]+r))>TOL:
        return None
    return dict(u=u,v=v,ends=[a,b],radii=radii,sides=sides,edges=edges)


def _wall(faces, adjacent, edge, kind, length, other, normal, depth):
    """One full-height analytic wall must join each edge to the opposite rim."""
    options=[]
    for i in adjacent.get(hash(edge),[]):
        row,face=faces[i]
        if row["kind"]!=kind:
            continue
        if kind=="cylinder" and (row["axis"]!=AXES[normal] or row["side"]!="internal"):
            continue
        if kind=="plane" and (not row["axis"] or row["axis"]==AXES[normal]):
            continue
        if not isclose(row["area_mm2"],length*depth,rel_tol=1e-7,abs_tol=1e-6):
            continue
        outline=list(k.subshapes(face,k.TopAbs_EDGE))
        if len(outline)!=4 or not any(t.IsSame(edge) for t in outline):
            continue
        mates=[j for j,(o,_,_) in enumerate(other["edges"]) if any(t.IsSame(o) for t in outline)]
        if len(mates)!=1:
            continue
        mate=other["edges"][mates[0]][0]
        sides=[BRepAdaptor_Curve(TopoDS.Edge(t)) for t in outline
               if not t.IsSame(edge) and not t.IsSame(mate)]
        if len(sides)!=2 or any(c.GetType()!=GeomAbs_Line or
                abs(c.Line().Direction().Coord()[normal])<1-1e-10 for c in sides):
            continue
        options.append((i,mates[0]))
    return options[0] if len(options)==1 else None


def _match(a,b,normal,bounds,faces,adjacent):
    u,v=a["u"],a["v"]
    depth=bounds[normal+3]-bounds[normal]
    if u!=b["u"] or len(a["edges"])!=len(b["edges"]):
        return None
    if any(abs(x[j]-y[j])>TOL for x,y in zip(a["ends"],b["ends"]) for j in (u,v)):
        return None
    if any(abs(x-y)>TOL for x,y in zip(a["radii"],b["radii"])):
        return None
    walls,paired=[],set()
    for edge,kind,length in a["edges"]:
        match=_wall(faces,adjacent,edge,kind,length,b,normal,depth)
        if match is None:
            return None
        wall,mate=match
        if wall in walls or mate in paired:
            return None
        walls.append(wall)
        paired.add(mate)
    mid=[(x+y)/2 for x,y in zip(*a["ends"])]
    mid[normal]+=depth/2
    ends=[list(p) for p in a["ends"]]
    for pt in ends:
        pt[normal]=mid[normal]
    radii=a["radii"]
    pitch=ends[1][u]-ends[0][u]
    width=a["sides"][1]-a["sides"][0]
    return dict(kind="slot",axis=AXES[normal],long_axis=AXES[u],width_axis=AXES[v],center_mm=mid,
                end_centers_mm=ends,end_radii_mm=radii,pitch_mm=pitch,length_mm=pitch+sum(radii),
                width_mm=width,depth_mm=depth,through_mm=[bounds[normal],bounds[normal+3]],
                length_limits_mm=[ends[0][u]-radii[0],ends[1][u]+radii[1]],side_levels_mm=a["sides"],
                side_faces=sorted(i for i in walls if faces[i][0]["kind"]=="plane"),
                end_faces=sorted(i for i in walls if faces[i][0]["kind"]=="cylinder"))


def recognize(body,faces,bounds):
    """Conservative single-solid support on opposite principal envelope planes."""
    if not faces or sum(1 for _ in k.subshapes(body,k.TopAbs_SOLID))!=1:
        return []
    planes={}
    for row,f in faces:
        if row["kind"]!="plane" or not row["axis"]:
            continue
        w=AXES.index(row["axis"])
        side=next((i for i in (0,1) if abs(row["coordinate_mm"]-bounds[w+3*i])<=TOL),None)
        if side is None:
            continue
        outer=BRepTools.OuterWire_s(f)
        for wire in k.subshapes(f,TopAbs_WIRE):
            if wire.IsSame(outer) or not wire.Closed():
                continue
            rim=_wire(wire,w)
            if rim:
                planes.setdefault((w,side),[]).append(rim)
    if not planes:
        return []
    adjacent={}
    for i,(_,f) in enumerate(faces):
        for edge in k.subshapes(f,k.TopAbs_EDGE):
            adjacent.setdefault(hash(edge),[]).append(i)
    found=[]
    for w in range(3):
        for a in planes.get((w,0),[]):
            possible=[r for b in planes.get((w,1),[]) if (r:=_match(a,b,w,bounds,faces,adjacent))]
            if len(possible)==1:
                found.append(possible[0])
    return sorted(found,key=lambda s:(s["axis"],s["center_mm"]))


def locate(slots,feature):
    w=AXES.index(feature["axis"])
    p=feature["point_mm"]
    matches=[s for s in slots if s["axis"]==feature["axis"] and
             s["through_mm"][0]+TOL<p[w]<s["through_mm"][1]-TOL and
             all(abs(p[i]-s["center_mm"][i])<=TOL for i in range(3) if i!=w)]
    if len(matches)!=1:
        raise ValueError(f"probe matched {len(matches)} through slots, expected one")
    return dict(matches[0],point_mm=p)

