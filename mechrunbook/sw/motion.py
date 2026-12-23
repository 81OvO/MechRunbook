"""Read native pose evidence. This module cannot launch or manipulate CAD."""
import json
import math
from pathlib import PureWindowsPath
import re

from .. import __version__, api
from .validation import fields, require, number, new_output
from .motion_plan import plan


def motion_plan(request, out=None):
    """Plan assembly constraints for a trusted geometry binder, without opening CAD."""
    spec = plan(request)
    if out is None:
        return spec
    dest = new_output(out)
    name = "snapshot.json" if spec["mode"] == "snapshot" else "motion.json"
    body = json.dumps(spec, ensure_ascii=True, allow_nan=False, indent=2) + "\n"
    dest.mkdir(parents=True)
    with (dest/name).open("x", encoding="utf-8", newline="\n") as f:
        f.write(body)
    return dict(spec, artifact=str(dest/name))


def _v(raw, n, bound=1e8):
    require(type(raw) is list and len(raw) == n, "wrong vector size")
    return tuple(number(x, "coordinate", -bound, bound) for x in raw)


def _dot(a,b):
    return sum(x*y for x,y in zip(a,b,strict=True))


def _sub(a,b):
    return tuple(x-y for x,y in zip(a,b,strict=True))


def _add(a,b):
    return tuple(x+y for x,y in zip(a,b,strict=True))


def _mul(a,r):
    return tuple(x*r for x in a)


def _cross(a,b):
    x,y,z = a
    p,q,r = b
    return (y*r-z*q,z*p-x*r,x*q-y*p)


def _turn(v, axis, angle):
    t = math.radians(math.remainder(angle,360))
    c,s = math.cos(t),math.sin(t)
    return _add(_add(_mul(v,c),_mul(_cross(axis,v),s)),_mul(axis,_dot(axis,v)*(1-c)))


def _angle(before, after, axis):
    # Local basis vectors in world coordinates. Signed rotation about a world axis.
    sine = sum(_dot(_cross(a,b),axis) for a,b in zip(before,after,strict=True))
    cosine = sum(_dot(a,b) for a,b in zip(before,after,strict=True))-1
    return math.degrees(math.atan2(sine,cosine))


def _error(a,b):
    # Frobenius distance between proper rotations is 2*sqrt(2)*sin(theta/2).
    d = math.sqrt(sum(math.dist(x,y)**2 for x,y in zip(a,b,strict=True))/8)
    return math.degrees(2*math.asin(min(1,d)))


def _pose(array):
    a = _v(array,16)
    axes = a[:3],a[3:6],a[6:9]
    require(a[12:]==(1,0,0,0), "scale or unused MathTransform fields")
    require(all(abs(_dot(x,y)-(i==j))<=1e-7 for i,x in enumerate(axes)
                for j,y in enumerate(axes)) and _dot(_cross(*axes[:2]),axes[2])>0,
            "expected a proper orthogonal rotation")
    return axes,_mul(a[9:12],1000)


def _relative(child, parent):
    """Child basis and origin expressed in the measured parent frame."""
    axes,pos = parent
    def local(v):
        return tuple(_dot(v,u) for u in axes)
    return tuple(local(v) for v in child[0]),local(_sub(child[1],pos))


def _layout(spec, pivots):
    parts = {p["id"]:p for p in spec["parts"]}
    require(type(pivots) is dict and set(pivots)=={k for k,p in parts.items()
            if p["kind"]=="revolute"}, "supply a pivot on every revolute axis")
    centers = {k:_v(v,3) for k,v in pivots.items()}
    roots = {spec["base"]:None}
    for key in parts:
        k = key
        while k!=spec["base"] and parts[k]["kind"]=="rigid":
            k = parts[k]["parent"]
        roots[key] = None if k==spec["base"] else k
    return parts,centers,roots


def _motion(spec, layout, key, phase, origin):
    parts,centers,roots = layout
    k = roots[key]
    if k is None:
        return origin
    axis = parts[k]["axis"]
    q = spec["rates"][k]*phase
    axes,pos = origin
    if k in centers:
        center = centers[k]
        return tuple(_turn(v,axis,q) for v in axes),_add(center,_turn(_sub(pos,center),axis,q))
    return axes,_add(pos,_mul(axis,q))


