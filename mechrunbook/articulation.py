"""Offline kinematic and travel evidence for an open chain of revolute joints."""

from math import atan2, cos, degrees, dist, hypot, radians, remainder, sin, sqrt

from .sw.validation import fields, require
from .verification.inputs import label, rows


# Numerical comparison tolerances apply only to CAD readbacks.
_MM, _DEG, _UNIT = 0.001, 0.001, 1e-5
_HOME = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
_KINDS = ("concentric", "coincident", "limit_distance")


def _num(x, name="coordinate", bound=1e7):
    require(type(x) in (float, int) and -bound <= x <= bound, "invalid " + name)
    return float(x)


def _flag(x):
    require(type(x) is bool, "expected a boolean")
    return x


def _vector(x, n=3, bound=1e7):
    return [_num(v, bound=bound) for v in rows(x, "vector", n, n)]


def _interval(x):
    a, b = _vector(x, 2, 720)
    require(0 < b-a < 360, "expected ordered interval shorter than a turn")
    return a, b


def _dot(x, y):
    return sum(a*b for a, b in zip(x, y))


def _cross(x, y):
    a, b, c = x
    i, j, k = y
    return b*k-c*j, c*i-a*k, a*j-b*i


def _rotate(m, x):
    # Each consecutive triple is a local basis vector expressed in the assembly.
    return [_dot(m[i:9:3], x) for i in range(3)]


def _point(m, p):
    return [a+b for a, b in zip(_rotate(m, p), m[9:])]


def _rank(vectors, n, tolerance):
    """Numerical rank by complete pivoting."""
    a = [v[:] for v in vectors]
    for i in range(min(n, len(a))):
        magnitude, k, j = max((abs(a[k][j]), k, j)
                              for k in range(i, len(a)) for j in range(i, n))
        if magnitude <= tolerance:
            return i
        a[i], a[k] = a[k], a[i]
        for row in a:
            row[i], row[j] = row[j], row[i]
        for row in a[i+1:]:
            f = row[i]/a[i][i]
            row[i:] = [x-f*y for x, y in zip(row[i:], a[i][i:])]
    return min(n, len(a))


def _constraint_rank(joints):
    """Assemble a dimensionless Jacobian at the interior reference pose."""
    n = len(joints)
    scale = max(1., *(hypot(*j.center) for j in joints))
    basis = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    matrix = []
    for i, joint in enumerate(joints):
        center = [x/scale for x in joint.center]
        # Equality of pivot velocities, then no relative tilt in either tangent.
        # A distance limit contributes no equality while strictly inside the range.
        block = [e+list(_cross(center, e)) for e in basis]
        block += [[0., 0., 0.]+list(e) for e in (joint.u, joint.v)]
        for coefficients in block:
            row = [0.]*(6*n)
            row[i*6:i*6+6] = coefficients
            if i:
                row[i*6-6:i*6] = [-x for x in coefficients]
            matrix.append(row)
    return _rank(matrix, 6*n, 1e-9)


def _limit_values(row):
    fields(row, "id", "advanced", "min_mm", "max_mm", "distance_mm")
    label(row["id"], "limit id")
    _flag(row["advanced"])
    return [_num(row[k], k, 1e8) for k in ("min_mm", "max_mm", "distance_mm")]


