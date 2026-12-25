"""Inverse motion and geometric checks on each complete straight stroke."""
from math import atan2, cos, degrees, dist, hypot, pi, sin, sqrt

from ..verification.inputs import rational


class Stop(Exception):
    def __init__(self, reason, status="FAIL", **where):
        self.reason, self.status, self.where = reason, status, where


def _reach(start, end, origin, r, l, threshold, axis):
    # The chord can pass through the inner forbidden disk between reachable
    # samples. Squared radius is convex. Check its projection and both ends.
    x, y = rational(start[0])-rational(origin), rational(start[1])
    dx, dy = rational(end[0])-rational(start[0]), rational(end[1])-y
    d2 = dx*dx+dy*dy
    nearest = min(1, max(0, -(x*dx+y*dy)/d2)) if d2 else 0
    r, l = rational(r), rational(l)
    minimum = 1
    for s in (0, 1, nearest):
        radius2 = (x+dx*s)**2+(y+dy*s)**2
        cosine = (radius2-r*r-l*l)/(2*r*l)
        sine2 = 1-cosine*cosine
        where = dict(axis=axis, fraction=float(s), radius_mm=sqrt(float(radius2)))
        if sine2 < 0:
            raise Stop("unreachable", **where)
        if sine2 == 0:
            raise Stop("serial_singularity", **where)
        if sine2 < rational(threshold)**2:
            raise Stop("serial_margin", sine=sqrt(float(sine2)), **where)
        minimum = min(minimum, sine2)
    return sqrt(float(minimum))


def _progress(u):
    if u > .5:
        return 1-_progress(1-u)
    return u**3*(10+u*(-15+6*u))


def _rate(u):
    return 30*(u*(1-u))**2


def _forward(elbows, length, assembly):
    (cx, cy), (dx, dy) = elbows
    gap = hypot(dx-cx, dy-cy)
    if not 0 < gap < 2*length:
        raise Stop("forward_resolution", "UNVERIFIED", gap_mm=gap)
    scale = assembly*sqrt((length-gap/2)*(length+gap/2))/gap
    return [(cx+dx)/2-(dy-cy)*scale, (cy+dy)/2+(dx-cx)*scale]


