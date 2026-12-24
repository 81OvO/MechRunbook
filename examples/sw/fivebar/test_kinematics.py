"""Analytical tests and synthetic evidence faults. Does not start a CAD host."""
from copy import deepcopy
import math
from pathlib import Path
import runpy
import unittest

api = runpy.run_path(str(Path(__file__).with_name("motion.py")))
kin, verify = api["kin"], api["verify"]
solve = kin["solve"]


def transform(x=0, y=0, z=0, angle=0):
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    return [c,s,0,-s,c,0,0,0,1,x/1000,y/1000,z/1000,1,0,0,0]


def synthetic_poses(a, b, branch="upper"):
    prediction = solve(a,b,branch=branch)
    return dict(sub=transform(),base=transform(),left=transform(-60,0,8,a),right=transform(60,0,8,b),
                left_link=transform(*prediction["left_elbow"],14,prediction["link_deg"][0]),
                right_link=transform(*prediction["right_elbow"],20,prediction["link_deg"][1]))


def cursor(angles, which, command, nested):
    path = []
    for k in range(21):
        ab = angles.copy()
        ab[which] += k*command/20
        if nested:
            x,y = kin["advance"]((-60,0),ab[0],24)
        else:
            q = solve(*ab)
            x,y = q["right_elbow" if which else "left_elbow"]
            dx,dy = kin["sub"](q["tip"],(x,y))
            shift = -.05 if which else .05
            x,y = x+.44*dx-shift*dy,y+.44*dy+shift*dx
        path.append([round(450+3*x),round(480-3*y)])
    return path


def synthetic(*, coupled=False, lag=False):
    five = dict(geometry=deepcopy(kin["DEFAULT"]),samples=[],snapshots=[],interference=[])
    events = []
    def event(stage,details):
        events.append(dict(stage=stage,details=details))
        summary = {"five_sample":"samples","five_snapshot":"snapshots","five_interference":"interference"}
        if stage in summary:
            five[summary[stage]].append(details)
    for phase,plan in api["PLAN"].items():
        flex = phase=="flexible"
        file = "FiveBar.SLDASM" if flex else "FiveRigid.SLDASM"
        angles = list(kin["INITIAL"])
        current = synthetic_poses(*angles)
        members = []
        for key,stem in api["PARTS"].items():
            parent = "FiveDrive-1" if key in ("base","left","right") else None
            members.append(dict(file=stem+(".SLDASM" if key=="sub" else ".SLDPRT"),
                                id=((parent+"/") if parent else "")+stem+"-1",parent=parent,pose=current[key],
                                grounded=key in ("sub","base"),status=3,suppression=2))
        top, sub = [], []
        for side in "LR":
            arm = "Crank"+side+"-1"
            for label, kind in (("Elbow",1),("Depth",0)):
                top.append(dict(name="MR_"+label+side,id=len(top),type=kind,
                                refs=["FiveDrive-1/"+arm,"Coupler"+side+"-1"]))
            for label,kind in (("Pivot",1),("Seat",0)):
                sub.append(dict(name="MR_"+label+side,id=len(sub),type=kind,refs=["FiveFrame-1",arm]))
        top.append(dict(name="MR_Closure",id=4,type=1,refs=["CouplerL-1","CouplerR-1"]))
        final = dict(phase=phase,solving=int(flex),top_mates=top,sub_mates=sub)
        event("five_snapshot",dict(components=members,file=file,**deepcopy(final)))
        rect = [0,0,900,600]
        event("view_window",dict(pid=4,owner=4,ownFrame=4,frame=2,hwnd=3,tid=1,frameThread=1,
                                 child=True,sized=True,rect=rect))
        event("five_viewport",dict(phase=phase,rect=rect,c=[450,300,0],px=3,scale=1,
                                   xAxis=[480,300,0],yAxis=[450,270,0]))
        for i,(driver,cmd) in enumerate((("none",0),)+plan):
            which = int(driver=="right")
            nested = cmd==-8
            if i:
                path = cursor(angles,which,cmd,nested)
                part = "CrankL" if nested else "Coupler"+"LR"[which]
                name = ("FiveDrive-1/" if nested else "")+part+"-1"
                event("five_hit",dict(phase=phase,segment=i,driver=driver,name=name,file=part+".SLDPRT",
                                      ok=True,xy=path[0],command_deg=cmd,pixels=path,start_deg=angles[which]))
            for step in api["STEPS"] if i else ("initial",):
                next_angles = angles.copy()
                target = cmd*int(step[5:])/20 if step.startswith("held_") else cmd
                if flex:
                    next_angles[which] += target
                    if coupled:
                        next_angles[1-which] -= target
                if step=="rebuilt":
                    event("rebuild",dict(doc=file,ok=True,pending=0))
                poses = synthetic_poses(*next_angles)
                residual = 0.
                if lag and flex and nested and step!="rebuilt":
                    fixed = synthetic_poses(*angles)
                    for key in ("left_link","right_link"):
                        poses[key] = fixed[key]
                    old = solve(*angles)["left_elbow"]
                    new = solve(*next_angles)["left_elbow"]
                    residual = max(map(abs,kin["sub"](old,new)))
                event("five_sample",dict(phase=phase,flexible=flex,segment=i,driver=driver,step=step,
                                         command_deg=target,poses=poses))
                event("five_residual",dict(phase=phase,segment=i,step=step,max_mm=residual))
            angles = next_angles
            event("five_interference",dict(phase=phase,segment=i,count=0,returned=0,
                                           coincidence=False,subassemblies=False))
        event("five_after_motion",final)
    return five,events


