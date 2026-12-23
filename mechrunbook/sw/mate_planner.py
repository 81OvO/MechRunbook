"""Infer a bounded set of native mates from posed geometry and independent target velocities."""

from copy import deepcopy
from fractions import Fraction
from itertools import combinations
from math import hypot, isclose
from pathlib import Path

from ..artifacts import _read, decode
from .mate_diagnose import (_Frame, _System, _constraints, _design, _intent, _supported_worm,
                            _target_rates, mate_diagnose)
from .mate_edit import mate_patch
from .mate_joints import (Catalog, _axis, _bindings, _compatible, _discovery, _equivalent,
                          _plane_offset, _publish, _save, _sha, _status, _verify_sources)
from .mates import (CONCENTRIC, DIRECTION, JOB_LIMIT, LENGTH, TRANSMISSIONS, _cross, _delta,
                    _dot, _encode, _matches, _mate, _read_local, _validate, _world, mate_prepare, mate_resolve)
from .validation import local, new_output, require


COMMANDS = {
    "mate-plan": "sw mate-plan DISCOVER --intent FILE [--catalog FILE] [--out NEW_DIR] : infer a joint plan",
    "mate-autofix": "sw mate-autofix ASSEMBLY --intent FILE [--catalog FILE] [--out NEW_DIR] : diagnose and repair a draft",
}

MAX_BODIES = 24
MAX_CANDIDATES = 256
MAX_TRIALS = 512
MAX_CHANGES = 3
MAX_DENOMINATOR = 10000
EPS = 1e-8


class _Stop(Exception):
    def __init__(self,code,message,alternatives=()):
        self.code = code
        self.message = message
        self.alternatives = list(alternatives)[:8]


def _sides(step):
    return tuple(step[k]["instance"] for k in ("a","b"))


def _set(step):
    return frozenset(_sides(step))


def _driven(motion):
    return motion and ("gains" not in motion or any(abs(v)>EPS for v in motion["gains"]))


def _ratio(x,y):
    """Return signed y/x only if the same proportionality holds for every drive."""
    i = max(range(len(x)),key=lambda j:abs(x[j]))
    if abs(x[i])<=EPS or abs(y[i])<=EPS:
        return None
    value = y[i]/x[i]
    if all(isclose(a*value,b,abs_tol=EPS,rel_tol=1e-8) for a,b in zip(x,y)):
        return value


def _on_axis(ref,bodies,motion):
    p,n = _world(ref,bodies[ref["instance"]])
    return _axis(n,motion["axis"]) and hypot(*_cross(_delta(p,motion["point_mm"]),n))<=LENGTH


def _gain(row,bodies,frame,targets):
    """Infer one nominal ratio/diameter and sign from the complete input basis."""
    kind = row["kind"]
    a,b = _sides(row)
    p,n = _world(row["a"],bodies[a])
    q,m = _world(row["b"],bodies[b])
    if kind=="rack_pinion":
        gain = _ratio([_dot(frame.read(t,b,q)[1],m) for t in targets],
                      [_dot(frame.read(t,a,p)[0],n) for t in targets])
        if gain is None or not EPS<abs(gain)*2<=10000:
            return None
        return dict(row,reverse=int(gain<0),pitch_diameter_mm=abs(gain)*2)
    if kind not in ("gear","worm_gear"):
        return None
    gain = _ratio([_dot(frame.read(t,a,p)[1],n) for t in targets],
                  [_dot(frame.read(t,b,q)[1],n if kind=="gear" else m) for t in targets])
    if gain is None:
        return None
    if "numerator" in row and isclose(row["numerator"]/row["denominator"],abs(gain),rel_tol=1e-8):
        return dict(row,reverse=int(gain>0))
    ratio = Fraction(abs(gain)).limit_denominator(MAX_DENOMINATOR)
    if not 0<ratio.numerator<=1000000 or not isclose(float(ratio),abs(gain),rel_tol=1e-8):
        return None
    return dict(row,reverse=int(gain>0),numerator=ratio.numerator,denominator=ratio.denominator)


def _rank_add(system,rows):
    trial = system.copy()
    for eq in rows:
        trial.add(eq,"candidate")
    return trial


