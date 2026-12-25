"""Offline record checks and synthetic adapter inputs. No host or receipt creation."""
import json
from math import cos, radians, sin
from pathlib import Path
import runpy
import subprocess
import sys
import unittest

from mechrunbook.delivery import check


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT/"examples/delivery"
FIVE = ROOT/"examples/sw/fivebar"


def example():
    return json.loads((DEMO/"check.json").read_bytes())


def cli(*args, code=0, data=b""):
    p = subprocess.run([sys.executable,"-B","-S","-m","mechrunbook","delivery",*args],
                       cwd=ROOT,capture_output=True,input=data)
    if p.returncode != code or p.stderr:
        raise AssertionError((p.returncode,p.stdout[:400],p.stderr))
    return json.loads(p.stdout)


class Records(unittest.TestCase):
    def test_repeated_part_and_rank(self):
        s = example()
        result = check(s)
        self.assertEqual(s,example())
        self.assertEqual((result["status"],result["screening_status"]),("UNVERIFIED","PASS"))
        self.assertEqual(result["parts"],3)
        self.assertEqual(result["bom_rows"],2)
        self.assertEqual(result["motion"]["input_rank"],2)
        for state in result["motion"]["positions"]:
            self.assertEqual((state["dof"],state["locked_dof"],state["max_gap_mm"]),(2,0,0))
        self.assertFalse(result["engineering_release"])
        self.assertFalse(result["manual_drag_verified"])
        self.assertEqual(result["native_status"],"NOT_RUN")

    def test_strict_exit_and_claims(self):
        s = example()
        s["reopen"]["strict"] = False
        s["motion"]["method"] = "manual"
        s["basis"] = "controlled"
        result = check(s)
        self.assertEqual(result["unresolved"],["reopen.strict_exit"])
        self.assertEqual(result["screening_status"],"UNVERIFIED")
        self.assertFalse(result["manual_drag_verified"])
        s["issue"]["plugin"] = True
        self.assertIn("issue.plugin",check(s)["failed"])

    def test_migration_identity(self):
        for key in ("pid","job","root"):
            s = example()
            s["reopen"][key] = s["issue"][key]
            self.assertIn("migration.root" if key=="root" else "migration.session",check(s)["failed"])
        s = example()
        s["reopen"]["root"] = s["issue"]["root"]+"/inside"
        self.assertIn("migration.root",check(s)["failed"])

    def test_manifest_and_references(self):
        s = example()
        s["reopen"]["files"]["Arm.SLDPRT"] = "a"*64
        self.assertEqual(check(s)["changed_files"],["Arm.SLDPRT"])
        del s["issue"]["files"]["Pair.pdf"]
        self.assertIn("issue.inventory",check(s)["failed"])
        s = example()
        s["issue"]["instances"]["Arm-1"]["path"] = s["reopen"]["instances"]["Arm-1"]["path"]
        self.assertIn("issue.reference",check(s)["failed"])
        for stage in ("issue","reopen"):
            s[stage]["files"]["Orphan.SLDPRT"] = "b"*64
        self.assertIn("reopen.inventory",check(s)["failed"])

    def test_occurrences_and_roles(self):
        for key,value,error in [("quantity",1,"quantity"),("role","incorrect","bom_identity"),
                                ("item",1,"duplicate_row"),("instances",["Arm-2","Arm-2"],"bom_occurrences"),
                                ("part","Plate.SLDPRT","bom_identity")]:
            s = example()
            s["issue"]["bom"][1][key] = value
            self.assertIn("issue."+error,check(s)["failed"])
        s = example()
        s["reopen"]["bom"].reverse()
        s["issue"]["bom"][1]["instances"].reverse()
        self.assertEqual(check(s)["screening_status"],"PASS")

    def test_edit_identity_response_and_return(self):
        for field,value,error in [("dimension","D1@Other","dimension"),("file","Plate.SLDPRT","target")]:
            s = example()
            s["edit"][field] = value
            self.assertIn("edit."+error,check(s)["failed"])
        for i,key,value,error in [(1,"mm3",1300,"solid_response"),(0,"rebuilt",False,"rebuild"),
                                  (2,"mm",4.5,"restore"),(3,"mm3",1200,"restore"),(4,"mm",.004,"restore"),
                                  (1,"mm",5,"command")]:
            s = example()
            s["edit"]["samples"][i][key] = value
            self.assertIn("edit."+error,check(s)["failed"])
        s = example()
        s["edit"]["samples"].pop()
        self.assertEqual(check(s)["unresolved"],["edit.reopening"])

    def test_mates_views_and_bill(self):
        for item,key,value,error in [("views","path","D:/Review/Transfer/Pair.SLDASM","drawing_reference"),
                                      ("views","stale",True,"view_state"),("views","config","Wrong","drawing_reference"),
                                      ("mates","healthy",False,"mate_health"),("mates","locked",True,"locked"),
                                      ("mates","refs",["Plate-1","Arm-2"],"pin_mates")]:
            s = example()
            s["issue"][item][0][key] = value
            self.assertIn("issue."+error,check(s)["failed"])
        s = example()
        s["reopen"]["native_bom"] = False
        self.assertIn("reopen.native_bom",check(s)["failed"])

    def test_pose_failure_and_zero_save(self):
        for key,i,error in [("Plate-1",0,"ground"),("Arm-2",2,"axial"),("Arm-1",1,"closure")]:
            s = example()
            s["motion"]["segments"][0]["pose"][key][i] += .02
            self.assertIn("motion."+error,check(s)["failed"])
        s = example()
        s["motion"]["saved"] = s["motion"]["initial"]
        self.assertIn("motion.zero_save",check(s)["failed"])
        s = example()
        s["reopen"]["reopened"]["Arm-1"][3] = 10
        self.assertIn("reopen.retention",check(s)["failed"])

    def test_direction_and_independence(self):
        s = example()
        s["motion"]["segments"][0]["direction"] = -1
        self.assertIn("motion.travel",check(s)["failed"])
        s = example()
        for step in s["motion"]["segments"]:
            step["pose"]["Arm-2"][3] = 180-step["pose"]["Arm-1"][3]
        self.assertIn("motion.independence",check(s)["failed"])
        s = example()
        s["motion"]["segments"].pop()
        self.assertIn("motion.bidirectional",check(s)["failed"])

    def test_invalid_records(self):
        for bad in ("../file","C:/test/../Pair.SLDASM","C:/test/Pair.SLDASM:stream","//host/share/F"):
            s = example()
            s["issue"]["views"][0]["path"] = bad
            with self.assertRaises(ValueError):
                check(s)
        s = example()
        s["issue"]["files"]["arm.sldprt"] = "a"*64
        with self.assertRaises(ValueError):
            check(s)
        s = example()
        s["motion"]["initial"]["Arm-1"][1] = True
        with self.assertRaises(ValueError):
            check(s)

    def test_cli(self):
        s = example()
        expected = check(s)
        result = cli("check",cli("tools")["examples"]["check"],code=3)
        self.assertEqual({k:result[k] for k in expected},expected)
        s["issue"]["native_bom"] = False
        self.assertEqual(cli("check","-",code=1,data=json.dumps(s).encode())["status"],"FAIL")
        s["issue"]["files"]["Pair.pdf"] = "not a digest"
        self.assertEqual(cli("check","-",code=2,data=json.dumps(s).encode())["tool"],"delivery check")


