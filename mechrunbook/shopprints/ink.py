"""Paper-space clearance between finite plotted segments, including arrow legs."""
from math import dist, hypot

# Drawing policy in paper mm. A witness may meet an extension at its tip.
# Check both wings and the shaft beyond that small joint. Treat a dashed
# cutting line as one continuous reserved corridor regardless of dash phase.
JOINT_MM = 1.0
CLEAR_MM = .05
GUIDES = ("DIM","MARK","CUT")


def _point_gap(p,a,b):
    x,y=b[0]-a[0],b[1]-a[1]
    u,v=p[0]-a[0],p[1]-a[1]
    t=max(0,min(1,(u*x+v*y)/max(1e-20,x*x+y*y)))
    return hypot(u-x*t,v-y*t)


def gap(first,second):
    """Minimum centreline distance, with finite endpoints."""
    (x,y),(a,b)=first,second
    def side(p,q,t):
        return (q[0]-p[0])*(t[1]-p[1])-(q[1]-p[1])*(t[0]-p[0])
    if side(x,y,a)*side(x,y,b)<0 and side(a,b,x)*side(a,b,y)<0:
        return 0.
    return min(_point_gap(x,a,b),_point_gap(y,a,b),_point_gap(a,x,y),_point_gap(b,x,y))


def obstruction(stroke,pen,guides,*,tip=True,reserve=0):
    """Return the first conflicting guide and signed net clearance in mm.

    'stroke' runs from the arrow tip towards the tail or either wing end.
    Shorter marks keep at least their outer two thirds in the test.
    """
    p,q=stroke
    length=dist(p,q)
    if length<1e-9:
        return None
    if tip:
        shrink=min(1/3,JOINT_MM/length)
        p=(p[0]+(q[0]-p[0])*shrink,p[1]+(q[1]-p[1])*shrink)
    x0,x1=sorted((p[0],q[0]))
    y0,y1=sorted((p[1],q[1]))
    for layer,key,line,width in guides:
        (u,v),(w,z)=line
        radii=(pen+width)/2
        padding=radii+CLEAR_MM+reserve
        if ((u<x0-padding and w<x0-padding) or (u>x1+padding and w>x1+padding)
                or (v<y0-padding and z<y0-padding) or (v>y1+padding and z>y1+padding)):
            continue
        net=gap((p,q),line)-radii
        if net<CLEAR_MM+reserve-1e-10:
            return layer,key,round(net,6)
    return None


def clear(line,head,pen,guides):
    """Use a small plotting allowance for the SVG's four decimal places."""
    strokes=(line,(head[1],head[0]),(head[1],head[2]))
    return not any(obstruction(stroke,pen,guides,reserve=.001) for stroke in strokes)