class _Planner:
    def __init__(self,request,intent,catalog,repair):
        self.source = request
        self.intent = intent
        self.repair = repair
        self.discovery = _discovery(request)
        self.index = Catalog(self.discovery,catalog)
        self.bodies = self.index.bodies
        self.base = request["base"]
        _intent(intent,self.bodies)
        require(intent["base"]==self.base,"motion intent has a different base")
        if repair:
            _design(request)
        limits = [r["mate"].casefold() for r in intent.get("limits",[])]
        require(len(set(limits))==len(limits),"duplicate limit ID")
        self.frame = _Frame(self.bodies,self.discovery)
        self.frame.motions = {m["instance"]:m for m in intent["inputs"]+intent["followers"]}
        self.targets = _target_rates(intent,self.frame)
        self.n = len(self.frame.cols)*6
        self.goal = self.n-len(self.targets)
        self.drives = [m["instance"] for m in intent["inputs"]]
        self.order = [self.base,*self.drives,*sorted(m["instance"] for m in intent["followers"])]
        self.rigid = {frozenset(pair) for pair in intent["rigid_pairs"]}
        self.labels = {step["id"].casefold() for step in request["mates"]}
        self.labels.update(limit["mate"].casefold() for limit in intent.get("limits",[]))
        self.candidates = []
        self.reasons = []
        self.before = None
        self.diagnosis = None
        self.trials = 0
        self.next_id = 0
        self.branch = "automatic"
        self.support_rank = None
        self.budget = dict(max_instances=MAX_BODIES,max_candidates=MAX_CANDIDATES,
                           max_repair_trials=MAX_TRIALS,max_repair_changes=MAX_CHANGES,
                           max_ratio_denominator=MAX_DENOMINATOR)

    def _id(self,kind):
        while True:
            self.next_id += 1
            key = f"Joint{self.next_id:03}_{kind}"
            if key.casefold() not in self.labels:
                self.labels.add(key.casefold())
                return key

    def _describe(self,row):
        hits = {}
        for side in ("a","b"):
            ref = row[side]
            group = self.index.groups[ref["instance"]]
            hits[side] = [key for key,entity in group.items() if _matches(ref,entity)][:8]
        return dict(id=row["id"],kind=row["kind"],instances=list(_sides(row)),
                    references={side:row[side] for side in ("a","b")},matching_keys=hits)

    def _unique(self,rows,reason):
        if len(rows)>1:
            raise _Stop("ambiguous_geometry",reason,[self._describe(row) for row in rows[:8]])
        return rows[0] if rows else None

    def _add(self,row,reason):
        if len(self.candidates)>=MAX_CANDIDATES:
            raise _Stop("candidate_budget","too many compatible mates for bounded search")
        _mate(row,self.bodies,{},self.index.definitions)
        try:
            keys = _bindings(self.index,[row])[row["id"]]
        except ValueError as exc:
            raise _Stop("ambiguous_geometry",str(exc),[self._describe(row)]) from exc
        self.candidates.append(row)
        self.reasons.append(dict(id=row["id"],kind=row["kind"],instances=list(_sides(row)),
                                 keys=keys,reason=reason))

    def _pairs(self,a,b,kind):
        for row,_ in self.index.pair(a,b,kind,{},{}):
            if _compatible(row,self.frame,self.bodies,self.targets):
                yield row

    def _supports(self):
        """Prefer a grounded bearing, then a drive-side seat, then loop closure."""
        axes,seats,guides = [],[],[]
        for a,b in combinations(self.order,2):
            rigid = frozenset((a,b)) in self.rigid
            kind = "concentric_locked" if rigid else "concentric"
            found = []
            for row in self._pairs(a,b,kind):
                if abs(row["a"]["radius_mm"]-row["b"]["radius_mm"])>LENGTH:
                    continue
                if rigid and any(_driven(m) and m["kind"]=="rotation" and
                                 not _on_axis(row[k],self.bodies,m)
                                 for k,m in ((side,self.frame.motions.get(row[side]["instance"]))
                                             for side in ("a","b"))):
                    continue
                found.append(row)
                if len(found)>=2:
                    break
            if found:
                axis = self._unique(found,f"multiple compatible bearing axes between {a} and {b}")
                n = _world(axis["a"],self.bodies[a])[1]
                flat = [s for s in self._pairs(a,b,"coincident")
                        if _axis(_world(s["a"],self.bodies[a])[1],n)]
                opposed = [s for s in flat if s["alignment"]=="opposed"]
                seat = self._unique(opposed or flat,f"multiple axial seats between {a} and {b}")
                if seat:
                    axes.append((axis,seat))
                elif self.repair:
                    seats.append(axis)
            motion = self.frame.motions[b]
            if a==self.base and motion["kind"]=="translation" and _driven(motion):
                flat = list(self._pairs(a,b,"coincident"))
                if len(flat)>MAX_CANDIDATES:
                    raise _Stop("candidate_budget","too many possible guide planes for "+b)
                options = []
                for x,y in combinations(flat,2):
                    n,m = [_world(s["a"],self.bodies[a])[1] for s in (x,y)]
                    if abs(_dot(n,m))<=DIRECTION and _axis(_cross(n,m),motion["axis"]):
                        options.append((x,y))
                        if len(options)>=2:
                            break
                if len(options)>1:
                    raise _Stop("ambiguous_guide","multiple orthogonal guide pairs for "+b,
                                [[self._describe(s) for s in pair] for pair in options[:8]])
                if options:
                    guides.append(sorted(options[0],key=lambda r:r["alignment"]!="opposed"))
        connected = {self.base}
        for pair in guides:
            for row in pair:
                self._add(dict(row,id=self._id("guide")),"independent sliding guide plane")
            connected.update(_sides(pair[0]))
        # Breadth-first support order. Add the axial restraint along the tree,
        # then use only the remaining independent axis equations to close loops.
        while axes:
            edge = next((entry for entry in axes if len(_set(entry[0]) & connected)==1),None)
            if edge is None:
                break
            axis,seat = edge
            axes.remove(edge)
            connected.update(_sides(axis))
            self._add(dict(axis,id=self._id("axis")),"bearing on the rooted support tree")
            self._add(dict(seat,id=self._id("seat")),"axial seat on the rooted support tree")
        for axis,seat in axes:
            self._add(dict(axis,id=self._id("closure")),"independent loop closure axis")
        for axis in seats:
            self._add(dict(axis,id=self._id("axis")),"axis with retained or missing axial support")

    def _limits(self):
        for limit in self.intent.get("limits",[]):
            # An existing bound identifies its own endpoints. Preserve its datum.
            prior = next((r for r in self.source["mates"] if r["id"]==limit["mate"]
                          and r["kind"]=="limit_distance"),None)
            if prior:
                if limit["min_mm"]<=prior["distance_mm"]<=limit["max_mm"]:
                    row = dict(prior,min_mm=limit["min_mm"],max_mm=limit["max_mm"])
                    self._add(row,"limits on the original travel datum")
                continue
            options = []
            for b,motion in self.frame.motions.items():
                if motion["kind"]!="translation" or not _driven(motion):
                    continue
                for row,_ in self.index.pair(self.base,b,"parallel",{},{}):
                    p,n = _world(row["a"],self.bodies[self.base])
                    q,_ = _world(row["b"],self.bodies[b])
                    # Same-facing rear datums, opposite the positive travel axis.
                    if row["alignment"]!="aligned" or _dot(n,motion["axis"])>=0 or not _axis(n,motion["axis"]):
                        continue
                    signed = _dot(_delta(q,p),n)
                    d = abs(signed)
                    if d>LENGTH and limit["min_mm"]<=d<=limit["max_mm"]:
                        options.append(dict(row,id=limit["mate"],kind="limit_distance",distance_mm=d,
                                            flip=int(signed<0),min_mm=limit["min_mm"],max_mm=limit["max_mm"]))
            chosen = self._unique(options,"multiple travel datums for "+limit["mate"])
            if chosen:
                self._add(chosen,"same-facing rear datums along declared travel")

    def _transmissions(self):
        # A speed ratio at a linkage pose does not imply a physical gear.
        # Only pair pure rotations once structural constraints leave free spins.
        if any(m["kind"]=="twist" for m in self.frame.motions.values()):
            return
        supports = _System(self.n)
        for row in self.candidates:
            if row["kind"] not in TRANSMISSIONS:
                for eq in _constraints(row,self.bodies,self.frame)[0]:
                    supports.add(eq,row["id"])
        self.support_rank = supports.rank
        active = [b for b in self.order[1:] if self.frame.motions[b]["kind"]=="rotation"
                  and _driven(self.frame.motions[b])]
        for a,b in combinations(active,2):
            if frozenset((a,b)) in self.rigid:
                continue
            valid = []
            for row,_ in self.index.pair(a,b,"gear",{},{}):
                gain = _gain(row,self.bodies,self.frame,self.targets)
                if (gain and _compatible(gain,self.frame,self.bodies,self.targets) and
                        _supported_worm(supports,row,self.bodies,self.frame)):
                    valid.append(gain)
                    if len(valid)>=2:
                        break
            chosen = self._unique(valid,f"multiple speed-coupling axes between {a} and {b}")
            if chosen:
                self._add(dict(chosen,id=self._id("gear")),"parallel shafts with proportional target rates")

    def _solution(self,rows):
        if not rows:
            return None
        result = dict(self.discovery,operation="assemble",mates=rows)
        try:
            _validate(result)
            report = mate_diagnose(result,self.intent)
            if report["status"]!="OK":
                return None
            for row in rows:
                if row["kind"] in ("gear","worm_gear","rack_pinion"):
                    if not _compatible(row,self.frame,self.bodies,self.targets):
                        return None
            refs = mate_resolve(result,self.index.catalog)["bindings"]
            _encode(result)
        except ValueError:
            return None
        return result,report,refs

    def _plan(self):
        self._supports()
        self._limits()
        chosen = []
        system = _System(self.n)
        for row in self.candidates:
            rows,stop = _constraints(row,self.bodies,self.frame)
            updated = _rank_add(system,rows)
            if updated.rank>system.rank or stop is not None:
                chosen.append(row)
                system = updated
        self.support_rank = system.rank
        if system.rank<self.goal:
            self._transmissions()
            remaining = [r for r in self.candidates if r["kind"]=="gear"]
            while system.rank<self.goal:
                useful = []
                for row in remaining:
                    trial = _rank_add(system,_constraints(row,self.bodies,self.frame)[0])
                    if trial.rank>system.rank:
                        useful.append((row,trial))
                if not useful:
                    break
                # If several relations span the same missing rank, do not
                # choose a power path from the arbitrary order of part names.
                if len(useful)>self.goal-system.rank:
                    raise _Stop("ambiguous_transmission","multiple possible transmission paths",
                                [self._describe(row) for row,_ in useful[:8]])
                row,system = useful[0]
                chosen.append(row)
                remaining.remove(row)
        self.trials += 1
        solution = self._solution(chosen)
        if not solution:
            self.diagnosis = mate_diagnose(dict(self.discovery,operation="assemble",mates=chosen),self.intent)
            raise _Stop("unresolved_motion","no supported plan satisfies the requested independent motions",
                        [self._describe(r) for r in chosen[:8]])
        return solution,None

    def _replacement(self,row):
        kind = row["kind"]
        if kind=="gear":
            # A parallel hole away from the bearing produces the same scalar
            # rate. Rebind only the incorrect ends of this existing gear.
            wrong = []
            for side in ("a","b"):
                ref = row[side]
                motion = self.frame.motions.get(ref["instance"])
                if (motion and motion["kind"]=="rotation" and _driven(motion)
                        and not _on_axis(ref,self.bodies,motion)):
                    wrong.append(side)
            if wrong:
                choices = []
                for candidate,_ in self.index.pair(*_sides(row),kind,{},{}):
                    corrected = dict(row,**{k:candidate[k] for k in wrong})
                    corrected = _gain(corrected,self.bodies,self.frame,self.targets)
                    if corrected and _compatible(corrected,self.frame,self.bodies,self.targets):
                        # The unmodified side can occur repeatedly as the
                        # catalog is traversed. Count each corrected pair once.
                        if corrected not in choices:
                            choices.append(corrected)
                        if len(choices)>=2:
                            break
                return self._unique(choices,"multiple possible bearing axes for "+row["id"])
        if kind in ("gear","worm_gear","rack_pinion"):
            return _gain(row,self.bodies,self.frame,self.targets)
        if kind in CONCENTRIC:
            locked = _set(row) in self.rigid
            if kind=="concentric_locked" or locked:
                return dict(row,kind="concentric_locked" if locked else "concentric")
        if kind=="limit_distance":
            for limit in self.intent.get("limits",[]):
                if limit["mate"]==row["id"] and limit["min_mm"]<=row["distance_mm"]<=limit["max_mm"]:
                    return dict(row,min_mm=limit["min_mm"],max_mm=limit["max_mm"])
        return None

    def _search(self,actions,depth):
        original = self.source["mates"]
        for selected in combinations(actions,depth):
            touched = [key for _,key,_ in selected]
            if len(set(touched))!=len(touched):
                continue
            if self.trials>=MAX_TRIALS:
                raise _Stop("trial_budget","repair trial budget exhausted before uniqueness was established")
            self.trials += 1
            patch = dict(schema=1,remove=[],replace=[],add=[])
            for op,key,row in selected:
                patch[op].append(key if op=="remove" else row)
            removed = set(patch["remove"])|{r["id"] for r in patch["replace"]}
            kept = [m for m in original if m["id"] not in removed]
            rows = kept+patch["replace"]+patch["add"]
            result = self._solution(rows)
            if result:
                yield result,patch

    def _repair(self):
        prior = self.source["mates"]
        self.before = mate_diagnose(self.source,self.intent)
        if self.before["status"]=="OK":
            ok = self._solution(prior)
            if ok:
                self.branch = "unchanged"
                return ok,dict(schema=1,remove=[],replace=[],add=[])
        actions = []
        for row in prior:
            new = self._replacement(row)
            if new and row!=new:
                actions.append(("replace",row["id"],new))
        # A repeated row is interchangeable only when the two complete
        # definitions are identical apart from ID. Retain the earliest ID.
        signature = {}
        retain = set()
        for row in prior:
            key = _sha({k:v for k,v in row.items() if k!="id"})
            if key in signature:
                retain.add(signature[key])
            else:
                signature[key] = row["id"]
        actions.extend(("remove",m["id"],None) for m in prior if m["id"] not in retain)
        # Check direct one-step corrections first. They preserve an explicit
        # assembly topology and never introduce a new joint.
        immediate = list(self._search(actions,1))
        if immediate:
            self.branch = "direct"
            return self._select_fix(immediate)
        self._supports()
        self._limits()
        if not any(m["kind"] in TRANSMISSIONS for m in prior):
            self._transmissions()
        existing = {row["id"].casefold() for row in prior}
        bound = {_set(r) for r in prior if r["kind"]=="gear"}
        for row in self.candidates:
            if row["id"].casefold() in existing or row["kind"]=="gear" and _set(row) in bound:
                continue
            if any(_equivalent(m,dict(row,id=m["id"]),self.index) for m in prior):
                continue
            actions.append(("add",row["id"],row))
        self.branch = "bounded_search"
        for depth in range(1,MAX_CHANGES+1):
            pool = [a for a in actions if a[0]=="add"] if depth==1 else actions
            options = list(self._search(pool,depth))
            if options:
                return self._select_fix(options)
        raise _Stop("no_bounded_repair","no repair was found within the declared edit set and budget")

    def _select_fix(self,options):
        if len(options)>1:
            raise _Stop("ambiguous_repair","multiple equal-cost repairs, specify the intended constraint",
                        [patch for _,patch in options[:8]])
        return options[0]

    def run(self):
        if len(self.bodies)>MAX_BODIES:
            raise _Stop("instance_budget","maximum instance count for this planner exceeded")
        if self.repair:
            return self._repair()
        return self._plan()