def synthetic_geometry(motion, second):
    """Pure structural fixture for _request. No worker files, receipts or native claims."""
    g = dict(left=[-50,0],right=[50,0],a=30,b=30,c=85,d=85)
    stems = motion["PARTS"]
    root = ("D:/Trial/Second" if second else "C:/Trial/First")
    def transform(point, angle):
        c,s = cos(radians(angle)),sin(radians(angle))
        return [c,s,0,-s,c,0,0,0,1,point[0]/1000,point[1]/1000,0,1,0,0,0]
    def pose(a,b):
        q = motion["solve"](a,b,g)
        return dict(sub=transform([0,0],0),base=transform([0,0],0),
                    left=transform(g["left"],a),right=transform(g["right"],b),
                    left_link=transform(q["left_elbow"],q["link_deg"][0]),
                    right_link=transform(q["right_elbow"],q["link_deg"][1]))
    samples = [dict(phase="flexible",step="initial" if i==0 else "rebuilt",driver=k,command_deg=v,poses=pose(a,b))
               for i,(k,v,a,b) in enumerate([("none",0,20,160),("left",10,30,160),("left",-6,24,160),
                                              ("right",-10,24,150),("right",4,24,154)])]
    top,sub,parts,roles,rows,files = [],[],[],{},[],{}
    ids = {}
    for key,stem in stems.items():
        file = stem+(".SLDASM" if key=="sub" else ".SLDPRT")
        ids[key] = ("FiveDrive-1/" if key in ("base","left","right") else "")+stem+"-1"
        path = root+"/"+file
        parts.append(dict(file=file,path=path,model=path,id=ids[key]))
        files[file] = "1"*64
        if key != "sub":
            roles[file] = key
            rows.append(dict(number=str(len(rows)+1),partNumber=stem,count=1,role=key,
                             components=[dict(instance=ids[key],path=path)]))
    for suffix,side in (("L","left"),("R","right")):
        for name,kind in (("Pivot",1),("Seat",0)):
            sub.append(dict(name="MR_"+name+suffix,type=kind,healthy=True,locked=False,
                            refs=["FiveFrame-1",stems[side]+"-1"]))
        for name,kind in (("Elbow",1),("Depth",0)):
            top.append(dict(name="MR_"+name+suffix,type=kind,healthy=True,locked=False,
                            refs=[ids[side],ids[side+"_link"]]))
    top.append(dict(name="MR_Closure",type=1,healthy=True,locked=False,refs=[ids["left_link"],ids["right_link"]]))
    for file in ("FiveBar.SLDASM","FiveRigid.SLDASM","FiveBar.SLDDRW","FiveBar.pdf"):
        files[file] = "2"*64
    view = dict(name="Front",reference=root+"/FiveBar.SLDASM",model=root+"/FiveBar.SLDASM",
                config="A",visible=True,stale=False)
    depths = [dict(file="CouplerR.SLDPRT",feature="Boss",dimension="D1@Boss@Part",phase=phase,
                   depth_mm=mm,volume_mm3=200*mm) for phase,mm in
              (("nominal",4),("trial",3),("restored",4),("reopened",4))]
    five = dict(geometry=g,depth=depths[-1:] if second else depths,
                snapshots=[dict(phase="flexible",file="FiveBar.SLDASM",solving=1,components=parts)],
                saved=dict(file="FiveBar.SLDASM",solving=1,top_mates=top,sub_mates=sub,poses=samples[-1]["poses"]),
                samples=[] if second else samples,sheet=dict(views=[view]),
                bom=dict(type=1,property="MR_Role",linked=True,table="Bill",name="Bill",view="Front",rows=rows))
    return dict(data=dict(sha256=files),roles=roles,root=root,strict=True,five=five,
                worker=dict(sw_pid=2 if second else 1,job="second" if second else "first",load_mode="none"),
                before=[] if second else [dict(poses=samples[-1]["poses"])],rebuilt=[True]*len(five["depth"]),
                commands=[] if second else [dict(to_mm=k,dimension="D1@Boss",status=0) for k in (3,4)])