class _Check:
    def __init__(self, spec, pivots):
        self.configure(spec, _layout(spec, pivots), spec["input"])

    def configure(self, spec, layout, driver):
        self.spec = spec
        self.layout = layout
        self.roots = layout[2]
        self.driver = driver
        self.axis = self.layout[0][self.driver]["axis"]
        self.angle = spec["angle_tol_deg"]
        self.length = spec["length_tol_mm"]
        self.issues = []
        self.total = 0
        self.stages = 0
        self.acquisition = {}
        self.peak_part = {k:dict(rotation_deg=0.0,position_mm=0.0) for k in self.roots}
        self.peaks = {"rotation_deg":0.0, "position_mm":0.0, "witness_mm":0.0}

    def issue(self, code, part=None, **details):
        self.total += 1
        if len(self.issues)<50:
            self.issues.append(dict(stage=self.stage,code=code,component=part,**details))

    def poses(self, raw):
        require(type(raw) is dict and raw.keys()==self.roots.keys(),
                "exact component set including base and rigid attachments required")
        return {k:_pose(arr) for k,arr in raw.items()}

    def compare(self,k,actual,expected,tag):
        diff = _error(actual[0],expected[0])
        pos = math.dist(actual[1],expected[1])
        self.peaks["rotation_deg"] = max(self.peaks["rotation_deg"],diff)
        self.peaks["position_mm"] = max(self.peaks["position_mm"],pos)
        item = self.peak_part[k]
        item["rotation_deg"] = max(item["rotation_deg"],diff)
        item["position_mm"] = max(item["position_mm"],pos)
        if diff>self.angle or pos>self.length:
            self.issue(tag,k,rotation_error_deg=diff,position_error_mm=pos,
                       angle_limit_deg=self.angle,length_limit_mm=self.length)

    def linkage(self, poses, target):
        raw = _angle(self.first[self.driver][0],poses[self.driver][0],self.axis)
        phase = target+math.remainder(raw-target,360)
        if abs(phase-target)>self.angle:
            self.issue("input_missed",self.driver,actual_deg=phase,target_deg=target)
        lo,hi = self.spec["travel_deg"]
        if phase < lo-self.angle or phase > hi+self.angle:
            self.issue("input_stop_overrun",self.driver,actual_deg=phase)
        for k,pose in poses.items():
            if k in self.spec["rates"] and k not in self.layout[1]:
                slide = self.layout[0][k]
                travel = _dot(_sub(pose[1],self.first[k][1]),slide["axis"])
                a,b = slide["limits_mm"]
                if travel<a-self.length or travel>b+self.length:
                    self.issue("linear_stop_overrun",k,actual_mm=travel)
            expected = _motion(self.spec,self.layout,k,phase,self.first[k])
            tag = ("base_drift" if self.roots[k] is None else
                   "axis_drift" if k==self.driver else "linkage_or_drift")
            prior = self.total
            self.compare(k,pose,expected,tag)
            if self.total!=prior or k==self.spec["base"]:
                continue
            part = self.layout[0][k]
            if part["kind"]=="rigid":
                # Equal and opposite small errors can be hidden by world tolerances.
                parent = part["parent"]
                self.compare(k,_relative(pose,poses[parent]),
                             _relative(self.first[k],self.first[parent]),"rigid_relative_drift")
            elif k!=self.driver and part["parent"]!=self.driver:
                # Also compare the local ratio to the measured intermediate driver.
                parent = part["parent"]
                axis = self.layout[0][parent]["axis"]
                nominal = phase*self.spec["rates"][parent]
                measured = _angle(self.first[parent][0],poses[parent][0],axis)
                actual = nominal+math.remainder(measured-nominal,360)
                equivalent = actual/self.spec["rates"][parent]
                local_expected = _motion(self.spec,self.layout,k,equivalent,self.first[k])
                self.compare(k,pose,local_expected,"transmission_relative_drift")
        self.stages += 1
        return phase

    def capture(self, label, frame, target, hold=None, initial=False):
        self.stage = label
        fields(frame,"poses","witness_mm","fixed","dof","mate_errors","free_components")
        poses = self.poses(frame["poses"])
        witnesses = frame["witness_mm"]
        require(type(witnesses) is dict and witnesses.keys()==poses.keys(),
                "one independently measured material point per component required")
        points = {k:_v(v,3,1e11) for k,v in witnesses.items()}
        for key in ("fixed","mate_errors","free_components"):
            rows = frame[key]
            require(type(rows) is list and all(type(x) is str and x.strip() for x in rows),
                    "invalid "+key)
        require(type(frame["dof"]) is int,"integer DOF required")
        if frame["fixed"]!=[self.spec["base"]]:
            self.issue("fixed_set",actual=frame["fixed"])
        if frame["dof"]!=1 or frame["mate_errors"] or frame["free_components"]:
            self.issue("constraint_failure",dof=frame["dof"],mate_errors=frame["mate_errors"],
                       unconstrained=frame["free_components"])
        if initial:
            self.first = poses
            self.markers = {}
            for k,(axes,pos) in poses.items():
                arm = _sub(points[k],pos)
                self.markers[k] = tuple(_dot(arm,v) for v in axes)
                root = self.roots[k]
                if root in self.layout[1]:
                    radial = _cross(_sub(points[k],self.layout[1][root]),self.layout[0][root]["axis"])
                    require(math.hypot(*radial)>self.length*2, "witness too close to axis: "+k)
        for k,(axes,pos) in poses.items():
            expected = pos
            for q,v in zip(self.markers[k],axes,strict=True):
                expected = _add(expected,_mul(v,q))
            drift = math.dist(expected,points[k])
            self.peaks["witness_mm"] = max(self.peaks["witness_mm"],drift)
            if drift>self.length:
                self.issue("measurement_disagreement",k,distance_mm=drift,limit_mm=self.length)
            if hold is not None:
                self.compare(k,poses[k],hold[k],"retention_failure")
                if k!=self.spec["base"] and self.layout[0][k]["kind"]=="rigid":
                    parent = self.layout[0][k]["parent"]
                    self.compare(k,_relative(poses[k],poses[parent]),
                                 _relative(hold[k],hold[parent]),"rigid_retention_failure")
        phase = self.linkage(poses,target)
        return poses,phase

    def report(self, op, source, **details):
        return dict(schema=1,version=__version__,tool="sw "+op,operation=op,
                    status="FAIL" if self.total and source!="drag_api" else "UNVERIFIED",
                    record_status="FAIL" if self.total else "WITHIN_LIMITS",
                    client_drag_status="UNVERIFIED",native_status="NOT_RUN",
                    assessment=("该接口未验证。仅凭 API 记录无法判断图形客户端手拖能力。"
                                if source=="drag_api" else "仅判定所给记录，客户端手拖能力待独立核验。"),
                    scope="offline_pose_evidence",source=source,plan_sha256=self.spec["plan_sha256"],
                    checked_frames=self.stages,maximum_errors=self.peaks,by_part=self.peak_part,violations=self.total,
                    issues=self.issues,issues_truncated=self.total>len(self.issues),
                    within_checked_limits=self.total==0,motion_verified=False,engineering_release=False,
                    cad_started=False,**details)


