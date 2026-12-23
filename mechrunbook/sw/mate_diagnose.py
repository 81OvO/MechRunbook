"""Local differential diagnostics for instance-level mates. Never loads native code."""

from math import hypot, isclose, isfinite

from ..artifacts import _read, decode
from .mates import (CONCENTRIC, DIRECTION, JOB_LIMIT, LENGTH, MATE_LIMIT, TRANSMISSIONS,
                    _cam_geometry, _cross, _delta, _dot, _read_local, _result, _validate, _vector, _world)
from .validation import fields, identifier, number, require


COMMANDS = {
    "mate-diagnose": "sw mate-diagnose SPEC --intent FILE : check instantaneous input, followers and relative motion"
}

PIVOT = 1e-9
ZERO = 1e-8
BASIS = ([1.,0.,0.], [0.,1.,0.], [0.,0.,1.])


def _unit(v):
    length = hypot(*v)
    return [x/length for x in v]


def _subtract(row, other, factor):
    for j, value in other.items():
        row[j] = row.get(j,0.) - value*factor


class _System:
    """Sparse elimination. Each input has its own RHS for unit-response solves."""

    def __init__(self, n):
        self.n = n
        self.pivots = {}

    def copy(self):
        other = _System(self.n)
        other.pivots = self.pivots.copy()
        return other

    @property
    def rank(self):
        return len(self.pivots)

    def add(self, row, label, drive=None):
        # Scale before eliminating. Largest remaining coordinate becomes a pivot.
        scale = max(map(abs,row.values()),default=0.)
        if scale == 0:
            return False, set()
        row = {j:val/scale for j,val in row.items() if val}
        rhs = {} if drive is None else {drive:1./scale}
        support = set()
        for pivot,(values,outputs,labels) in self.pivots.items():
            factor = row.pop(pivot,0.)
            if factor:
                _subtract(row,values,factor)
                _subtract(rhs,outputs,factor)
                if abs(factor) > PIVOT:
                    support.update(labels)
        if not row:
            return False, support
        pivot = max(row,key=lambda j:abs(row[j]))
        denom = row.pop(pivot)
        require(isfinite(denom), "nonfinite elimination")
        if abs(denom) <= PIVOT:
            return False, support
        self.pivots[pivot] = ({j:v/denom for j,v in row.items() if v},
                              {j:v/denom for j,v in rhs.items() if v}, support | {label})
        return True, support

    def solve(self, *, free=None, drive=None):
        x = [0.] * self.n
        if free is not None:
            x[free] = 1.
        for pivot,(values,outputs,_) in reversed(self.pivots.items()):
            x[pivot] = outputs.get(drive,0.) - sum(v*x[j] for j,v in values.items())
        require(all(isfinite(v) for v in x), "nonfinite local solution")
        return x

    def nullspace(self):
        return [_unit(self.solve(free=j)) for j in range(self.n) if j not in self.pivots]


class _Frame:
    """Unknowns for each ungrounded instance are origin speed and angular rate."""

    def __init__(self, instances, spec):
        base = spec["base"]
        parts = {part["file"]:part for part in spec["parts"]}
        self.cams = {s["id"]:_cam_geometry(s,instances,parts)
                     for s in spec["mates"] if s["kind"]=="cam_follower"}
        self.origins = {name:item["origin_mm"] for name,item in instances.items()}
        self.cols = {name:6*i for i,name in enumerate(k for k in instances if k != base)}

    def row(self, a, b, n, point=None, weights=(1.,-1.)):
        # Angular projection if point is absent. Otherwise project v + w cross (p-o).
        row = {}
        for name,sign in zip((a,b),weights):
            if name not in self.cols:
                continue
            offset = self.cols[name]
            if point is not None:
                arm = _delta(point,self.origins[name])
                angular = _cross(arm,n)
                row.update({offset+j:sign*n[j] for j in range(3)})
            else:
                angular = n
            row.update({offset+3+j:sign*angular[j] for j in range(3)})
        return row

    def read(self, x, name, p):
        if name not in self.cols:
            return [0.,0.,0.], [0.,0.,0.]
        k = self.cols[name]
        w = x[k+3:k+6]
        v = _cross(w,_delta(p,self.origins[name]))
        return [x[k+j]+v[j] for j in range(3)], w