class _Joint:
    def __init__(self, item, check):
        fields(item, "id", "center_mm", "axis", "radial", "home_deg", "hard_deg", "work_deg", "stop")
        self.name = label(item["id"], "joint")
        self.center = _vector(item["center_mm"])
        self.axis = _vector(item["axis"])
        self.u = _vector(item["radial"])
        self.v = _cross(self.axis, self.u)
        require(abs(hypot(*self.axis)-1) < 1e-8 and abs(hypot(*self.u)-1) < 1e-8
                and abs(_dot(self.axis, self.u)) < 1e-8, "expected orthonormal axis and radial")
        self.home = _num(item["home_deg"], "home_deg", 720)
        self.hard = _interval(item["hard_deg"])
        self.work = _interval(item["work_deg"])
        low, high = self.work
        self.mid = (low+high)/2
        require(low+10*_DEG < self.home < high-10*_DEG, "home must be inside working travel")
        self.check = check
        self.pins = None
        self.report = dict(joint=self.name, travel_deg=high-low, hard_deg=list(self.hard),
                           work_deg=list(self.work))
        check(self.hard[0] < low-_DEG and self.hard[1] > high+_DEG, "stop.reserve", self.name)
        if item["stop"] is None:
            check(False, "stop.missing", self.name, missing=True)
        else:
            self._hardware(item["stop"])

    def _corner(self, r, angle, depth):
        t = radians(angle)
        return [p+r*(x*cos(t)+y*sin(t))-depth*z
                for p, x, y, z in zip(self.center, self.u, self.v, self.axis)]

    def _polar(self, p):
        d = [a-b for a, b in zip(p, self.center)]
        x, y = _dot(d, self.u), _dot(d, self.v)
        return hypot(x, y), degrees(atan2(y, x)), _dot(d, self.axis)

    def chord(self, angle):
        # The anchors are diametrically opposed at peak distance.
        a, b = self.radii
        return hypot(self.height, a-b, 2*sqrt(a*b)*cos(radians(angle-self.peak)/2))

    def _hardware(self, s):
        fields(s, "slot_mm", "key_mm", "slot_deg", "key_deg", "vertices_mm", "pins_mm", "sections")
        name, check = self.name, self.check
        si, so, depth = _vector(s["slot_mm"])
        ki, ko, height = _vector(s["key_mm"])
        require(0 < si < so and 0 < ki < ko and min(depth, height) > 0, "invalid annular sectors")
        slot, key = _interval(s["slot_deg"]), _interval(s["key_deg"])
        gaps = [ki-si, so-ko, depth-height]
        check(min(gaps) > _MM, "stop.fit", name)
        actual = [a-b for a, b in zip(slot, key)]
        check(max(abs(a-b) for a, b in zip(actual, self.hard)) <= _DEG, "stop.angle", name)
        vertices = rows(s["vertices_mm"], "vertex clouds", 2, 2)
        self.pins = [_vector(p) for p in rows(s["pins_mm"], "pin pair", 2, 2)]
        # Verify both radial walls on each member against independent vertex clouds.
        for j, (angles, radii, h) in enumerate(((slot, (si, so), depth), (key, (ki, ko), height))):
            cloud = [_vector(p) for p in rows(vertices[j], "vertices", 0, 4096)]
            corners = [self._corner(r, a+(self.home if j else 0), z)
                       for r in radii for a in angles for z in (0, h)]
            matches = [[k for k, v in enumerate(cloud) if dist(v, p) <= _MM] for p in corners]
            check(all(len(m) == 1 for m in matches) and len({m[0] for m in matches}) == 8,
                  "stop.key_walls" if j else "stop.slot_walls", name)
            check(sum(dist(v, self.pins[j]) <= _MM for v in cloud) == 1, "stop.pin", name)
        a, alpha, h1 = self._polar(self.pins[0])
        b, beta, h2 = self._polar(self.pins[1])
        self.radii, self.height = (a, b), h1-h2
        self.peak = self.mid + remainder(self.home+180+alpha-beta-self.mid, 360)
        check(min(a, b) > _MM and abs(self.peak-self.mid) <= _DEG, "stop.anchor_phase", name)
        self.minimum = self.chord(self.work[0])
        self.maximum = self.chord(self.peak)
        check(self.maximum-self.minimum > _MM and
              min(self.minimum-self.chord(x) for x in self.hard) > _MM, "stop.resolution", name)
        area = (ko-ki)*height
        # Nearest points of the two radial segments. Projection may hit the inner corner.
        side_gaps = []
        for hard, work in zip(self.hard, self.work):
            t = radians(hard-work)
            x = ki*cos(t)
            side_gaps.append(hypot(ki*sin(t), x-max(si, min(x, so))))
        check(area > 1e-4 and min(side_gaps) > _MM, "stop.flank_clearance", name)
        self.report.update(inferred_hard_deg=actual, clearances_mm=gaps, flank_area_mm2=area,
                           working_gaps_mm=side_gaps, peak_deg=self.peak, peak_mm=self.maximum,
                           minimum_mm=self.minimum, hard_chords_mm=[self.chord(x) for x in self.hard])
        seen = set()
        for row in rows(s["sections"], "sections", 0, 1024):
            fields(row, "angle_deg", "chord_mm", "overlap_mm3", "gap_mm", "contact_mm2")
            angle = _num(row["angle_deg"], "section angle", 720)
            chord = _num(row["chord_mm"])
            volume = _num(row["overlap_mm3"], "overlap_mm3", 1e21)
            # A circular sector can re-enter across the seam. Sum disjoint slot copies.
            start = slot[0]+remainder(key[0]+angle-slot[0], 360)
            width = key[1]-key[0]
            inside = sum(max(0., min(start+width, slot[1]+k)-max(start, slot[0]+k))
                         for k in (-360, 0, 360))
            expected = radians(max(0., width-inside))*(ko**2-ki**2)*height/2
            check(abs(chord-self.chord(angle)) <= _MM and volume >= 0 and
                  abs(volume-expected) <= max(1e-4, expected*1e-6), "stop.section", name)
            side = int(angle > self.mid)
            sign = 2*side-1
            at_work = abs(angle-self.work[side]) <= 1e-7
            at_hard = abs(angle-self.hard[side]) <= 1e-7
            if at_work or at_hard:
                gap = None if row["gap_mm"] is None else _num(row["gap_mm"])
                contact = None if row["contact_mm2"] is None else _num(row["contact_mm2"], "contact", 1e14)
                if gap is None or contact is None:
                    check(False, "stop.face_missing", name, missing=True)
                    continue
                check(gap >= 0 and contact >= 0 and
                      abs(gap-(0. if at_hard else side_gaps[side])) <= _MM and
                      abs(contact-(area if at_hard else 0.)) <= 1e-4, "stop.face", name)
                seen.add((side, "hard" if at_hard else "work"))
            else:
                require(row["gap_mm"] is None and row["contact_mm2"] is None,
                        "only working and hard stops accept flank data")
                past = sign*(angle-self.hard[side])
                if _DEG < past <= min(width, 360-(slot[1]-slot[0])) and volume > 1e-4:
                    seen.add((side, "beyond"))
        for i in (0, 1):
            for phase in ("hard", "work", "beyond"):
                check((i, phase) in seen, "stop.coverage", f"{name}/{2*i-1}/{phase}", missing=True)

    def measure(self, parent, child, context):
        center = dist(_point(parent, self.center), _point(child, self.center))
        axis = _rotate(parent, self.axis)
        tilt = dist(axis, _rotate(child, self.axis))
        left, right = _rotate(parent, self.u), _rotate(child, self.u)
        delta = degrees(atan2(_dot(axis, _cross(left, right)), _dot(left, right)))
        # Lift to the declared one-turn branch, independent of the request.
        angle = self.mid+remainder(self.home+delta-self.mid, 360)
        where = f"{context}/{self.name}"
        self.check(center <= _MM, "motion.pivot", where)
        self.check(tilt <= _UNIT, "motion.axis", where)
        self.check(self.work[0]-_DEG <= angle <= self.work[1]+_DEG, "motion.limit", where)
        error = 0.
        if self.pins is not None:
            chord = dist(_point(parent, self.pins[0]), _point(child, self.pins[1]))
            error = abs(chord-self.chord(angle))
            self.check(error <= _MM and self.minimum-_MM <= chord <= self.maximum+_MM,
                       "motion.chord", where)
        return angle, center, tilt, error, min(angle-self.hard[0], self.hard[1]-angle)

    def limit(self, row, mate_id, angle, context):
        where = f"{context}/{self.name}"
        if row is None:
            self.check(False, "limit.missing", where, missing=True)
            return
        low, high, actual = _limit_values(row)
        self.check(row["id"] == mate_id and row["advanced"], "limit.binding", where)
        self.check(0 < low < high and low-_MM <= actual <= high+_MM, "limit.bounds", where)
        if self.pins is None:
            return
        # Invert the actual minimum as well. Small chord errors near an extremum
        # can produce a large angular error, even when the length tolerance passes.
        a, b = self.radii
        if min(a, b) > _MM:
            x = ((low**2-self.height**2)-(a-b)**2)/(4*a*b)
            half = 2*degrees(atan2(sqrt(max(0., 1-x)), sqrt(max(0., x))))
            self.check(0 < x < 1 and abs(self.peak-half-self.work[0]) <= _DEG and
                       abs(self.peak+half-self.work[1]) <= _DEG, "limit.endpoints", where)
        self.check(abs(low-self.minimum) <= _MM and high > self.maximum+_MM, "limit.travel", where)
        if angle is not None:
            self.check(abs(actual-self.chord(angle)) <= _MM, "limit.readback", where)