def _dispatch(source,intent,catalog,out,base,repair):
    require(type(source) is dict and source.get("operation")==("assemble" if repair else "discover"),
            "use mate-plan on a discover request or mate-autofix on an assembly")
    require(type(source.get("mates")) is list and (repair or not source["mates"]),"invalid input mates")
    dest = new_output(out) if out is not None else None
    planner = _Planner(source,intent,catalog,repair)
    directory = _verify_sources(source,base)
    require(directory is None or dest is None or not dest.is_relative_to(directory),
            "output must be outside the part directory")
    operation = "autofix" if repair else "plan"
    report = _status(operation,"FAIL",**planner.index.info(),scope="instantaneous_at_spec_pose",
                     input_sha256=_sha(source),intent_sha256=_sha(intent),search_limits=planner.budget,
                     request=None,patch=None,patch_replayable=False,motion_verified=False,
                     optimality_proven=False)
    try:
        (result,diagnosis,bindings),patch = planner.run()
    except _Stop as stop:
        report.update(reason=stop.code,message=stop.message,alternatives=stop.alternatives,
                      diagnosis=planner.diagnosis)
        return report
    finally:
        report.update(before=planner.before,search_trials=planner.trials,candidates=planner.reasons,
                      branch=planner.branch,entity_pairs=planner.index.comparisons,
                      support_rank=planner.support_rank,target_rank=planner.goal)
    changes = sum(len(patch[k]) for k in ("remove","replace","add")) if repair else None
    if repair:
        changed = set(patch["remove"]) | {row["id"] for row in patch["replace"]}
        report["unchanged"] = [row["id"] for row in source["mates"] if row["id"] not in changed]
    if changes:
        try:
            report["patch_replayable"] = mate_patch(source,patch)["request"]==result
        except ValueError:
            # Disconnected and repeated baselines may be diagnosed and rebuilt,
            # but the normal patch API requires a fully valid assembly recipe.
            pass
    if directory is not None:
        result = dict(result,source_dir=str(directory))
    offsets = [_plane_offset(row,planner.bodies) for row in result["mates"]
               if row["kind"] in ("distance","limit_distance")]
    report.update(status="DRAFT",request=deepcopy(result),patch=deepcopy(patch),diagnosis=diagnosis,
                  bindings=bindings,request_sha256=_sha(result),changes=changes,plane_offsets=offsets,
                  ordered_mates=[row["id"] for row in result["mates"]])
    if dest is None:
        return report
    with _publish(dest) as staged:
        prepared = mate_prepare(result,staged/"job",base=base)
        prepared["artifact"] = str(dest/"job"/"job.json")
        report.update(status="PREPARED",prepared=prepared)
        with (staged/"request.json").open("xb") as handle:
            handle.write(_encode(result))
        if repair:
            _save(staged/"patch.json",patch)
        _save(staged/"report.json",report)
    return report


