"""Continuous separation of serial rotary boxes, or straight installation moves.

Rigid frames use parent-coordinate offsets followed by local axis rotations.
A box encloses its part unless explicitly declared to be the entire solid.
"""
from dataclasses import dataclass
from itertools import combinations, product
from math import cos, sin, pi, radians, dist, hypot, isfinite

I = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))
ZERO = (0., 0., 0.)
ROUND = 1e-7   # mm, also the nominal seating tolerance
FACES = {s + x: (i, k) for i, x in enumerate("xyz") for s, k in (("+", 1), ("-", -1))}


def require(ok, text):
    if not ok:
        raise ValueError(text)


def fields(obj, keys, optional=""):
    require(type(obj) is dict and set(keys.split()) <= obj.keys()
            <= set((keys + " " + optional).split()), f"expected {keys} with optional {optional}")


def scalar(x, limit=1e5):
    require(type(x) in (float, int) and abs(x) <= limit and isfinite(x), "invalid scalar or out of range")
    return float(x)


def count(n, low, high):
    require(type(n) is int and low <= n <= high, f"expected integer in {low}..{high}")
    return n


def seq(arr, low, high):
    require(type(arr) is list and low <= len(arr) <= high, f"expected array of length {low}..{high}")
    return arr


def name(s):
    require(type(s) is str and s.strip() == s and 0 < len(s) <= 100 and s != "@floor", "bad identifier")
    return s


def vec(arr, n=3, limit=1e5):
    return tuple(scalar(x, limit) for x in seq(arr, n, n))


def add(a, b):
    return (a[0]+b[0], a[1]+b[1], a[2]+b[2])


def sub(a, b):
    return (a[0]-b[0], a[1]-b[1], a[2]-b[2])


def scale(a, k):
    return (a[0]*k, a[1]*k, a[2]*k)


def dot(a, b):
    return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def apply(r, v):
    return add(add(scale(r[0], v[0]), scale(r[1], v[1])), scale(r[2], v[2]))


def interpolate(a, b, t):
    if t in (0, 1):
        return a if not t else b
    return tuple(x+(y-x)*t for x, y in zip(a, b))


@dataclass(frozen=True)
class Box:
    key: str
    j: int
    center: tuple
    half: tuple
    solid: bool
    radius: float
    reach: tuple


def box(row, offsets, fixed=False):
    fields(row, "id center_mm size_mm kind" + ("" if fixed else " frame"))
    j = 0 if fixed else count(row["frame"], 0, len(offsets))
    c, h = vec(row["center_mm"]), scale(vec(row["size_mm"]), .5)
    require(min(h) > ROUND and row["kind"] in ("box", "envelope"), "invalid box size or kind")
    # Reach of any point about each upstream pivot, independent of joint angles.
    radii = [0.] * len(offsets)
    radius = hypot(*h)
    total = hypot(*c) + radius
    for i in reversed(range(j)):
        radii[i] = total
        total += hypot(*offsets[i])
    return Box(name(row["id"]), j, c, h, row["kind"] == "box", radius, tuple(radii))


def frames(joints, q):
    result = [(ZERO, I)]
    for (offset, axis), deg in zip(joints, q):
        p, r = result[-1]
        c, s = cos(radians(deg)), sin(radians(deg))
        columns = (add(add(scale(e, c), scale(cross(axis, e), s)),
                       scale(axis, dot(e, axis)*(1-c))) for e in I)
        result.append((add(p, apply(r, offset)), tuple(apply(r, x) for x in columns)))
    return result


def locate(b, transforms):
    p, r = transforms[b.j]
    return (add(p, apply(r, b.center)), r, b.half)


def extent(shape, axis):
    _, axes, h = shape
    return sum(h[i]*abs(dot(u, axis)) for i, u in enumerate(axes))


def gap(a, b, threshold):
    """Return any sufficient separating projection, or the largest signed SAT gap."""
    delta = sub(b[0], a[0])
    best = -float("inf")
    for axis in a[1] + b[1]:
        sep = abs(dot(delta, axis)) - extent(a, axis) - extent(b, axis)
        if sep > threshold:
            return sep
        best = max(best, sep)
    for x in a[1]:
        for y in b[1]:
            v = cross(x, y)
            length = hypot(*v)
            if length < 1e-12:
                continue
            sep = (abs(dot(delta, v)) - extent(a, v) - extent(b, v)) / length
            if sep > threshold:
                return sep
            best = max(best, sep)
    return best


def outward(shape, face):
    i, sign = FACES[face]
    return scale(shape[1][i], sign)


def corners(shape):
    c, r, h = shape
    return [add(c, apply(r, v)) for v in product(*[(-k, k) for k in h])]