class Stroke:
    """The two crank angles are lifted continuously, even across atan2 cuts."""
    def __init__(self, geometry, a, b, duration, threshold, phi, assembly):
        self.a, self.b = a, b
        self.dx, self.dy = b[0]-a[0], b[1]-a[1]
        self.length = hypot(self.dx, self.dy)
        self.duration, self.threshold = duration, threshold
        self.origins = (0, geometry["base_mm"])
        self.r, self.l = geometry["crank_mm"], geometry["rod_mm"]
        self.signs = geometry["elbows"]
        self.serial = [_reach(a, b, origin, self.r, self.l, threshold, i)
                       for i, origin in enumerate(self.origins)]
        if max(self.r, self.l, *self.origins) > 1e4*min(self.r, self.l):
            raise Stop("length_resolution", "UNVERIFIED")
        self.phi = phi or [atan2(a[1], a[0]-o) for o in self.origins]
        self.assembly = assembly

    def bearings(self, point):
        # A straight reachable chord cannot sweep pi radians about a base pin.
        for origin, phi in zip(self.origins, self.phi):
            x0, y0 = self.a[0]-origin, self.a[1]
            x, y = point[0]-origin, point[1]
            yield phi+atan2(x0*y-y0*x, x0*x+y0*y)

    def inverse(self, s):
        p = [self.a[0]+s*self.dx, self.a[1]+s*self.dy] if 0 < s < 1 else list(self.a if s == 0 else self.b)
        q, elbows, rods, serial = [], [], [], []
        r, l = self.r, self.l
        for o, sign, phi in zip(self.origins, self.signs, self.bearings(p)):
            cosine = ((p[0]-o)**2+p[1]**2-r*r-l*l)/(2*r*l)
            if abs(cosine) >= 1:
                raise Stop("inverse_resolution", "UNVERIFIED", fraction=s)
            angle = phi+sign*atan2(l*sqrt(1-cosine*cosine), r+l*cosine)
            q.append(angle)
            c, d = cos(angle), sin(angle)
            x, y = o+r*c, r*d
            elbows.append([x,y])
            wx, wy = (p[0]-x)/l, (p[1]-y)/l
            rods.append((wx,wy))
            serial.append(c*wy-d*wx)
            if sign*serial[-1] >= 0 or abs(hypot(wx,wy)-1) > 1e-9:
                raise Stop("elbow_resolution", "UNVERIFIED", fraction=s)

        (x1,y1), (x2,y2) = rods
        parallel = x1*y2-y1*x2
        sign = 1 if parallel > 0 else -1
        if abs(parallel) <= 1e-10:
            raise Stop("parallel_singularity", fraction=s, sine=abs(parallel))
        if self.assembly is not None and self.assembly != sign:
            raise Stop("assembly_change", fraction=s, sine=parallel)
        if abs(parallel) < self.threshold-1e-10:
            raise Stop("parallel_margin", fraction=s, sine=abs(parallel))
        self.assembly = sign
        projection = [x*self.dx+y*self.dy for x,y in rods]
        return p, q, elbows, serial, abs(parallel), projection

    def frame(self, u, start_time):
        p, q, elbows, serial, parallel, projections = self.inverse(_progress(u))
        forward = _forward(elbows, self.l, self.assembly)
        residual = max(dist(p, forward), *(abs(dist(p,c)-self.l) for c in elbows))
        if residual > 1e-8*min(self.r, self.l):
            raise Stop("forward_residual", "UNVERIFIED", u=u, residual_mm=residual)
        rpm = [dot*_rate(u)*30/(pi*self.r*sine*self.duration)
               for dot,sine in zip(projections, serial)]
        return dict(t_s=start_time+self.duration*u, point_mm=p, elbows_mm=elbows,
                    q_deg=list(map(degrees, q)), q_rpm=rpm, forward_mm=forward, residual_mm=residual,
                    sines=[abs(serial[0]), abs(serial[1]), parallel])

    def cover(self, bounds):
        # Within arc distance h of a cell center, each rod direction changes
        # by <= h/(l*m), and each crank angle by <= h/(r*m). m is the
        # minimum |sin(crank, rod)| over the whole chord from _reach.
        cells = [(j/64, (j+1)/64) for j in reversed(range(64))]
        count = 0
        while cells:
            a, b = cells.pop()
            count += 1
            sa, sb = _progress(a), _progress(b)
            h = (sb-sa)*self.length/2
            _, q, _, serial, parallel, dots = self.inverse((sa+sb)/2)
            sweep = [h/(self.l*m) for m in self.serial]
            lower = parallel-sum(sweep)-1e-10
            if lower < self.threshold:
                if b-a <= 2**-20 or count >= 4096:
                    raise Stop("parallel_interval", "UNVERIFIED", u=[a,b], lower=lower)
                cells.extend([((a+b)/2,b), (a,(a+b)/2)])
                continue
            bounds["intervals"] += 1
            bounds["min_sines"][2] = min(bounds["min_sines"][2], lower)
            speed = _rate(max(a, min(.5, b)))/self.duration
            for i,m in enumerate(self.serial):
                bounds["min_sines"][i] = min(bounds["min_sines"][i], m)
                # q_s = dot(rod, chord)/(r*sin(crank, rod)) with unit rod.
                # Use the tighter of the global and local lower bounds.
                denominator = max(m, abs(serial[i])-sweep[i]-h/(self.r*m)-1e-10)
                numerator = min(self.length, abs(dots[i])+self.length*(sweep[i]+1e-10))
                slope = numerator/(self.r*denominator)
                half_range = (sb-sa)*slope/2+1e-10
                bounds["q_min_deg"][i] = min(bounds["q_min_deg"][i], degrees(q[i]-half_range))
                bounds["q_max_deg"][i] = max(bounds["q_max_deg"][i], degrees(q[i]+half_range))
                upper = speed*slope*30/pi*(1+1e-10)
                bounds["q_peak_rpm"][i] = max(bounds["q_peak_rpm"][i], upper)


def trace(spec, geometry):
    frames, phi, assembly, time = [], None, None, 0.
    steps = spec["steps"]
    bounds = dict(min_sines=[1.,1.,1.], intervals=0, q_min_deg=[float("inf")]*2,
                  q_max_deg=[-float("inf")]*2, q_peak_rpm=[0.,0.])
    points = spec["points_mm"]
    for j,duration in enumerate(spec["durations_s"]):
        try:
            stroke = Stroke(geometry, points[j], points[j+1], duration, spec["min_sine"], phi, assembly)
            for k in range(0 if j == 0 else 1, steps+1):
                frames.append(stroke.frame(k/steps, time))
            stroke.cover(bounds)
            phi = list(stroke.bearings(points[j+1]))
            assembly = stroke.assembly
            time += duration
        except Stop as e:
            e.where.update(segment=j)
            raise
    bounds["q_travel_deg"] = [hi-lo for lo,hi in zip(bounds["q_min_deg"], bounds["q_max_deg"])]
    bounds["sample_peak_rpm"], bounds["sample_travel_deg"] = [], []
    for i in range(2):
        values = [f["q_deg"][i] for f in frames]
        peak = max(abs(f["q_rpm"][i]) for f in frames)
        bounds["sample_peak_rpm"].append(peak)
        bounds["sample_travel_deg"].append(max(values)-min(values))
        if (peak > bounds["q_peak_rpm"][i] or min(values) < bounds["q_min_deg"][i]
                or max(values) > bounds["q_max_deg"][i]):
            raise Stop("bound_resolution", "UNVERIFIED", axis=i)
    return dict(assembly=assembly, bounds=bounds, frames=frames,
                max_residual_mm=max(f["residual_mm"] for f in frames))