class Adapter(unittest.TestCase):
    def setUp(self):
        self.adapter = runpy.run_path(str(DEMO/"from_five.py"))
        self.motion = runpy.run_path(str(FIVE/"motion.py"))
        self.a,self.b = [synthetic_geometry(self.motion,k) for k in (False,True)]

    def request(self):
        data = self.adapter["_request"](self.a,self.b,self.motion)
        data["basis"] = "synthetic"
        return data

    def test_converter_geometry_and_identity(self):
        spec = self.request()
        r = check(spec)
        self.assertEqual(r["screening_status"],"PASS")
        self.assertEqual((r["parts"],r["bom_rows"],r["mates"]),(5,5,9))
        self.assertEqual(r["motion"]["input_rank"],2)
        self.assertEqual(r["edit"]["delta_mm"],-1)
        self.assertAlmostEqual(spec["reopen"]["reopened"]["FiveDrive-1/CrankR-1"][3],154)
        self.assertLess(max(f["max_gap_mm"] for f in r["motion"]["positions"]),1e-10)
        self.assertEqual(spec["issue"]["bom"][0]["instances"],["FiveDrive-1/FiveFrame-1"])

    def test_converter_rejects_wrong_sources_and_edit(self):
        self.b["five"]["bom"]["rows"][0]["components"][0]["path"] = "C:/Elsewhere/Wrong.SLDPRT"
        with self.assertRaises(ValueError):
            self.request()
        self.b = synthetic_geometry(self.motion,True)
        self.b["five"]["depth"][0]["feature"] = "Wrong"
        with self.assertRaises(ValueError):
            self.request()

    def test_converter_no_unconditional_acceptance(self):
        with self.assertRaises(ValueError):
            self.adapter["convert"](DEMO,DEMO)
        proc = subprocess.run([sys.executable,"-I","-B","-S",str(DEMO/"from_five.py"),str(DEMO),str(FIVE)],
                              capture_output=True,cwd=ROOT)
        self.assertEqual(proc.returncode,2)
        self.assertEqual(json.loads(proc.stdout)["status"],"ERROR")
        self.assertFalse(proc.stderr)

    def test_branch_change_and_drift(self):
        spec = self.request()
        frame = spec["motion"]["segments"][0]["pose"]
        geom = self.a["five"]["geometry"]
        reflected = self.motion["solve"](30,160,geom,branch="lower")
        frame["CouplerL-1"][3],frame["CouplerR-1"][3] = reflected["link_deg"]
        result = check(spec)
        self.assertIn("motion.branch_or_redundancy",result["failed"])
        self.assertNotIn("motion.closure",result["failed"])
        frame["CouplerL-1"][1] += .02
        self.assertIn("motion.closure",check(spec)["failed"])
