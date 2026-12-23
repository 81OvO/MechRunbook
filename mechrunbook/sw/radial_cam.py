"""Ideal radial roller cams. Angles increase clockwise from the local +Y axis."""

from functools import lru_cache
from math import atan2, cos, degrees, floor, hypot, sin, tau

from .validation import number, require


def _segment(pitch, i):
    """Periodic uniform Catmull-Rom segment in ascending powers of u in [0,1]."""
    n = len(pitch)
    a, b = pitch[i], pitch[(i+1) % n]
    m = (b-pitch[i-1])/2
    k = (pitch[(i+2) % n]-a)/2
    return a, m, 3*(b-a)-2*m-k, m+k-2*(b-a)


def _evaluate(coeff, u, scale):
    """Pitch radius and its first two derivatives per radian."""
    a,b,c,d = coeff
    return (a+u*(b+u*(c+u*d)),
            (b+u*(2*c+u*3*d))*scale, (2*c+u*6*d)*scale*scale)


def pitch_at(pitch, angle):
    scale = len(pitch)/tau
    pos = angle*scale
    i = floor(pos)
    return _evaluate(_segment(pitch,i % len(pitch)),pos-i,scale)[:2]


def normal(angle, radius, slope):
    """Outward unit normal to the pitch curve, also normal to its inner offset."""
    x,y = sin(angle),cos(angle)
    length = hypot(radius,slope)
    return (radius*x-slope*y)/length, (radius*y+slope*x)/length


def _check_segment(coeff, scale, roller, half):
    """Use continuous pitch extrema and bound the offset between samples."""
    _,b,c,d = coeff
    turning = tuple(_roots([b,2*c,3*d]))
    inflection = tuple(_roots([2*c,6*d]))

    def bounds(left, right, depth):
        # Exact extrema of the cubic, its quadratic slope and linear second
        # derivative restrict the curvature numerator and denominator.
        a,s,h = _evaluate(coeff,left,scale)
        z,t,k = _evaluate(coeff,right,scale)
        radii = [a,z]+[_evaluate(coeff,u,scale)[0] for u in turning if left<u<right]
        slopes = [s,t]+[_evaluate(coeff,u,scale)[1] for u in inflection if left<u<right]
        lo,hi = min(radii),max(radii)
        require(roller+1e-5<lo and hi<half, "pitch curve outside radial cam bounds")
        slow = 0 if min(slopes)<=0<=max(slopes) else min(map(abs,slopes))
        fast = max(map(abs,slopes))
        second = min(h,k)
        upper = hi*hi+2*fast*fast-min(lo*second,hi*second)
        if lo*lo>roller*hypot(hi,fast) and roller*upper < (1-1e-6)*hypot(lo,slow)**3:
            return lo
        # Reject a violation or an unresolved near-singularity. Subdivide
        # only if the conservative interval bound does not settle the test.
        mid = (left+right)/2
        r,dr,ddr = _evaluate(coeff,mid,scale)
        speed = hypot(r,dr)
        require(r*r>roller*speed, "radial cam offset folds back")
        require(roller*(r*r+2*dr*dr-r*ddr)<(1-1e-6)*speed**3, "roller undercuts radial cam")
        require(depth<18, "radial cam offset too close to a singularity")
        return min(bounds(left,mid,depth+1),bounds(mid,right,depth+1))

    return bounds(0.,1.,0)