def _constraints(step, instances, frame):
    a,b = (step[side]["instance"] for side in ("a","b"))
    p,n = _world(step["a"],instances[a])
    kind = step["kind"]
    if kind=="cam_follower":
        # Smooth contact transmits only the normal component. A free roller
        # may spin independently, with no no-slip equation at the pitch point.
        ca,_,cb,_,normal = frame.cams[step["id"]]
        if step["a"]["surface"]=="cam_path":
            # The normal line passes through the roller center. Evaluating
            # the cam velocity there is equivalent to using the contact point.
            ca = cb
        row = frame.row(a,None,normal,ca)
        row.update(frame.row(b,None,normal,cb,weights=(-1.,0.)))
        return [row], None
    if kind == "rack_pinion":
        # v_rack [mm/s] = signed pitch radius [mm] * pinion omega [rad/s].
        # This is the requested direction, not a measured native convention.
        _,axis = _world(step["b"],instances[b])
        radius = step["pitch_diameter_mm"]/2
        row = frame.row(a,None,n,p)
        row.update(frame.row(b,None,axis,weights=(radius if step["reverse"] else -radius,0.)))
        return [row], None
    if kind == "worm_gear":
        # Each angular velocity projects onto its own signed shaft.
        _,m = _world(step["b"],instances[b])
        row = frame.row(a,None,n,weights=(step["numerator"],0.))
        factor = -step["denominator"] if step["reverse"] else step["denominator"]
        row.update(frame.row(b,None,m,weights=(factor,0.)))
        return [row], None
    if kind == "gear":
        # Nominal external gear equation in one common axis convention.
        sign = -1. if step["reverse"] else 1.
        return [frame.row(a,b,n,weights=(step["numerator"],sign*step["denominator"]))], None
    u = _unit(_cross(n, BASIS[0] if abs(n[0]) < .8 else BASIS[1]))
    v = _cross(n,u)
    rows = [frame.row(a,b,u),frame.row(a,b,v)]
    limit = None
    if kind in CONCENTRIC:
        rows.extend((frame.row(a,b,u,p),frame.row(a,b,v,p)))
        if kind=="concentric_locked":
            rows.append(frame.row(a,b,n))
    elif kind in ("coincident","distance"):
        rows.append(frame.row(a,b,n,p))
    elif kind == "limit_distance":
        # Test free travel separately, without turning the interval into a lock.
        limit = frame.row(a,b,n,p)
    else:
        require(kind == "parallel", "unsupported local mate model")
    return rows, limit


def _supported_rack(system, step, instances, frame):
    """Check actual joint support before the transmission can hide an unwanted mode."""
    a,b = (step[k]["instance"] for k in ("a","b"))
    p,n = _world(step["a"],instances[a])
    q,axis = _world(step["b"],instances[b])
    probe = system.copy()
    # A has no angular speed and B's axis point is stationary. Neither
    # body's allowed velocity may have a transverse component.
    for e in BASIS:
        probe.add(frame.row(a,None,e),"rack orientation")
        probe.add(frame.row(b,None,e,q),"pinion center")
    for name,direction,point in ((a,n,p),(b,axis,None)):
        u = _unit(_cross(direction,BASIS[0] if abs(direction[0]) < .8 else BASIS[1]))
        for side in (u,_cross(direction,u)):
            probe.add(frame.row(name,None,side,point),"transverse")
    if probe.rank!=system.rank:
        return False
    # Before meshing, both scalar motions must be independent.
    probe.add(frame.row(a,None,n,p),"rack stroke")
    probe.add(frame.row(b,None,axis),"pinion spin")
    return probe.rank==system.rank+2


def _supported_worm(system, step, instances, frame):
    """Each axis line must be stationary, with two independent spins before meshing."""
    probe = system.copy()
    spins = []
    for side in ("a","b"):
        ref = step[side]
        name = ref["instance"]
        center,axis = _world(ref,instances[name])
        for e in BASIS:
            probe.add(frame.row(name,None,e,center),"worm center")
        u = _unit(_cross(axis,BASIS[0] if abs(axis[0])<.8 else BASIS[1]))
        for direction in (u,_cross(axis,u)):
            probe.add(frame.row(name,None,direction),"worm tilt")
        spins.append(frame.row(name,None,axis))
    if probe.rank!=system.rank:
        return False
    for spin in spins:
        probe.add(spin,"worm spin")
    return probe.rank==system.rank+2


