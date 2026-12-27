"""Common-scale views, section hatching and dimension/balloon placement."""
from math import dist, floor, log10

from .audit import hits, interferes, overlaps
from .intent import axis
from .paper import LAYERS, OCHRE, TEAL, arrow, circle, segments, text_box
from .ink import clear

CELLS = {"XY":(10,10,225,187.5), "XZ":(10,187.5,225,365),
         "YZ":(225,187.5,441,365), "AA":(225,10,441,187.5)}
TITLES = {"XY":"01   TOP  /  XY", "XZ":"02   FRONT  /  XZ", "YZ":"03   RIGHT  /  YZ"}


def touches_tip(p,segment):
    """Keep a leader clear of another arrow tip even without a line crossing."""
    x,y=p
    return hits(segment,(x-1,y-1,x+1,y+1))


def ratio(limit):
    base = 10**floor(log10(limit))
    return max(x*base for x in (1,1.25,1.6,2,2.5,3.2,4,5,6.25,8) if x*base<=limit*(1+1e-10))


def scale(bounds,cut):
    limits = []
    for code in [*TITLES,cut]:
        for letter,capacity in zip(code,(151,99)):
            i = axis(letter)
            limits.append(capacity/(bounds[i+3]-bounds[i]))
    return ratio(min(limits))


def hatch(loops,slope):
    """Even/odd scan line clipping on the actual cut wires, preserving islands and holes."""
    edges = [(p,q) for loop in loops for p,q in segments(loop)]
    def level(p):
        return p[1]-slope*p[0]
    values = [level(p) for p,q in edges]
    step = 4.5
    for j in range(floor(min(values)/step),floor(max(values)/step)+1):
        v = j*step+.03
        xs = []
        for p,q in edges:
            a,b = level(p),level(q)
            if (a<=v<b) or (b<=v<a):
                xs.append(p[0]+(q[0]-p[0])*(v-a)/(b-a))
        xs.sort()
        for x,u in zip(xs[::2],xs[1::2],strict=True):
            if u-x>.05:
                yield [(x,v+slope*x),(u,v+slope*u)]