def _same(x, y):
    return dist(x[9:], y[9:]) <= _MM and dist(x[:9], y[:9]) <= _UNIT


class _Review:
    def __init__(self, data):
        self.failed, self.missing, self.findings = set(), set(), []
        self.links = [label(k, "link") for k in rows(data["links"], "links", 2, 33)]
        self.n = n = len(self.links)-1
        self.joints = [_Joint(j, self.check) for j in rows(data["joints"], "joints", n, n)]
        self.names = [j.name for j in self.joints]
        require(len(set(self.links)) == n+1 and len(set(self.names)) == n, "duplicate link or joint")
        self.binding = {}
        self.limit_settings = {}
        self.samples = self.limits = self.mates = 0
        self.reserve = None
        self.errors = [0., 0., 0.]
        self.responses, self.trials = [], []
        self.topology = True

    def check(self, ok, code, where, missing=False):
        if not ok:
            (self.missing if missing else self.failed).add(code)
            if len(self.findings) < 96:
                self.findings.append(dict(code=code, where=where, status="UNVERIFIED" if missing else "FAIL"))

    def pose(self, poses, context, fixed):
        fields(poses, *self.links)
        self.samples += 1
        require(self.samples <= 16384, "too many pose records")
        matrices = []
        for i, k in enumerate(self.links):
            m = _vector(poses[k], 12)
            x, y, z = m[:3], m[3:6], m[6:9]
            rigid = max(abs(hypot(*v)-1) for v in (x, y, z)) < 1e-8
            self.check(rigid and abs(_dot(x, y)) < 1e-8 and dist(_cross(x, y), z) < 1e-8,
                       "motion.rigid", f"{context}/{k}")
            if i < fixed:
                self.check(_same(m, _HOME), "motion.fixed", f"{context}/{k}")
            matrices.append(m)
        q = []
        for i, joint in enumerate(self.joints):
            angle, center, tilt, chord, reserve = joint.measure(matrices[i], matrices[i+1], context)
            q.append(angle)
            self.errors = [max(old, v) for old, v in zip(self.errors, (center, tilt, chord))]
            self.reserve = reserve if self.reserve is None else min(self.reserve, reserve)
        return matrices, q

    def limit(self, i, row, angle, context):
        self.joints[i].limit(row, self.binding.get((i, "limit_distance")), angle, context)
        if row is not None:
            self.limits += 1
            bounds = [row["min_mm"], row["max_mm"]]
            prior = self.limit_settings.setdefault(i, bounds)
            self.check(dist(prior, bounds) <= _MM, "limit.drift", context+"/"+self.names[i])

    def limits_at(self, readings, q, context):
        seen = set()
        mapping = {v: k for (k, kind), v in self.binding.items() if kind == "limit_distance" and k is not None}
        for item in rows(readings, "limits", 0, self.n*2):
            require(type(item) is dict and "id" in item, "expected limit record")
            key = label(item["id"], "limit id")
            if key not in mapping:
                _limit_values(item)
                self.check(False, "limit.unexpected", context+"/"+key)
                continue
            i = mapping[key]
            self.check(i not in seen, "limit.duplicate", context+"/"+key)
            seen.add(i)
            self.limit(i, item, q[i] if q else None, context)
        self.check(len(seen) == self.n, "limit.coverage", context, missing=True)

    def stage(self, item):
        fields(item, "phase", "fixed", "mates", "limits", "poses")
        phase = item["phase"]
        require(phase in ("built", "reopened", "final"), "unknown assembly phase")
        fields(item["fixed"], *self.links)
        anchored = [_flag(item["fixed"][k]) for k in self.links] == [True]+[False]*self.n
        self.check(anchored, "assembly.ground", phase)
        adj = {frozenset(self.links[i:i+2]): i for i in range(self.n)}
        current = {}
        sound = True
        mates = rows(item["mates"], "mates", 0, self.n*6)
        self.mates = len(mates)
        for mate in mates:
            fields(mate, "id", "kind", "refs", "healthy", "locked")
            key = label(mate["id"], "mate id")
            kind = label(mate["kind"], "mate kind")
            refs = frozenset(label(k, "mate reference") for k in rows(mate["refs"], "refs", 2, 2))
            active, locked = _flag(mate["healthy"]), _flag(mate["locked"])
            pair = adj.get(refs), kind
            unique = pair not in current and key not in current.values()
            ok = active and not locked and kind in _KINDS and refs in adj and unique
            self.check(ok, "assembly.mate", phase+"/"+key)
            sound &= ok
            current[pair] = key
        complete = set(current) == {(i, k) for i in range(self.n) for k in _KINDS}
        self.check(complete, "assembly.constraints", phase)
        if not self.binding:
            self.binding = current
        stable = self.binding == current
        self.check(stable, "assembly.drift", phase)
        self.topology &= anchored and sound and complete and stable
        q = None
        if item["poses"] is None:
            self.check(False, "assembly.pose", phase, missing=True)
        else:
            _, q = self.pose(item["poses"], phase, self.n+1)
        self.limits_at(item["limits"], q, phase)
        return phase

    def trial(self, item):
        fields(item, "joint", "direction", "begin", "end", "replies", "samples", "limit")
        name, sign = item["joint"], item["direction"]
        require(name in self.names and type(sign) is int and sign in (-1, 1), "invalid trial")
        i = self.names.index(name)
        joint = self.joints[i]
        start, target = joint.home, joint.work[int(sign > 0)]
        ctx = f"{name}/{sign}"
        begin, end = _flag(item["begin"]), _flag(item["end"])
        self.check(begin and end, "trial.session", ctx)
        replies = [_flag(r) for r in rows(item["replies"], "drag replies", 0, 65536)]
        rejected = [j+1 for j, r in enumerate(replies) if not r]
        series = rows(item["samples"], "trial samples", 0, 4096)
        phases, over, observed, follower = [], [], [], set()
        values = {}
        touch = None
        max_error = other = retained = 0.
        previous, step, request, matrices = None, 0, start, []
        for j, row in enumerate(series):
            fields(row, "phase", "step", "command_deg", "poses")
            phase = row["phase"]
            require(phase in ("start", "held", "release", "rebuild"), "unknown sample phase")
            where = f"{ctx}/{j}"
            phases.append(phase)
            command = _num(row["command_deg"], "command_deg", 1080)
            idx = row["step"]
            require(type(idx) is int and 0 <= idx <= 65536, "invalid drag step")
            current, q = self.pose(row["poses"], where, self.n+1 if phase == "start" else i+1)
            if previous is not None:
                self.check(max(abs(a-b) for a, b in zip(q, previous)) < 180-_DEG,
                           "trial.ambiguous_step", where)
            predicted = min(joint.work[1], max(joint.work[0], command))
            error = abs(predicted-q[i])
            self.check(error <= _DEG, "trial.tracking", where)
            max_error = max(max_error, error)
            delta = [value-axis.home for value, axis in zip(q, self.joints)]
            other = max([other]+[abs(v) for k, v in enumerate(delta) if k != i])
            if phase == "start":
                self.check(idx == 0 and abs(command-start) <= _DEG, "trial.start", where)
            elif phase == "held":
                self.check(step < idx <= len(replies) and _DEG < sign*(command-request) < 180-_DEG,
                           "trial.sequence", where)
                if abs(command-target) <= _DEG:
                    self.check(touch is None and not over, "trial.touch_order", where)
                    touch = idx
                    values["touch"] = q[i]
                    self.responses.append(delta)
                elif sign*(command-target) > _DEG:
                    over.append(command)
                    observed.append(q[i])
                    self.check(idx == step+1, "trial.overpush_step", where)
                else:
                    self.check(not over and touch is None, "trial.approach_order", where)
                    values["approach"] = q[i]
                for k in range(i+1, self.n+1):
                    if not _same(current[k], _HOME):
                        follower.add(k)
            else:
                self.check(idx == step == len(replies) and abs(command-request) <= _DEG,
                           "trial.final_step", where)
                if previous is not None:
                    change = max(abs(a-b) for a, b in zip(q, previous))
                    retained = max(retained, change)
                    self.check(change <= _DEG and all(_same(a, b) for a, b in zip(current, matrices)),
                               "trial.retention", where)
            values[phase] = q[i]
            previous, step, request, matrices = q, idx, command, current
        pattern = ["start"]+["held"]*max(0, len(series)-3)+["release", "rebuild"]
        self.check(phases == pattern and "approach" in values and touch is not None,
                   "trial.phases", ctx, missing=True)
        hard = joint.hard[int(sign > 0)]
        self.check(len(over) >= 2 and sign*(over[-1]-hard) > _DEG,
                   "trial.overpush", ctx, missing=True)
        self.check(not rejected or (touch is not None and rejected[0] > touch),
                   "trial.rejection", ctx)
        if "held" in values:
            self.check(len(follower) == self.n-i, "trial.followers", ctx)
        self.limit(i, item["limit"], values.get("rebuild"), ctx)
        self.trials.append(dict(joint=name, direction=sign, target_deg=target, samples=len(series),
                                steps=len(replies), rejected_steps=rejected, overpush_deg=over,
                                measured_overpush_deg=observed,
                                touch_deg=values.get("touch"), last_held_deg=values.get("held"),
                                release_deg=values.get("release"),
                                rebuilt_deg=values.get("rebuild"), max_error_deg=max_error,
                                max_other_axis_change_deg=other, retention_change_deg=retained))
        return name, sign

    def run(self, data):
        phases = [self.stage(s) for s in rows(data["stages"], "stages", 0, 3)]
        expected = ["built", "reopened", "final"]
        self.check(phases == [k for k in expected if k in phases], "assembly.order", "stages")
        self.check(phases == expected, "assembly.coverage", "stages", missing=True)
        self.limits_at(data["added_limits"], [j.home for j in self.joints], "added")
        trials = [self.trial(s) for s in rows(data["trials"], "trials", 0, 4*self.n)]
        self.check(len(set(trials)) == len(trials), "trial.duplicate", "trials")
        self.check(set(trials) == {(k, d) for k in self.names for d in (-1, 1)},
                   "trial.directions", "trials", missing=True)
        rank = _rank(self.responses, self.n, 10*_DEG)
        self.check(rank == self.n, "motion.rank", "trials", missing=len(self.responses) < 2*self.n)
        constraints = None
        if self.topology and phases == expected:
            constraints = _constraint_rank(self.joints)
            self.check(constraints == 5*self.n, "assembly.mobility", "stages")
        functional = "FAIL" if self.failed else ("UNVERIFIED" if self.missing else "PASS")
        host = _host(data["host"], data["basis"])
        status = functional
        if host == "ERROR" or (functional == "PASS" and host == "UNVERIFIED"):
            status = host
        return dict(schema=1, status=status, basis=data["basis"], functional_status=functional,
                    host_status=host, host=data["host"], engineering_release=False, safety_release=False,
                    manual_drag_verified=False, native_status="NOT_RUN", samples=self.samples,
                    rank=rank, constraint_rank=constraints,
                    nominal_dof=6*self.n-constraints if constraints is not None else None,
                    mates=self.mates, limits=self.limits, trials=len(trials),
                    drag_steps=sum(t["steps"] for t in self.trials),
                    rejected_steps=sum(len(t["rejected_steps"]) for t in self.trials),
                    min_hard_reserve_deg=self.reserve,
                    max_center_closure_mm=self.errors[0] if self.samples else None,
                    max_axis_unit_vector_error=self.errors[1] if self.samples else None,
                    max_chord_residual_mm=self.errors[2] if self.samples and any(j.pins for j in self.joints) else None,
                    joints=[j.report for j in self.joints], trial_summary=self.trials,
                    failed=sorted(self.failed), unresolved=sorted(self.missing), findings=self.findings)