def _cam_support_issue(system, step, frame):
    """Probe the unmeshed support space without building a global nullspace."""
    a,b = (step[k]["instance"] for k in ("a","b"))
    p,n,q,m,normal = frame.cams[step["id"]]
    probe = system.copy()
    for name,axis,center in ((a,n,p),(b,m,q)):
        u = _unit(_cross(axis,BASIS[0] if abs(axis[0]) < .8 else BASIS[1]))
        for direction,point in ((axis,center),(u,None),(_cross(axis,u),None)):
            if probe.add(frame.row(name,None,direction,point),"cam support")[0]:
                return "unsupported_cam_motion"

    spin = frame.row(a,None,n)
    radial = step["a"]["surface"]=="cam_path"
    outward = _unit(_cross(n,_cross(_delta(q,p),n))) if radial else normal
    stroke = frame.row(b,None,outward,q)
    # Prescribing cam spin must determine its center velocity uniquely. Its
    # speed per radian is the eccentricity of the fixed parallel bearing.
    rotor = system.copy()
    if not rotor.add(spin,"cam spin",0)[0]:
        return "cam_spin_blocked"
    for e in BASIS:
        if rotor.add(frame.row(a,None,e,p),"cam center")[0]:
            return "cam_axis_not_fixed"
    va,_ = frame.read(rotor.solve(drive=0),a,p)
    if radial:
        # Lift comes from the profile. The spindle center remains fixed.
        # An interval of zero slope is a valid dwell.
        if hypot(*va)>LENGTH:
            return "radial_cam_off_axis"
    elif hypot(*va)<=LENGTH:
        return "cam_zero_eccentricity"
    elif abs(_dot(normal,va))<=LENGTH:
        return "cam_dead_center"

    # A single scalar projection must determine the complete follower center
    # velocity. Retain axial spin freedom and reject tangent-only travel.
    slide = system.copy()
    if not slide.add(stroke,"normal stroke",0)[0]:
        return "cam_missing_normal_travel"
    for e in BASIS:
        if slide.add(frame.row(b,None,e,q),"follower center")[0]:
            return "cam_follower_not_guided"
    vb,_ = frame.read(slide.solve(drive=0),b,q)
    if abs(_dot(outward,vb))<=DIRECTION*hypot(*vb):
        return "cam_missing_normal_travel"
    if radial:
        if hypot(*_cross(vb,outward))>DIRECTION*hypot(*vb):
            return "radial_cam_offset_guide"
    if not rotor.add(stroke,"independent follower")[0]:
        return "cam_coupled_support"
    return None


def _transmission_check(spec, instances):
    """Check complete jobs only. Draft composition may add the supports later."""
    steps = spec["mates"]
    if not any(s["kind"] in ("concentric_locked","rack_pinion","cam_follower","worm_gear") for s in steps):
        return [], None
    frame = _Frame(instances,spec)
    system = _System(6*len(frame.cols))
    issues = []
    drives, limits = [], []
    for step in steps:
        if step["kind"] in TRANSMISSIONS:
            drives.append(step)
            continue
        rows,limit = _constraints(step,instances,frame)
        if limit is not None:
            limits.append((step,limit))
        old = system.rank
        locked = step["kind"]=="concentric_locked"
        for row in (rows[:-1] if locked else rows):
            system.add(row,step["id"])
        if locked:
            # An independent spin lock cannot make a duplicated axis valid.
            if system.rank==old:
                issues.append(("redundant_concentric",step))
            added,_ = system.add(rows[-1],step["id"])
            if not added:
                issues.append(("redundant_rotation_lock",step))
        elif limit is None and old==system.rank:
            issues.append(("redundant_or_singular",step))
    for step in drives:
        if step["kind"]=="worm_gear" and not _supported_worm(system,step,instances,frame):
            issues.append(("unsupported_worm_motion",step))
        if step["kind"]=="rack_pinion" and not _supported_rack(system,step,instances,frame):
            issues.append(("unsupported_rack_motion",step))
        if step["kind"]=="cam_follower":
            code = _cam_support_issue(system,step,frame)
            if code:
                issues.append((code,step))
    for step in drives:
        rows,_ = _constraints(step,instances,frame)
        added,_ = system.add(rows[0],step["id"])
        if not added:
            issues.append(("redundant_transmission",step))
    dof = system.n-system.rank
    for step,row in limits:
        added,_ = system.add(row,step["id"])
        if not added:
            issues.append(("travel_locked_or_repeated",step))
    if not dof:
        issues.append(("no_remaining_mobility",steps[-1]))
    return issues, dof