class Analytical(unittest.TestCase):
    def test_home(self):
        p = solve(*kin["INITIAL"])
        self.assertAlmostEqual(p["tip"][0],0)
        self.assertAlmostEqual(p["tip"][1],20+math.sqrt(10000-(60-20*math.sqrt(3))**2))
        self.assertEqual(p["rank"],2)
        self.assertGreater(p["parallel_sine"],0)

    def test_other_branch(self):
        q = solve(60,120,branch="lower")
        self.assertLess(q["parallel_sine"],0)
        self.assertLess(q["tip"][1],0)
        with self.assertRaisesRegex(ValueError,"constraint conflict"):
            solve(60,120,tip=q["tip"])

    def test_asymmetric_geometry_and_jacobian(self):
        g = dict(left=[5,9],right=[142,27],a=38,b=51,c=96,d=94)
        p = solve(53,127,g)
        self.assertAlmostEqual(math.dist(p["tip"],p["left_elbow"]),96)
        self.assertAlmostEqual(math.dist(p["tip"],p["right_elbow"]),94)
        step = 1e-5
        for i in (0,1):
            points = []
            for sign in (-1,1):
                angles = [53,127]
                angles[i] += math.degrees(step*sign)
                points.append(solve(*angles,g)["tip"])
            for j in (0,1):
                num = (points[1][j]-points[0][j])/(2*step)
                self.assertAlmostEqual(num,p["jacobian_mm_per_rad"][j][i],places=5)

    def test_negative_cases(self):
        self.assertEqual(len(kin["reject_examples"]()),3)
        with self.assertRaisesRegex(ValueError,"unreachable"):
            solve(180,0,dict(kin["DEFAULT"],c=99))
        with self.assertRaisesRegex(ValueError,"coincident"):
            solve(0,180,dict(kin["DEFAULT"],a=60,b=60))
        with self.assertRaisesRegex(ValueError,"unreachable"):
            solve(0,180,dict(kin["DEFAULT"],d=4))

    def test_invalid_values(self):
        for x in (0,-1,True,None,"40",math.nan,math.inf,10**400):
            with self.subTest(value=x), self.assertRaises(ValueError):
                solve(60,120,dict(kin["DEFAULT"],a=x))
        with self.assertRaises(ValueError):
            solve(60,120,{},branch="upper")