def _host(record, basis):
    if record is None:
        return "NOT_RUN" if basis == "synthetic" else "UNVERIFIED"
    fields(record, "exit_code", "worker_exit_code", "events", "documents_closed",
           "open_errors", "open_warnings", "rebuilds", "rebuild_failed")
    errors = rows(record["open_errors"], "open_errors", 0, 65536)
    warnings = rows(record["open_warnings"], "open_warnings", len(errors), len(errors))
    events = rows(record["events"], "incident ids", 0, 65536)
    for code in errors+warnings+events+[record[k] for k in ("exit_code", "worker_exit_code", "rebuilds")]:
        require(type(code) is int and -(2**31) <= code < 2**32, "invalid host code")
    require(record["rebuilds"] >= 0, "negative rebuild count")
    closed, failed = _flag(record["documents_closed"]), _flag(record["rebuild_failed"])
    worker = record["worker_exit_code"]
    if record["exit_code"] or events or any(errors) or worker not in (0, 3) or not closed or failed:
        return "ERROR"
    if (worker == 3 or not errors or record["rebuilds"] < max(1, warnings.count(32))
            or any(w not in (0, 32) for w in warnings)):
        return "UNVERIFIED"
    return "PASS"


def review(data: dict) -> dict:
    """Check reported spatial samples and sector-stop evidence. Never launches CAD."""
    fields(data, "schema", "basis", "links", "joints", "stages", "added_limits", "trials", "host")
    require(type(data["schema"]) is int and data["schema"] == 1, "expected schema 1")
    require(data["basis"] in ("synthetic", "api", "viewport", "manual"), "unknown evidence basis")
    return _Review(data).run(data)