@lru_cache(maxsize=32)
def _outline(pitch, roller, half):
    """Sample both ends of every segment to include each one-sided curvature."""
    require(max(pitch)-min(pitch)>1e-5, "expected nonconstant pitch radii")
    scale = len(pitch)/tau
    minimum = half
    vertices = []
    previous = None
    for i in range(len(pitch)):
        coeff = _segment(pitch,i)
        minimum = min(minimum,_check_segment(coeff,scale,roller,half))
        for u in (0., .25, .5, .75, 1.):
            r,dr,ddr = _evaluate(coeff,u,scale)
            require(roller+1e-5 < r < half, "pitch curve outside radial cam bounds")
            minimum = min(minimum,r)
            speed = hypot(r,dr)
            curvature = (r*r+2*dr*dr-r*ddr)/(speed**3)
            require(1-roller*curvature>1e-6, "roller undercuts radial cam")
            require(r*r-roller*speed>0, "radial cam offset folds back")
            t = (i+u)/scale
            nx,ny = normal(t,r,dr)
            point = r*sin(t)-roller*nx, r*cos(t)-roller*ny
            if u==0:
                vertices.append(point)
            elif previous is not None:
                require(previous[0]*point[1]-previous[1]*point[0]<0,
                        "nonmonotone radial cam outline")
            previous = point

    # Nominal catalog areas follow the same closed chord polygon as the host.
    # The native spline is checked separately at actual creation and reopening.
    area = perimeter = 0.
    for (x,y),(u,v) in zip(vertices,vertices[1:]+vertices[:1]):
        area += y*u-x*v
        perimeter += hypot(u-x,v-y)
    return minimum-roller,area/2,perimeter


def dimensions(shape):
    """Validate generated stock. Return nominal unperforated area and perimeter."""
    half = shape["width_mm"]/2
    require(shape["height_mm"]==shape["width_mm"], "radial cam needs a square envelope")
    roller = number(shape["roller_radius_mm"],"roller_radius_mm",.005,half)
    samples = shape["pitch_mm"]
    require(type(samples) is list and 72<=len(samples)<=1440, "expected 72..1440 pitch radii")
    pitch = tuple(number(x,"pitch radius",0,half) for x in samples)
    clearance,area,perimeter = _outline(pitch,roller,half)
    for hole in shape["holes"]:
        extent = hypot(hole["x_mm"]-half,hole["y_mm"]-half)+hole["diameter_mm"]/2
        require(extent < clearance-1e-8, "hole intersects radial cam core boundary")
    return area,perimeter


def _roots(coeff):
    """Interior sign changes in a short polynomial, bracketed by its extrema."""
    while coeff and coeff[-1]==0:
        coeff = coeff[:-1]
    if len(coeff)<2:
        return
    if len(coeff)==2:
        root = -coeff[0]/coeff[1]
        if 0<root<1:
            yield root
        return

    def at(x):
        y = 0.
        for a in reversed(coeff):
            y = y*x+a
        return y

    derivative = [i*coeff[i] for i in range(1,len(coeff))]
    lo = 0.
    for hi in (*_roots(derivative),1.):
        left,right = lo,hi
        lo = hi
        a,b = at(left),at(right)
        if a==0 and left>0:
            yield left
        if not (a<0<b or b<0<a):
            continue
        for _ in range(48):
            mid = (left+right)/2
            if (at(mid)>0)==(a>0):
                left = mid
            else:
                right = mid
        yield (left+right)/2


def extrema(pitch):
    """Continuous ideal travel and pressure extrema independent of output grid."""
    scale = len(pitch)/tau
    low,high,pressure = min(pitch),max(pitch),0.
    for i in range(len(pitch)):
        a,b,c,d = coeff = _segment(pitch,i)
        # Travel extrema satisfy r'=0. The pressure angle atan(|r'|/r)
        # peaks at a knot or at a zero of r*r''-r'^2 within this segment.
        for u in _roots([b,2*c,3*d]):
            r = _evaluate(coeff,u,scale)[0]
            low,high = min(low,r),max(high,r)
        stationary = [2*a*c-b*b,6*a*d-2*b*c,-2*c*c,-4*c*d,-3*d*d]
        for u in (0.,*_roots(stationary)):
            r,slope,_ = _evaluate(coeff,u,scale)
            pressure = max(pressure,degrees(atan2(abs(slope),r)))
    return low,high,pressure