def _design(spec):
    """Allow disconnected and duplicate steps to reach the diagnostic report."""
    require(type(spec) is dict and spec.get("operation") == "assemble", "assemble request required")
    mates = spec.get("mates")
    require(type(mates) is list and len(mates) <= MATE_LIMIT, f"expected up to {MATE_LIMIT} mates")
    if not mates:
        return _validate(dict(spec, operation="discover"),draft=True)
    # Keep repeated constraints for rank diagnosis. Validate the part set once,
    # even when a large design contains a duplicate mate.
    return _validate(spec,draft=True,diagnose=True)


def _intent(intent, instances):
    require(type(intent) is dict, "expected intent object")
    fields({"limits":[], **intent}, "schema","base","inputs","followers","rigid_pairs","limits")
    require(type(intent["schema"]) is int and intent["schema"] == 1, "expected intent schema 1")
    base = identifier(intent["base"])
    require(base in instances, "unknown intent base")
    drives, followers = intent["inputs"], intent["followers"]
    require(type(drives) is list and type(followers) is list and len(drives) >= 1 and
            len(drives)+len(followers) == len(instances)-1, "describe every moving instance exactly once")
    names = {base}
    for i,item in enumerate(drives+followers):
        require(type(item) is dict and item.get("kind") in ("rotation","translation","twist"),
                "expected rotation, translation or twist")
        keys = ["instance","kind","axis"]
        if item["kind"] != "translation":
            keys.append("point_mm")
        if i >= len(drives):
            keys.append("gains")
        if item["kind"] == "twist":
            require(i >= len(drives), "twist is for followers only")
            keys.append("point_gains")
        fields(item,*keys)
        ident = identifier(item["instance"])
        require(ident not in names and ident in instances, "duplicate or unknown intent instance "+ident)
        names.add(ident)
        _vector(item["axis"],3,1)
        require(abs(hypot(*item["axis"])-1) <= 1e-8, "unit axis required")
        if "point_mm" in item:
            _vector(item["point_mm"],3,1e6)
        if "gains" in item:
            _vector(item["gains"],len(drives),1e12)
        if "point_gains" in item:
            points = item["point_gains"]
            require(type(points) is list and len(points)==len(drives), "one velocity per input required")
            for v in points:
                _vector(v,3,1e12)
    pairs = intent["rigid_pairs"]
    require(type(pairs) is list and len(pairs)<=256, "expected rigid_pairs array")
    seen = set()
    for pair in pairs:
        require(type(pair) is list and len(pair)==2 and all(identifier(x) in instances for x in pair),
                "expected two known rigid partners")
        key = frozenset(pair)
        require(len(key)==2 and key not in seen, "duplicate or reflexive rigid pair")
        seen.add(key)
    limits = intent.get("limits",[])
    require(type(limits) is list and len(limits)<=MATE_LIMIT, "expected limits array")
    seen = set()
    for limit in limits:
        fields(limit,"mate","min_mm","max_mm")
        name = identifier(limit["mate"])
        require(name not in seen and number(limit["min_mm"],"min_mm",0,1e5) <
                number(limit["max_mm"],"max_mm",0,1e5), "duplicate or invalid limit")
        seen.add(name)


def _target_rates(intent, frame):
    """Construct the requested velocity field independently of the actual mates."""
    drives = intent["inputs"]
    targets = [[0.]*(6*len(frame.cols)) for _ in drives]
    for i,item in enumerate(drives+intent["followers"]):
        name = item["instance"]
        origin = frame.origins[name]
        col = frame.cols[name]
        arm = _delta(origin,item.get("point_mm",origin))
        for j,field in enumerate(targets):
            gain = float(i==j) if i<len(drives) else item["gains"][j]
            along = [gain*v for v in item["axis"]]
            if item["kind"]=="translation":
                field[col:col+3] = along
            else:
                v = _cross(along,arm)
                if item["kind"]=="twist":
                    v = [x+y for x,y in zip(v,item["point_gains"][j])]
                field[col:col+6] = v+along
    return targets