class View:
    def __init__(self,paper,name,code,bounds,ratio):
        self.canvas,self.code,self.cell = paper,code,CELLS[name]
        self.u,self.v = map(axis,code)
        left,top,right,bottom = self.cell
        self.ratio = ratio
        self.offset = [(left+right-ratio*(bounds[self.u]+bounds[self.u+3]))/2,
                       (top+bottom+ratio*(bounds[self.v]+bounds[self.v+3]))/2+2]
        self.box = (*self.xy((bounds[self.u],bounds[self.v+3])),
                    *self.xy((bounds[self.u+3],bounds[self.v])))
        self.seats = set()
        self.visible = {}
        self.reserved = []
        self.axes = set()

    def xy(self,p):
        return (self.offset[0]+self.ratio*p[0],self.offset[1]-self.ratio*p[1])

    def anchor(self,p):
        return self.xy((p[self.u],p[self.v]))

    def outline(self,paths,section=False):
        for i,(name,curves) in enumerate(paths.items()):
            lines = [[self.xy(p) for p in line] for line in curves]
            if section and lines:
                for segment in hatch(lines,1 if i%2 else -1):
                    self.canvas.path("HATCH",segment,name)
            for line in lines:
                self.canvas.path("VISIBLE",line,name)
            self.visible[name]=lines

    def centre(self,row):
        xyz = row["center_mm"]
        x,y = self.anchor(xyz)
        d = self.ratio*row["diameter_mm"]/2
        z = self.ratio*row["length_mm"]/2
        dx = z if row["axis"]==self.code[0] else d if row["axis"] not in self.code else 0
        dy = z if row["axis"]==self.code[1] else d if row["axis"] not in self.code else 0
        for line in ([(x-dx-2,y),(x+dx+2,y)] if dx else [],
                     [(x,y-dy-2),(x,y+dy+2)] if dy else []):
            if line and tuple(line) not in self.axes:
                self.canvas.path("CENTRE",line)
                self.axes.add(tuple(line))

    def slot_axes(self,row):
        j=self.code.index(row["long_axis"])
        centre=self.anchor(row["center_mm"])
        def mark(pt,axis,half):
            a,b=list(pt),list(pt)
            a[axis]-=half
            b[axis]+=half
            self.canvas.path("CENTRE",[a,b])
        mark(centre,j,row["length_mm"]*self.ratio/2+2)
        mark(centre,1-j,2.5)
        for end in row["end_centers_mm"]:
            mark(self.anchor(end),1-j,row["width_mm"]*self.ratio/2+2)

    def cutting_line(self,letter,at):
        l,t,r,b = self.box
        if letter==self.code[0]:
            pos = self.xy([at,0])[0]
            a,c = (pos,t-6),(pos,b+6)
            direction=(-1,0)
        else:
            pos = self.xy([0,at])[1]
            a,c = (l-6,pos),(r+6,pos)
            direction=(0,-1 if letter=="Y" else 1)
        self.canvas.path("CUT",[a,c])
        self.reserved.append((a,c))
        dx,dy = direction
        for x,y in (a,c):
            tip,tail = (x,y),(x-6*dx,y-6*dy)
            self.canvas.path("MARK",[tip,tail])
            self.canvas.path("MARK",arrow(tip,tail))
            self.canvas.text(x-9*dx,y-9*dy+1,"A",3.6,color=OCHRE,bold=True)
            self.reserved.append((tip,tail))

    def free(self,box,lines,inside=False):
        l,t,r,b = self.cell
        if not (l+1<box[0] and t+1<box[1] and box[2]<r-1 and box[3]<b-1):
            return False
        if (not inside and overlaps(self.box,box,2.5)) or any(overlaps(box,p,.8) for p in self.canvas.boxes):
            return False
        if any(hits(seg,box,.6) for seg in self.reserved+self.canvas.leaders):
            return False
        if any(hits(seg,p,.6) for seg in lines for p in self.canvas.boxes):
            return False
        return not any(interferes(q,s) for q in lines for s in self.canvas.leaders)

    def width_lane(self,row,text):
        """Place the width beside the opening where there is room, away from
        distant bores and their callouts. Extension lines start at tangencies.
        """
        slot=row["slot_profile"]
        if slot["axis"] in self.code:
            return False
        horiz=row["axis"]==self.code[0]
        coord=(lambda p:p) if horiz else (lambda p:(p[1],p[0]))
        m,mid=coord(self.anchor(slot["center_mm"]))
        a,c=sorted(coord(self.xy([n,n]))[0] for n in row["ends_mm"])
        if c-a<7:
            return False
        drawn=[seg for layer,pts in self.canvas.paths if layer in ("VISIBLE","HIDDEN","CENTRE")
               for seg in segments(pts)]
        for gap in (6,10,16):
            for sign in (1,-1):
                v=mid+sign*(slot["length_mm"]*self.ratio/2+gap)
                tail=mid+sign*(slot["pitch_mm"]*self.ratio/2+1)
                ends=coord((a,v)),coord((c,v))
                arrows=[arrow(*ends),arrow(*ends[::-1])]
                lines=[ends,*[[coord((n,tail)),coord((n,v+sign*1.7))] for n in (a,c)],*arrows]
                used=[seg for line in lines for seg in segments(line)]
                if any(interferes(seg,p) for seg in used for p in drawn):
                    continue
                if any(not self.box[0]+.6<x<self.box[2]-.6 or not self.box[1]+.6<y<self.box[3]-.6
                       for line in lines for x,y in line):
                    continue
                spots=([(m,v-2.3,"middle"),(m,v+4.3,"middle"),(a-2,v-2.3,"end"),(c+2,v-2.3,"start")]
                       if horiz else [(v+1.5,m+1,"start"),(v-1.5,m+1,"end"),(v+1.5,a-2,"start"),
                                       (v-1.5,a-2,"end"),(v+1.5,c+4,"start"),(v-1.5,c+4,"end")])
                for x,y,align in spots:
                    box=text_box(x,y,text,3.4,align)
                    if any(hits(s,box,.5) for s in used+drawn) or not self.free(box,used,inside=True):
                        continue
                    ref=row["kind"]+"."+row["axis"]+"."+"/".join(row["targets"])
                    for line in lines:
                        self.canvas.path("DIM",line,ref)
                    self.canvas.text(x,y,text,3.4,align,TEAL,True,"dim."+row["id"],ref)
                    self.reserved.extend(used)
                    return True
        return False

    def dimension(self,row,text,points):
        """Use paper-space offset lanes and actual endpoints; keep text upright."""
        if "slot_profile" in row and self.width_lane(row,text):
            return True
        l,t,r,b = self.box
        horiz = row["axis"]==self.code[0]
        coord = (lambda p:p) if horiz else (lambda p:(p[1],p[0]))
        if not horiz:
            l,t,r,b = t,l,b,r
        a,c = sorted(coord(self.xy([n,n]))[0] for n in row["ends_mm"])
        if c-a<.4:
            return False
        origins = sorted(coord(self.anchor(p)) for p in points)
        if not origins:
            edge_pts = [coord(p) for lines in self.visible.values() for line in lines for p in line]
        for offset in (10,19,28):
            for sign in (1,-1):
                if (horiz,offset,sign) in self.seats:
                    continue
                edge = (b if sign==1 else t)
                v = edge+sign*offset
                m=(a+c)/2
                start,end = coord((a,v)),coord((c,v))
                tails = [coord((w,v-sign*offset)) for w in (a,c)]
                if origins:
                    tails = [coord(p) for p in origins]
                else:
                    # The bounding box corners can be in free space, e.g. pin above a base.
                    for j,w in enumerate((a,c)):
                        at_end = [p for p in edge_pts if abs(w-p[0])<.06]
                        if at_end:
                            tails[j]=coord(max(at_end,key=lambda p:sign*p[1]))
                ext = [[coord((w,coord(p)[1]+sign)),coord((w,v+sign*1.7))] for w,p in zip((a,c),tails)]
                lines = [[start,end],*ext]
                # Put short dimensions outside their extension lines with arrows pointing inward.
                size=min(2.8,.38*(c-a))
                if c-a<7:
                    outside = [coord((a-4,v)),coord((c+4,v))]
                    lines[0] = outside
                    heads = [arrow(start,outside[0]),arrow(end,outside[1])]
                else:
                    heads = [arrow(start,end,size),arrow(end,start,size)]
                if horiz:
                    spots = [(m,v-2.2,"middle"),(c+3,v-2.2,"start"),(a-3,v-2.2,"end")]
                else:
                    spots = [(v+1.4,m+1,"start"),(v-1.4,m+1,"end"),
                             (v+1.4,a-3,"start"),(v-1.4,c+5,"end")]
                for x,y,align in spots:
                    used=[s for q in lines+heads for s in segments(q)]
                    box=text_box(x,y,text,3.4,align)
                    if any(hits(s,box,.3) for s in used) or not self.free(box,used):
                        continue
                    if any(not self.cell[0]+.7<=p[0]<=self.cell[2]-.7 or
                           not self.cell[1]+.7<=p[1]<=self.cell[3]-.7 for q in lines for p in q):
                        continue
                    ref = row["kind"]+"."+row["axis"]+"."+"/".join(row["targets"])
                    for q in lines+heads:
                        self.canvas.path("DIM",q,ref)
                    self.canvas.text(x,y,text,3.4,align,TEAL,True,"dim."+row["id"],ref)
                    self.seats.add((horiz,offset,sign))
                    self.reserved.extend(used)
                    return True
        return False

    def offer(self,points,label,balloon=False,h=3.6,radii=()):
        """Try both sides of all four margins. Prefer short, clear leader paths."""
        l,t,r,b = self.box
        w = 5.2 if balloon else (text_box(0,0,label,h)[2]+1.1)
        spots=[]
        cx,cy = (l+r)/2,(t+b)/2
        for j in range(-4,5):
            for k in (0,13):
                spots.extend([(cx+j*21,t-13-k),(cx+j*21,b+13+k),
                              (l-w-9-k,cy+j*15),(r+w+9+k,cy+j*15)])
        # A chain dimension can span the whole outline. Search the corridor
        # between that line and the model before giving up a visible anchor.
        basic=len(spots)
        if not balloon:
            for i in range(-10,11):
                for gap in (6,14.5,23.5,32):
                    spots.extend([(cx+8*i,t-gap),(cx+8*i,b+gap),
                                  (l-w-gap,cy+7*i),(r+w+gap,cy+7*i)])
        outside=len(spots)
        if not balloon:
            # Some views have nested chains on every side. In that case only,
            # search empty paper inside the outline, including all plotted edges.
            anchors=points[::max(1,len(points)//5)]
            spots.extend((a[0]+sign*(w+dx),a[1]+dy) for a in anchors
                         for sign in (-1,1) for dx in (2,6,12) for dy in (-12,12,-18,18,-24,24,-30,30))
        best=None
        for index,(x,y) in enumerate(spots):
            if index in (basic,outside) and best:
                break
            pad=5.3 if balloon else 3.2 if index<basic else 2.7
            box=(x-w,y-pad,x+w,y+pad)
            inside=index>=outside
            if not self.free(box,[],inside=inside):
                continue
            if inside and any(hits(seg,box,.6) for layer,pts in self.canvas.paths
                              if layer in ("VISIBLE","HIDDEN","CENTRE","LEADER") for seg in segments(pts)):
                continue
            for a in points:
                length = dist(a,(x,y))
                if length<w+4 or (best and length>=best[0]):
                    continue
                if balloon:
                    tail = (x+(a[0]-x)*5/length,y+(a[1]-y)*5/length)
                else:
                    tail = (x+w*(1 if a[0]>x else -1),y)
                line = (a,tail)
                if any(interferes(line,q) for q in self.canvas.leaders):
                    continue
                if not balloon and any(touches_tip(a,q) or touches_tip(q[0],line) for q in self.canvas.leaders):
                    continue
                if any(hits(line,p,.8) for p in self.canvas.boxes):
                    continue
                if not balloon and hits(line,text_box(x,y+1.1,label,h),.3):
                    continue
                if any(interferes(line,q) for q in self.reserved):
                    continue
                if not clear(line,arrow(*line),LAYERS["LEADER"][0],self.canvas.guides):
                    continue
                # Avoid a leader running along a cutting plane or dimension extension.
                adjacent = any(hits(q,(tail[0]-1,tail[1]-1,tail[0]+1,tail[1]+1)) for q in self.reserved)
                score = length+25*adjacent
                if radii:
                    # Prefer a leader radial to the selected end, outside the opening.
                    c=min(radii,key=lambda p:dist(p,a))
                    cosine=sum((a[i]-c[i])*(tail[i]-a[i]) for i in (0,1))/max(1e-12,dist(c,a)*dist(tail,a))
                    score+=30*(1-min(1,cosine))
                if not best or score<best[0]:
                    best = (score,(x,y),line,box)
        return best

    def commit(self,offer,label,key,ref,balloon=False,h=3.6):
        _,(x,y),line,box = offer
        self.canvas.path("LEADER",line,ref,"leader")
        self.canvas.path("LEADER",arrow(*line),ref)
        if balloon:
            self.canvas.path("LEADER",circle(x,y,5),ref)
        self.canvas.text(x,y+1.1,label,h,color=TEAL,bold=True,key=key,ref=ref)
        self.canvas.boxes.append(box)


def targets(lines):
    """Choose actual points on visible segments, not projected box corners."""
    pool = []
    for line in lines:
        for p,q in segments(line):
            if dist(p,q)>.05:
                pool.append(((p[0]+q[0])/2,(p[1]+q[1])/2))
    if len(pool)<=20:
        return pool
    mid = [sum(p[i] for p in pool)/len(pool) for i in (0,1)]
    best=[]
    for i in range(16):
        direction = circle(0,0,1)[i*4]
        p = max(pool,key=lambda q:(q[0]-mid[0])*direction[0]+(q[1]-mid[1])*direction[1])
        if p not in best:
            best.append(p)
    return best


def advise(views,row):
    """Prefer a transverse circle for diameters, an edge-on face for datums."""
    choices=[]
    for name,view in views.items():
        if name=="AA":
            continue
        if row["kind"]=="slot":
            if row["axis"] in view.code:
                continue
            j=view.code.index(row["long_axis"])
            points=[]
            for sign,end,r in zip((-1,1),row["end_centers_mm"],row["end_radii_mm"]):
                xy=view.anchor(end)
                direction=sign if j==0 else -sign
                points.extend(p for p in circle(*xy,r*view.ratio)[::2][:-1]
                              if direction*(p[j]-xy[j])>1e-5)
        elif row["kind"]=="plane":
            if row["axis"] not in view.code:
                continue
            points = [view.anchor(row["point_mm"])]
        elif row["axis"] not in view.code:
            if row["side"]=="external":
                continue
            x,y = view.anchor(row["center_mm"])
            points = circle(x,y,row["diameter_mm"]*view.ratio/2)[::4]
        elif row["side"]=="external":
            x,y=view.anchor(row["center_mm"])
            gap=row["diameter_mm"]*view.ratio/2
            points=([(x,y-gap),(x,y+gap)] if row["axis"]==view.code[0]
                    else [(x-gap,y),(x+gap,y)])
        else:
            continue
        choices.append((view,points))
    return choices


def place(choices,label,key,ref,pending,balloon=False):
    options=[]
    for view,points in choices:
        if not points:
            continue
        offer = view.offer(points,label,balloon)
        if offer:
            options.append((offer[0],view,offer))
    if options:
        _,view,offer = min(options,key=lambda o:o[0])
        view.commit(offer,label,key,ref,balloon)
        return True
    pending.append(["UNPLACED",key])
    return False