def _spec(request,data):
    spec = plan(request)
    require(spec["mode"]=="movable","static snapshot has no drag acceptance")
    require(type(data) is dict and type(data.get("schema")) is int and data["schema"]==1 and
            data.get("plan_sha256")==spec["plan_sha256"],"motion plan digest or schema mismatch")
    return spec


def motion_pair(request, frames):
    """Diagnose an incomplete pair. Never substitute it for the hand-drag evidence."""
    spec = _spec(request,frames)
    fields(frames,"schema","plan_sha256","pivots_mm","before","after","delta_deg",
           *(["source"] if "source" in frames else []))
    source = frames.get("source","two_frames")
    require(source in ("two_frames","drag_api","synthetic","native_client"),"unknown measurement source")
    test = _Check(spec,frames["pivots_mm"])
    delta = number(frames["delta_deg"],"delta_deg",-179.999999,179.999999)
    require(abs(delta)>2*test.angle, "input displacement too small")
    lo,hi = spec["travel_deg"]
    delta = max(lo,min(hi,delta))
    require(abs(delta)>2*test.angle,"no resolved travel in this direction")
    test.stage = "pair"
    test.first = test.poses(frames["before"])
    test.stages = 1
    test.peaks["witness_mm"] = None
    after = test.poses(frames["after"])
    actual = test.linkage(after,delta)
    return test.report("motion-pair",source,measured_input_deg=actual,
                       frames_sha256=api.digest(frames),
                       scope_note="endpoint check only; turns, constraints, witnesses and retention not assessed")


def _path(value, name):
    require(type(value) is str and re.fullmatch(r"[A-Za-z]:[\\/][^:<>|?*\x00-\x1f]+",value),
            "canonical local Windows path required")
    path = PureWindowsPath(value)
    require(not path.is_reserved() and path.name.lower()==name.lower()+".sldasm" and
            all(s==s.rstrip(" .") and s and "~" not in s for s in re.split(r"[\\/]",value[3:])),
            "unnormalized path or wrong assembly")
    return path


def _open_session(test, label, session, origin, start):
    fields(session,"path","configuration","bundle_sha256","local_references","initial","steps")
    path = _path(session["path"],test.spec["name"])
    require(type(session["configuration"]) is str and session["configuration"].strip() and
            type(session["bundle_sha256"]) is str and re.fullmatch("[0-9a-f]{64}",session["bundle_sha256"]),
            "configuration and saved file set digest required")
    test.stage = label
    if session["local_references"] is not True:
        test.issue("foreign_references")
    _,last = test.capture(label+".initial",session["initial"],origin,start,initial=start is None)
    steps = session["steps"]
    require(type(steps) is list and 3<=len(steps)<=2048,"expected 3..2048 recorded drags")
    return path,last,steps