class Observations(unittest.TestCase):
    def test_closed_loop(self):
        for mode in ("five-build","five-verify"):
            summary = verify(*synthetic(),mode)
            self.assertEqual(summary["samples"],44)
            self.assertEqual(summary["solved_samples"],44)
            self.assertGreater(summary["input_span_sine"],.99)
            self.assertLess(summary["max_closure_mm"],1e-9)

    def test_dependent_inputs(self):
        with self.assertRaisesRegex(ValueError,"dependent"):
            verify(*synthetic(coupled=True),"five-verify")

    def test_late_top_level_solve(self):
        result = verify(*synthetic(lag=True),"five-build")
        self.assertEqual((result["solved_samples"],result["delayed_samples"]),(39,5))
        self.assertGreater(result["max_cross_level_mm"],5)
        self.assertGreater(result["max_prediction_mm"],5)
        self.assertLess(result["max_solved_prediction_mm"],1e-9)
        self.assertLess(result["max_solved_cross_level_mm"],1e-9)

    def test_short_drag_start_only(self):
        data,events = synthetic(lag=True)
        residuals = [v["details"] for v in events if v["stage"]=="five_residual"]
        for idx in (-6,-5):
            data["samples"][idx]["poses"] = deepcopy(data["samples"][-7]["poses"])
            residuals[idx]["max_mm"]=0
            if idx==-6:
                self.assertEqual(verify(data,events,"five-build")["delayed_samples"],4)
            else:
                with self.assertRaisesRegex(ValueError,"stalled"):
                    verify(data,events,"five-build")

    def test_unrecovered_lag_and_false_claims(self):
        self.reject(lambda d,e:d["samples"][-1].update(poses=d["samples"][-2]["poses"]),lag=True)
        self.reject(lambda d,e:d["samples"][-2].update(poses=d["samples"][-1]["poses"]),lag=True)
        self.reject(lambda d,e:d["samples"][-2]["poses"].update(right=transform(60,0,8,160)),lag=True)
        self.reject(lambda d,e:d["samples"][-2]["poses"]["left_link"].__setitem__(9,.001),lag=True)
        def lie(data,events):
            next(e for e in events if e["stage"]=="five_residual" and e["details"]["max_mm"]>1)["details"]["max_mm"]=0
        self.reject(lie,lag=True)

    def reject(self, modify, **config):
        data, events = synthetic(**config)
        modify(data,events)
        with self.assertRaises(ValueError):
            verify(data,events,"five-build")

    def test_body_faults(self):
        for name, idx in (("sub",10),("base",0),("left",11),("right",12),("left_link",9),("right_link",2)):
            def modify(data,events):
                data["samples"][17]["poses"][name][idx] += .001
            with self.subTest(name=name):
                self.reject(modify)

    def test_closed_but_wrong_branch(self):
        def modify(data, events):
            data["samples"][17]["poses"] = synthetic_poses(14,150,"lower")
        self.reject(modify)

    def test_grounding_and_motion(self):
        self.reject(lambda d,e:d["samples"][3].update(poses=synthetic_poses(18,150)))
        self.reject(lambda d,e:d["samples"][17].update(poses=synthetic_poses(30,150)))
        self.reject(lambda d,e:d["samples"][19].update(poses=synthetic_poses(18,150)))
        self.reject(lambda d,e:d["samples"][17].update(command_deg=16))
        self.reject(lambda d,e:d["samples"][17].update(driver="right"))
        self.reject(lambda d,e:d["samples"][17].update(poses=synthetic_poses(14,175)))

    def test_structural_faults(self):
        self.reject(lambda d,e:d["snapshots"][1].update(solving=0))
        self.reject(lambda d,e:d["snapshots"][1]["top_mates"][0]["refs"].reverse())
        self.reject(lambda d,e:d["geometry"].update(a=38))
        self.reject(lambda d,e:d["interference"][0].update(count=1))
        self.reject(lambda d,e:d["interference"][0].update(count=False))
        self.reject(lambda d,e:d["samples"].pop())
        self.reject(lambda d,e:e.pop())
        self.reject(lambda d,e:e.remove(next(v for v in e if v["stage"]=="five_residual")))

    def test_hidden_actions(self):
        def insert(events,stage):
            k = next(i for i,v in enumerate(events) if v["stage"]=="five_hit")
            events.insert(k+1,dict(stage=stage,details=dict(doc="FiveRigid",pending=0,ok=True)))
        for stage in ("rebuild","five_initial_placement","open_request"):
            with self.subTest(stage=stage):
                self.reject(lambda d,e:insert(e,stage))
        self.reject(lambda d,e:e.remove(next(v for v in e if v["stage"]=="rebuild")))

    def test_upper_links_cannot_revert(self):
        data,events = synthetic(lag=True)
        data["samples"][-6]["poses"]=synthetic_poses(28,150)
        [e for e in events if e["stage"]=="five_residual"][-6]["details"]["max_mm"]=0
        with self.assertRaisesRegex(ValueError,"reverted"):
            verify(data,events,"five-build")

    def test_hit_and_rebuild(self):
        for label,patch in (("five_hit",dict(ok=False)),("five_hit",dict(xy=[85,55])),
                            ("five_hit",dict(name="FiveDrive-1/CrankL-1")),("five_hit",dict(start_deg=31)),
                            ("five_hit",dict(file="CrankL.SLDPRT")),("five_hit",dict(pixels=[])),
                            ("five_viewport",dict(px=-4)),("rebuild",dict(pending=2))):
            def modify(data,events):
                next(e for e in events if e["stage"]==label)["details"].update(patch)
            with self.subTest(stage=label):
                self.reject(modify)
        def bad_path(data,events):
            next(e for e in events if e["stage"]=="five_hit")["details"]["pixels"][11][0] += 3
        self.reject(bad_path)


if __name__ == "__main__":
    unittest.main()