def mate_plan(discovery,intent,*,catalog=None,out=None,base="."):
    """Infer support, closure, guide, travel and nominal speed mates from an initial pose."""
    return _dispatch(discovery,intent,catalog,out,base,False)


def mate_autofix(request,intent,*,catalog=None,out=None,base="."):
    """Search conservative repairs, preserving all untouched mate definitions."""
    return _dispatch(request,intent,catalog,out,base,True)


def register(sub):
    for name,help_text in COMMANDS.items():
        p = sub.add_parser(name,allow_abbrev=False,help=help_text,description=help_text)
        p.add_argument("source",help="request JSON file or '-'")
        p.add_argument("--intent",required=True,help="independent motion intent JSON file")
        p.add_argument("--catalog",help="matching discovery catalog, required for imported geometry")
        p.add_argument("--out",help="stage the proposed job under a fresh directory")


def dispatch(args):
    stdin = args.source=="-"
    base = Path.cwd() if stdin else local(args.source).parent
    source = decode(_read("-",JOB_LIMIT)) if stdin else _read_local(args.source)
    catalog = _read_local(args.catalog,32<<20) if args.catalog is not None else None
    require(args.catalog is None or type(catalog) is dict,"expected a supplied catalog")
    op = mate_plan if args.operation=="mate-plan" else mate_autofix
    return op(source,_read_local(args.intent),catalog=catalog,out=args.out,base=base)