def _step(test,tag,step,target):
    if step["end_ok"] is not True or step["rebuild_ok"] is not True:
        test.issue("release_or_rebuild_error")
    held,_ = test.capture(tag+".held",step["held"],target)
    released,_ = test.capture(tag+".released",step["released"],target,held)
    final,phase = test.capture(tag+".rebuilt",step["rebuilt"],target,held)
    for k in final:
        test.compare(k,final[k],released[k],"rebuild_drift")
    return final,phase


def _session(test, label, session, origin, start=None):
    path,last,steps = _open_session(test,label,session,origin,start)
    lo,hi = test.spec["travel_deg"]
    hits,directions = set(),set()
    previous = origin
    peak_rate = max(abs(test.spec["rates"][k]) for k in test.layout[1])
    ranges = {k:[] for k in test.spec["rates"]}
    for i,step in enumerate(steps):
        test.stage = tag = label+"."+str(i+1)
        fields(step,"command_deg","end_ok","rebuild_ok","held","released","rebuilt")
        command = number(step["command_deg"],"command_deg",-1e8,1e8)
        target = max(lo,min(hi,command))
        require(abs(target-previous)*peak_rate<180-2*test.angle,
                "undersampled rotation, supply shorter drags including fast followers")
        if command < lo-2*test.angle:
            hits.add("lower")
        if command > hi+2*test.angle:
            hits.add("upper")
        final,phase = _step(test,tag,step,target)
        if abs(phase-last)*peak_rate>=180-2*test.angle:
            test.issue("ambiguous_rotation")
        if abs(phase-last)>2*test.angle:
            directions.add(phase>last)
        for k,readings in ranges.items():
            if k in test.layout[1]:
                readings.append(_error(test.first[k][0],final[k][0]))
            else:
                readings.append(math.dist(test.first[k][1],final[k][1]))
        last,previous = phase,target
    test.stage = label
    if len(directions)!=2 or len(hits)!=2:
        test.issue("incomplete_bidirectional_or_limit_test")
    for k,readings in ranges.items():
        threshold = test.angle if k in test.layout[1] else test.length
        if max(readings)<=2*threshold:
            test.issue("no_resolved_motion",k)
    test.acquisition[label] = {
        "steps":len(steps), "both_directions":len(directions)==2, "stops_requested":sorted(hits),
        "final_input_deg":last, "maximum_measured_from_initial":{k:max(v) for k,v in ranges.items()},
        "units":{k:"deg (principal angle)" if k in test.layout[1] else "mm" for k in ranges}}
    return path,final,previous


def drag_check(request,trace):
    """Check two saved acquisition sessions, without attesting to the source of the readings."""
    spec = _spec(request,trace)
    fields(trace,"schema","plan_sha256","source","pivots_mm","original","save_ok","saved",
           "closed","relocated","corrections","macro_driven")
    source = trace["source"]
    require(source in ("synthetic","native_client","drag_api"),"unknown measurement source")
    test = _Check(spec,trace["pivots_mm"])
    test.stage = "acquisition"
    if not any(r is not None and k!=test.driver for k,r in test.roots.items()):
        test.issue("no_moving_output_observed")
    return _assess(test,trace,source,"drag-check",_session)


def _assess(test,trace,source,operation,collect):
    if trace["corrections"] is not False or trace["macro_driven"] is not False:
        test.issue("forced_motion")
    first,poses,phase = collect(test,"original",trace["original"],0)
    test.stage = "save"
    if abs(phase)<=2*test.angle or trace["save_ok"] is not True or trace["closed"] is not True:
        test.issue("save_or_close_not_demonstrated")
    saved,_ = test.capture("saved",trace["saved"],phase,poses)
    other,returned,end = collect(test,"relocated",trace["relocated"],phase,saved)
    test.stage = "relocated"
    if (first.parent in other.parents or other.parent in first.parents or
        any(trace["original"][k]!=trace["relocated"][k] for k in ("bundle_sha256","configuration"))):
        test.issue("relocation_or_identity_failure")
    for k in returned:
        test.compare(k,returned[k],test.first[k],"return_drift")
    if abs(end)>test.angle:
        test.issue("no_return_to_origin")
    return test.report(operation,source,sessions=test.acquisition,
                       ordinary_client_claimed=source=="native_client",
                       evidence_sha256=api.digest(trace),provenance_verified=False,
                       scope_note="requires separate client, geometry, file and acquisition review")
