"""Independent tools for planar linkages. No CAD or solver is started."""
import json
import math

from .. import __version__
from .linkage import plan, sample
from .motion import _Check, _open_session, _assess, _step, _error, _dot, _sub
from .validation import fields, require, number, new_output


def _publish(out, name, content):
    dest = new_output(out)
    dest.mkdir(parents=True)
    with (dest/name).open("x", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return str(dest/name)


def linkage_plan(request, out=None):
    spec = plan(request)
    if out is None:
        return spec
    file = _publish(out,"linkage.json",json.dumps(spec,indent=2,allow_nan=False)+"\n")
    return dict(spec,artifact=file)


def _reply(spec,op,status,**kw):
    return dict(schema=1,tool="sw "+op,operation=op,status=status,version=__version__,
                mechanism=spec["mechanism"],plan_sha256=spec["plan_sha256"],
                output_unit="mm" if "rod" in spec["dimensions_mm"] else "deg",
                mode="movable",native_status="NOT_RUN",motion_verified=False,
                cad_started=False,engineering_release=False,**kw)


def linkage_pose(request, phase_deg):
    spec = plan(request)
    return _reply(spec,"linkage-pose","SOLVED",**sample(spec,phase_deg))


def linkage_view(request, out):
    from .linkage_view import render
    spec = plan(request)
    return _reply(spec,"linkage-view","OK",scope="theoretical_kinematics",
                  artifact=_publish(out,"index.html",render(spec)))


def _expected(x,y,angle):
    a = math.radians(math.remainder(angle,360))
    c,s = math.cos(a),math.sin(a)
    return ((c,s,0),(-s,c,0),(0,0,1)),(x,y,0)


def _point(pose,local):
    axes,pos = pose
    return tuple(x+local[0]*u+local[1]*v for x,u,v in zip(pos,*axes[:2],strict=True))


class _Loop(_Check):
    def __init__(self,spec):
        self.plan = spec
        self.output = "Slider" if "rod" in spec["dimensions_mm"] else "Rocker"
        names = ["Base","Crank","Rod",self.output]
        parts = {k:dict(kind="link",axis=(0,0,1)) for k in names}
        pivots = {"Crank":(0,0,0)}
        if self.output=="Rocker":
            pivots["Rocker"] = (spec["dimensions_mm"]["ground"],0,0)
        roots = {k:k for k in names}
        self.configure(dict(spec,base="Base"),(parts,pivots,roots),"Crank")
        self.peaks["joint_mm"] = 0.0

    def linkage(self, poses, target):
        x = poses["Crank"][0][0]
        raw = math.degrees(math.atan2(x[1],x[0]))
        phase = target+math.remainder(raw-target,360)
        if abs(phase-target)>self.angle:
            self.issue("input_missed","Crank",actual_deg=phase,target_deg=target)
        state = sample(self.plan,phase)
        for k,body in state["bodies"].items():
            tag = {"Base":"base_drift","Crank":"axis_drift"}.get(k,"linkage_or_drift")
            self.compare(k,poses[k],_expected(*body),tag)
        for joint in self.plan["joints"]:
            if joint["kind"]=="fixed":
                continue
            a,b = poses[joint["first"]],poses[joint["second"]]
            delta = _sub(_point(a,joint["first_mm"]),_point(b,joint["second_mm"]))
            if joint["kind"]=="prismatic":
                error = math.hypot(_dot(delta,a[0][1]),_dot(delta,a[0][2]))
                tilt = _error(a[0],b[0])
            else:
                error = math.hypot(*delta)
                tilt = math.degrees(2*math.asin(min(1,math.dist(a[0][2],b[0][2])/2)))
            self.peaks["joint_mm"] = max(self.peaks["joint_mm"],error)
            if error>self.length or tilt>self.angle:
                self.issue("joint_mismatch",joint["second"],joint=joint["name"],
                           separation_mm=error,tilt_deg=tilt)
        self.stages += 1
        return phase


def _cycle(test,label,session,origin,start=None):
    path,last,steps = _open_session(test,label,session,origin,start)
    if start is None:
        require(math.hypot(*test.markers["Rod"][:2])>2*test.length,
                "rod witness too close to pin A")
    previous = origin
    # Keep the longest continuous run per direction, never sum short oscillations.
    longest = [0.,0.]
    run = [0.,0.]
    excursion = {"Rod":0.,test.output:0.}
    # The second recording starts at the saved nonzero pose.
    baseline = test.first if start is None else start
    for i,step in enumerate(steps,1):
        test.stage = tag = f"{label}.{i}"
        fields(step,"command_deg","end_ok","rebuild_ok","held","released","rebuilt")
        target = number(step["command_deg"],"command_deg",-1e8,1e8)
        require(abs(target-previous)<180-2*test.angle,"undersampled crank rotation")
        final,phase = _step(test,tag,step,target)
        delta = phase-last
        if abs(delta)>=180-2*test.angle:
            test.issue("ambiguous_rotation")
        for j,sign in enumerate((-1,1)):
            run[j] = max(0.,run[j]+sign*delta) if sign*delta>=-2*test.angle else 0.
            longest[j] = max(longest[j],run[j])
        for name in excursion:
            observed = (math.dist(baseline[name][1],final[name][1]) if name=="Slider"
                        else _error(baseline[name][0],final[name][0]))
            excursion[name] = max(excursion[name],observed)
        last,previous = phase,target
    test.stage = label
    directions = [(-1,1)[i] for i,v in enumerate(longest) if v>=360-2*test.angle]
    if not directions or min(longest)<=2*test.angle:
        test.issue("incomplete_full_turn_or_reversal")
    if label=="original":
        test.turns = directions
        if abs(math.remainder(last,360))<=2*test.angle:
            test.issue("save_at_zero_pose")
    elif not any(-d in directions for d in test.turns):
        test.issue("missing_opposite_full_turn")
    for name,val in excursion.items():
        if val<=2*(test.length if name=="Slider" else test.angle):
            test.issue("no_resolved_motion",name)
    test.acquisition[label] = dict(steps=len(steps),final_input_deg=last,
        full_turn_directions=directions,reverse_span_deg=longest[0],forward_span_deg=longest[1],
        maximum_measured_from_initial=excursion,units={k:"mm" if k=="Slider" else "deg" for k in excursion})
    return path,final,previous


def linkage_check(request,trace):
    """Interpret observations in the specified joint frames, never attest their provenance."""
    spec = plan(request)
    fields(trace,"schema","plan_sha256","source","original","save_ok","saved",
           "closed","relocated","corrections","macro_driven")
    require(type(trace["schema"]) is int and trace["schema"]==1 and
            trace["plan_sha256"]==spec["plan_sha256"],"linkage plan digest or schema mismatch")
    source = trace["source"]
    require(source in ("synthetic","native_client","drag_api"),"unknown measurement source")
    test = _Loop(spec)
    test.stage = "acquisition"
    return _assess(test,trace,source,"linkage-check",_cycle)