class Scene:
    def __init__(self, d):
        fields(d, "mode joints bodies scope states stations clearance_mm budget",
               "payload seats floor_mm path_deg bidirectional")
        self.domain = d["mode"] == "domain"
        require(d["mode"] in ("domain", "path"), "unknown sweep mode")
        self.joints, self.bounds = [], []
        for row in seq(d["joints"], 1, 16):
            fields(row, "offset_mm axis limits_deg")
            axis = vec(row["axis"])
            require(abs(hypot(*axis)-1) < 1e-8, "expected a unit axis")
            self.joints.append((vec(row["offset_mm"]), scale(axis, 1/hypot(*axis))))
            lo, hi = vec(row["limits_deg"], 2, 3600)
            require(lo < hi, "empty joint range")
            self.bounds.append((lo, hi))
        n = len(self.joints)
        offsets = [x[0] for x in self.joints]
        self.clearance = scalar(d["clearance_mm"])
        require(self.clearance >= 0, "negative clearance")
        self.budget = count(d["budget"], 1, 2000000)
        self.checks = self.seated = 0
        scope = seq(d["scope"], 1, 4)
        self.scope = set(scope)
        require(len(scope) == len(self.scope) and self.scope <= {"self", "floor", "station", "payload"},
                "invalid or duplicate scope")
        self.bodies = [box(r, offsets) for r in seq(d["bodies"], 1, 256)]
        self.stations = [box(r, offsets, True) for r in seq(d["stations"], 0, 128)]
        require(bool(self.stations) == ("station" in scope), "station scope must include station geometry")
        require(("floor_mm" in d) == ("floor" in scope), "floor scope and elevation must agree")
        require(("payload" in d) == ("payload" in scope), "payload geometry and scope must agree")
        self.floor = scalar(d.get("floor_mm", 0))
        self.states = [name(x) for x in seq(d["states"], 1, 50000)]
        self.payloads = {}
        ids = [b.key for b in self.bodies + self.stations]
        if "payload" in d:
            payload = d["payload"]
            fields(payload, "held docks")
            held = box(payload["held"], offsets)
            require(held.j > 0, "attached payload needs a moving frame")
            ids.append(held.key)
            self.payloads["held"] = held
            require(type(payload["docks"]) is dict, "expected dock positions")
            for dock, center in payload["docks"].items():
                require(name(dock) not in ("none", "held"), "reserved dock name")
                self.payloads[dock] = box(dict(payload["held"], center_mm=center, frame=0), offsets)
            require(set(self.states) <= self.payloads.keys(), "missing payload state or dock")
        else:
            require(set(self.states) == {"none"}, "payload state requires geometry")
        require(len(ids) == len(set(ids)), "duplicate box id")
        # Avoid materializing a large pair product for every dock.
        require(len(set(self.states)) * len(self.bodies) *
                (len(self.bodies)+len(self.stations)+1) <= 300000,
                "too many boxes across distinct states")
        self.jobs = {}
        for state in sorted(set(self.states)):
            require(len(self.jobs) < 64, "too many distinct states")
            self.jobs[state] = self.pairs(state)
            require(self.jobs[state], "no interactions in scope")
        self.seats = {}
        for seat in seq(d.get("seats", []), 0, 1024):
            fields(seat, "pair faces state")
            a, b = seq(seat["pair"], 2, 2)
            faces = seq(seat["faces"], 2, 2)
            state = seat["state"]
            require(state in self.jobs and all(x in FACES for x in faces), "invalid seating condition")
            require(any(x.key == a and y and y.key == b for x, y in self.jobs[state]),
                    "seat needs an ordered, checked pair")
            key = (a, b, state)
            require(key not in self.seats, "duplicate seat")
            self.seats[key] = faces
        if self.domain:
            require(len(self.states) == 1 and not {"path_deg", "bidirectional"} & d.keys(),
                    "one state and no trajectory for a domain")
        else:
            self.path = [vec(q, n, 3600) for q in seq(d["path_deg"], 2, 50001)]
            self.both = d.get("bidirectional", False)
            require(len(self.states) == len(self.path)-1 and type(self.both) is bool, "invalid path states")

    def pairs(self, state):
        # A pair is evaluated in the earlier frame. Its common ancestors cancel.
        body, fixed = self.bodies, self.stations
        jobs = list(combinations(body, 2)) if "self" in self.scope else []
        jobs += list(product(fixed, body))
        work = self.payloads.get(state)
        if work:
            jobs += [(b, work) for b in fixed + body]
        result = [(a, b) if a.j <= b.j else (b, a) for a, b in jobs]
        if "floor" in self.scope:
            result += [(b, None) for b in body + ([work] if work else [])]
        return result

    def test(self, lo, hi, state):
        """A product of intervals in domain mode, a signed line segment otherwise."""
        q = interpolate(lo, hi, .5)
        delta = tuple(radians(abs(x-y))*.5 for x, y in zip(lo, hi))
        tf = frames(self.joints, q)
        located, ends, bounds = {}, [], {}
        issue = None
        for a, b in self.jobs[state]:
            if a.key not in located:
                located[a.key] = locate(a, tf)
            u = located[a.key]
            moving, start = (b, a.j) if b else (a, 0)
            idx = (moving.key, start)
            if idx not in bounds:
                bounds[idx] = sum(moving.reach[k]*delta[k] for k in range(start, moving.j))
            motion = bounds[idx]
            pad = self.clearance + ROUND + motion
            if b:
                if b.key not in located:
                    located[b.key] = locate(b, tf)
                v = located[b.key]
                if dist(u[0], v[0]) > a.radius+b.radius+pad:
                    continue
                sep = gap(u, v, pad)
                if sep > pad:
                    continue
                faces = self.seats.get((a.key, b.key, state))
                if faces:
                    # Face-normal cone over the whole interval and a lower bound
                    # on the signed support-plane distance of every corner.
                    angle = sum(delta[start:b.j])
                    if not ends:
                        ends = [frames(self.joints, t) for t in (lo, hi)]
                    if self.supported(a, b, u, v, faces, ends, angle, motion):
                        self.seated += 1
                        continue
            else:
                sep = u[0][2]-extent(u, I[2])-self.floor
                if sep > pad:
                    continue
            exact = a.solid and (b is None or b.solid)
            collision = exact and sep < -ROUND
            violation = exact and self.clearance > 0 and b is None and sep < self.clearance-ROUND
            bad = collision or violation
            reason = ("intersection" if collision else "clearance" if violation else
                      "envelope" if not exact and sep <= self.clearance+ROUND else "unresolved")
            row = dict(reason=reason, pair=[a.key, b.key if b else "@floor"], state=state,
                       q_deg=list(q), projection_mm=sep, motion_bound_mm=motion,
                       status="FAIL" if bad else "UNVERIFIED")
            if bad:
                return row
            if not issue or (reason == "envelope" and issue["reason"] != reason):
                issue = row
        return issue

    def supported(self, a, b, u, v, faces, ends, angle, motion):
        if dist(outward(u, faces[0]), scale(outward(v, faces[1]), -1))+angle > .001:
            return False

        def height(x, y):
            z = outward(x, faces[0])
            return dot(sub(y[0], x[0]), z) - extent(x, z) - extent(y, z)

        if self.domain:
            return height(u, v)-motion >= -ROUND
        # Bound interpolation error for each corner. For normalized time the
        # second derivative is bounded by reach * sum(abs(dq))**2.
        error = b.reach[a.j]*angle*angle/2 if a.j < b.j else 0.
        return min(height(locate(a, t), locate(b, t)) for t in ends) - error >= -ROUND

    def axial_separation(self, a, b):
        """Lower bound along a frame Z. The projection direction may rotate
        with the configuration. Sum angular changes by the triangle inequality.
        """
        def lower(p, h, j, k):
            angle = min(pi, sum(self.tilts[min(j,k):max(j,k)]))
            radius = hypot(abs(p[0])+h[0], abs(p[1])+h[1])
            def endpoint(z):
                length = hypot(z, radius)
                if z <= -length*cos(angle):
                    return -length
                return z*cos(angle)-radius*sin(angle)
            return min(endpoint(p[2]-h[2]), endpoint(p[2]+h[2]))

        if b is None:
            height = sum(lower(self.joints[i][0], ZERO, i, 0) for i in range(a.j))
            return height + lower(a.center, a.half, a.j, 0) - self.floor
        if a.j == b.j:
            return abs(a.center[2]-b.center[2])-a.half[2]-b.half[2]
        def project(k):
            first = sub(self.joints[a.j][0], a.center)
            axis_sum = sum(lower(self.joints[i][0], ZERO, i, k) for i in range(a.j+1, b.j))
            return lower(first, a.half, a.j, k) + axis_sum + lower(b.center, b.half, b.j, k)
        return max(project(k) for k in range(a.j, b.j+1))

    def domain_review(self):
        self.tilts = [0. if axis[:2] == (0., 0.) else radians(max(abs(x), abs(y)))
                      for ((_, axis), (x, y)) in zip(self.joints, self.bounds)]
        state = self.states[0]
        pending, proven = [], []
        for a, b in self.jobs[state]:
            bound = self.axial_separation(a, b)
            if bound > self.clearance + ROUND:
                proven.append(bound)
            else:
                pending.append((a, b))
        self.projected = len(proven)
        self.min_projection = min(proven, default=None)
        if not pending:
            return dict(status="PASS", reason="separated")
        self.jobs[state] = pending
        low, high = map(tuple, zip(*self.bounds))
        stack = [(low, high, 0)]
        while stack:
            if self.checks >= self.budget:
                return dict(status="UNVERIFIED", reason="budget", pending=len(stack))
            lo, hi, depth = stack.pop()
            self.checks += 1
            fault = self.test(lo, hi, self.states[0])
            if not fault:
                continue
            if fault["reason"] != "unresolved" or depth == 52 or not fault["motion_bound_mm"]:
                return dict(fault, cell_deg=[list(lo), list(hi)])
            parts = {b.key: b for b in self.bodies + self.stations}
            if self.payloads:
                work = self.payloads[state]
                parts[work.key] = work
            x, y = fault["pair"]
            i, end = (0, parts[x]) if y == "@floor" else (parts[x].j, parts[y])
            j = max(range(i, end.j), key=lambda k: end.reach[k]*(hi[k]-lo[k]))
            center = (lo[j]+hi[j])/2
            stack.extend([(lo[:j]+(center,)+lo[j+1:], hi, depth+1),
                          (lo, hi[:j]+(center,)+hi[j+1:], depth+1)])
        return dict(status="PASS", reason="separated")

    def segment(self, origin, target, state):
        cap, axis = 1., None
        for i, ((low, high), x, y) in enumerate(zip(self.bounds, origin, target)):
            if not low <= x <= high:
                return dict(status="FAIL", reason="initial_limit", joint=i+1, prefix_deg=None, fraction=0.)
            if not low <= y <= high:
                limit = ((low if y < low else high)-x)/(y-x)
                if axis is None or limit < cap:
                    cap, axis = limit, i
        def point(t):
            q = interpolate(origin, target, t)
            return tuple(min(h, max(l, v)) for v, (l, h) in zip(q, self.bounds))
        prefix, witness = None, None
        stack = [(0., cap, 0)]
        while stack:
            left, right, depth = stack.pop()
            if self.checks >= self.budget:
                return dict(status="FAIL" if witness or axis is not None else "UNVERIFIED",
                            reason="budget", witness=witness, prefix_deg=prefix, fraction=left, limit_joint=axis+1 if axis is not None else None)
            self.checks += 1
            issue = self.test(point(left), point(right), state)
            if not issue:
                prefix = list(point(right))
                continue
            if issue["status"] == "FAIL":
                witness = dict(issue, fraction=(left+right)/2)
            if depth == 24 or origin == target or left == right:
                return dict(status="FAIL" if witness or axis is not None else "UNVERIFIED",
                            reason=issue["reason"], bracket=[left, right], first_block=issue,
                            witness=witness, prefix_deg=prefix, fraction=left,
                            limit_joint=axis+1 if axis is not None else None)
            mid = (left+right)/2
            stack.extend([(mid, right, depth+1), (left, mid, depth+1)])
        if axis is not None:
            return dict(status="FAIL", reason="limit", joint=axis+1, prefix_deg=prefix, fraction=cap)
        return None

    def path_review(self):
        count_done = 0
        switches = []
        for i, (x, y) in enumerate(zip(self.states, self.states[1:]), 1):
            if x == y:
                continue
            # For a rectangular payload, compare its occupied volume at handoff.
            tf = frames(self.joints, self.path[i])
            before, after = (corners(locate(self.payloads[k], tf)) for k in (x, y))
            error = max(max(min(dist(a, b) for b in after) for a in before),
                        max(min(dist(a, b) for a in before) for b in after))
            if "held" not in (x, y) or error > 1e-6:
                return dict(status="FAIL", reason="discontinuous_payload", vertex=i,
                            mismatch_mm=error, verified_segments=0)
            switches.append(dict(vertex=i, states=[x, y], mismatch_mm=error))
        for reverse in range(1+int(self.both)):
            indices = range(len(self.states))
            for i in (reversed(indices) if reverse else indices):
                x, y = self.path[i:i+2]
                stop = self.segment(y, x, self.states[i]) if reverse else self.segment(x, y, self.states[i])
                if stop:
                    return dict(stop, segment=i, reverse=bool(reverse), verified_segments=count_done,
                                switches=switches)
                count_done += 1
        return dict(status="PASS", reason="separated", verified_segments=count_done, switches=switches)

    def run(self):
        sizes = {s: len(self.jobs[s]) for s in sorted(self.jobs)}
        result = self.domain_review() if self.domain else self.path_review()
        return dict(result, scope=sorted(self.scope), checks=self.checks, seating_tests=self.seated,
                    pairs_by_state=sizes, axial_proofs=getattr(self, "projected", None),
                    min_axial_bound_mm=getattr(self, "min_projection", None),
                    model="nominal boxes", braking_checked=False)


def review(data):
    """Check exactly one declared domain, path or installation."""
    require(type(data) is dict and "mode" in data, "expected a mode")
    if data["mode"] == "install":
        from .installation import review_installation
        result = review_installation(data)
    else:
        result = Scene(data).run()
    return dict(result, mode=data["mode"], engineering_release=False, safety_release=False)