def _violates(row, x):
    terms = [value*x[k] for k,value in row.items()]
    residual = abs(sum(terms))
    scale = max(map(abs,row.values()),default=0.)
    return residual > max(scale*ZERO, 1e-7*sum(map(abs,terms)))


def _different(x, y):
    return not isclose(x,y,abs_tol=ZERO,rel_tol=1e-7)


def _velocity_errors(motion, velocities):
    """Which forbidden components occur anywhere in the local nullspace?"""
    spin = slip = False
    for v,w in velocities:
        if motion["kind"] == "translation":
            spin |= hypot(*w)>ZERO
            slip |= hypot(*_cross(v,motion["axis"]))>ZERO
        else:
            spin |= hypot(*_cross(w,motion["axis"]))>ZERO
            slip |= motion["kind"]=="rotation" and hypot(*v)>ZERO
    return spin,slip


def mate_diagnose(spec, intent):
    """Compare one initial pose with independent signed velocity requirements."""
    if type(spec) is dict and "edit" in spec:
        from .mate_edit import validate_edit
        _, spec = validate_edit(spec)
    instances, free = _design(spec)
    _intent(intent,instances)
    frame = _Frame(instances,spec)
    system = _System(6*len(frame.cols))
    related = {name:[] for name in instances}
    issues, rank_rows, stops, boundaries = [], [], [], []
    for step in spec["mates"]:
        for side in ("a","b"):
            related[step[side]["instance"]].append(step["id"])

    def issue(code, names, *, mates=None, **info):
        if mates is None:
            mates = sorted({mate for name in names for mate in related[name]})
        issues.append(dict(code=code, instances=names, mates=mates, **info))

    targets = []
    conflicts = []
    if spec["base"] != intent["base"]:
        issue("wrong_base",[spec["base"],intent["base"]])
    else:
        targets = _target_rates(intent,frame)
    for name in free:
        issue("disconnected",[name])
    problems,_ = _transmission_check(spec,instances)
    for code,step in problems:
        if step["kind"] in ("cam_follower","worm_gear") or code in ("unsupported_rack_motion","redundant_rotation_lock",
                                                     "redundant_transmission","redundant_concentric"):
            hint = {"remedy":"Choose a different initial cam phase."} if code=="cam_dead_center" else {}
            issue(code,[step[k]["instance"] for k in ("a","b")],mates=[step["id"]],**hint)
    for step in spec["mates"]:
        mid = step["id"]
        names = [step[k]["instance"] for k in ("a","b")]
        rows, limit = _constraints(step,instances,frame)
        for j,target in enumerate(targets):
            if any(_violates(row,target) for row in rows):
                conflicts.append(dict(mate=mid,instances=names,input=intent["inputs"][j]["instance"]))
        before = system.rank
        prior = set()
        for row in rows:
            _, labels = system.add(row,mid)
            prior.update(labels)
        gained = system.rank-before
        rank_rows.append(dict(id=mid,instances=names,kind=step["kind"],
                              equations=len(rows),added_rank=gained))
        if limit is not None:
            stops.append((step,names,limit))
            for edge in ("min_mm","max_mm"):
                if abs(step["distance_mm"]-step[edge]) <= 1e-5:
                    boundaries.append(dict(mate=mid,at=edge))
        elif not gained:
            issue("redundant_or_singular",names,mates=[mid],dependent_on=sorted(prior-{mid}))

    bounded = system.copy()
    for step,names,row in stops:
        added, prior = bounded.add(row,step["id"])
        if not added:
            issue("travel_locked_or_repeated",names,mates=[step["id"]],dependent_on=sorted(prior))
    if "limits" in intent:
        desired = {x["mate"]:x for x in intent["limits"]}
        for step,names,_ in stops:
            expected = desired.pop(step["id"],None)
            if expected is None or any(abs(step[k]-expected[k])>1e-5 for k in ("min_mm","max_mm")):
                issue("wrong_limit",names,mates=[step["id"]],expected=expected,
                      actual={k:step[k] for k in ("min_mm","max_mm")})
        for name in desired:
            issue("missing_limit",[],mates=[name])

    modes = system.nullspace()
    drives = intent["inputs"]
    if len(modes) != len(drives):
        issue("underconstrained" if len(modes)>len(drives) else "insufficient_mobility",
              list(frame.cols),expected=len(drives),actual=len(modes))
    controlled = system.copy()
    for i,item in enumerate(drives):
        name = item["instance"]
        p = frame.origins[name] if item["kind"]=="translation" else None
        row = frame.row(name,None,item["axis"],p)
        ok, labels = controlled.add(row,"input:"+name,i)
        if not ok:
            issue("input_blocked_or_dependent",[name],dependent_on=sorted(labels))
    rank = controlled.rank-system.rank
    residual = controlled.nullspace()
    rates = [controlled.solve(drive=i) for i in range(len(drives))] if rank==len(drives) else []
    stationary, responses = [], []
    for i,motion in enumerate(drives+intent["followers"]):
        name = motion["instance"]
        axis = motion["axis"]
        point = motion.get("point_mm",frame.origins[name])
        spin,slip = _velocity_errors(motion,(frame.read(x,name,point) for x in modes))
        if spin:
            issue("unexpected_rotation",[name])
        if slip:
            issue("unexpected_translation",[name])
        col = frame.cols.get(name)
        uncontrolled = col is not None and any(hypot(*x[col:col+6])>ZERO for x in residual)
        if uncontrolled:
            issue("uncontrolled_motion",[name])
        resp = dict(instance=name, related_mates=related[name], point_mm=list(point),
                    gains=None, point_gains=None, angular_gains=None)
        responses.append(resp)
        if not rates or uncontrolled:
            continue
        vectors = [frame.read(x,name,point) for x in rates]
        translation = motion["kind"]=="translation"
        gains = [_dot(v if translation else w,axis) for v,w in vectors]
        resp.update(gains=gains,point_gains=[v for v,w in vectors],angular_gains=[w for v,w in vectors])
        if i < len(drives):
            continue
        for j,(actual,expected) in enumerate(zip(gains,motion["gains"])):
            source = drives[j]["instance"]
            v,w = vectors[j]
            if hypot(*v,*w)<=ZERO:
                stationary.append(dict(input=source,instance=name))
            if _different(actual,expected):
                if abs(actual)<=ZERO:
                    code = "zero_response_at_pose"
                elif actual*expected<0:
                    code = "wrong_direction"
                else:
                    code = "wrong_ratio"
                issue(code,[source,name],expected=expected,actual=actual)
            if motion["kind"]=="twist":
                target = motion["point_gains"][j]
                if any(_different(a,b) for a,b in zip(v,target)):
                    issue("wrong_point_velocity",[source,name],expected=target,actual=v)

    for a,b in intent["rigid_pairs"]:
        # Compare both velocity fields at the same physical point. Rigid parts
        # rotating together need not have equal velocities at their own origins.
        point = frame.origins[a]
        spin = slip = False
        for x in modes:
            va,wa = frame.read(x,a,point)
            vb,wb = frame.read(x,b,point)
            spin |= hypot(*_delta(wa,wb))>ZERO
            slip |= hypot(*_delta(va,vb))>ZERO
        if spin:
            issue("relative_rotation",[a,b])
        if slip:
            issue("relative_translation",[a,b],point_mm=list(point))
    if not issues and conflicts:
        for item in conflicts:
            issue("incompatible_motion",item["instances"],mates=[item["mate"]],input=item["input"])
    return _result("mate-diagnose","FAIL" if issues else "OK", name=spec["name"],
                   scope="instantaneous_at_spec_pose", expected_dof=len(drives),
                   instantaneous_dof=len(modes),constraint_rank=system.rank, input_rank=rank,
                   uncontrolled_dof=len(residual),inputs=[x["instance"] for x in drives],
                   mate_ranks=rank_rows,responses=responses,issues=issues,incompatible_mates=conflicts,
                   limit_boundaries=boundaries,stationary_at_pose=stationary,
                   full_travel_verified=False,native_direction_verified=False,
                   references_verified=False,motion_verified=False,cad_started=False)


def register(sub):
    parser = sub.add_parser("mate-diagnose",allow_abbrev=False,help=COMMANDS["mate-diagnose"])
    parser.add_argument("source",help="assembly request JSON or '-'")
    parser.add_argument("--intent",required=True,help="independent motion intent JSON")


def dispatch(args):
    spec = decode(_read("-",JOB_LIMIT)) if args.source=="-" else _read_local(args.source)
    return mate_diagnose(spec,_read_local(args.intent))
