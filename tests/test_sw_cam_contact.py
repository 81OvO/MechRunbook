"""Offline contact checks using generated disk geometry and synthetic receipts only."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.sw import (mate_add, mate_diagnose, mate_edit, mate_list, mate_patch,
                            mate_prepare, mate_resolve)
from mechrunbook.sw.mate_compose import mate_catalog, mate_compose
from mechrunbook.sw.mate_edit import validate_edit
from mechrunbook.sw.mate_evidence import _mates


def load(stem):
    root = Path(__file__).resolve().parents[1]/"examples/sw/mates/cam_train"
    return json.loads((root/(stem+".json")).read_bytes())


def named(rows, name):
    return next(r for r in rows if r["id"]==name)


class CamContact(unittest.TestCase):
    def setUp(self):
        self.discovery, self.plan, self.intent = map(load, ("discover","plan","intent"))
        self.result = mate_compose(self.discovery,self.plan,intent=self.intent)
        self.spec = self.result["request"]
        self.contact = named(self.spec["mates"],"Follower")

    def test_one_normal_equation_and_signed_response(self):
        self.assertEqual(self.result["status"],"COMPOSED")
        self.assertEqual(set(self.contact),{"id","kind","a","b"})
        report = self.result["diagnosis"]
        self.assertEqual((report["constraint_rank"],report["instantaneous_dof"],report["issues"]),(65,1,[]))
        row = named(report["mate_ranks"],"Follower")
        self.assertEqual((row["kind"],row["equations"],row["added_rank"]),("cam_follower",1,1))
        roller = next(r for r in report["responses"] if r["instance"]=="Roller")
        self.assertAlmostEqual(roller["gains"][0],-4/6,places=10)
        for field in ("cad_started","cad_verified","client_drag_verified","native_direction_verified"):
            self.assertFalse(self.result[field])
        # A freely rotating roller adds a spin DOF. Smooth contact cannot suppress it.
        named(self.plan["mates"],"Sleeve")["kind"] = "revolute"
        free = mate_compose(self.discovery,self.plan)["request"]
        mate_list(free)
        check = mate_diagnose(free,self.intent)
        self.assertEqual(check["instantaneous_dof"],2)
        self.assertIn("underconstrained",{i["code"] for i in check["issues"]})

    def test_whole_assembly_out_of_xy_plane(self):
        # Cyclic coordinate permutation plus translation. The tilted assembly
        # uses a world X bearing and a world Y follower direction.
        for body in self.spec["instances"]:
            x,y,z = body["origin_mm"]
            body.update(rotation=[0,1,0,0,0,1,1,0,0],origin_mm=[z-38,x+200,y+75])
        for item in self.intent["inputs"]+self.intent["followers"]:
            x,y,z = item["axis"]
            item["axis"] = [z,x,y]
            if "point_mm" in item:
                x,y,z = item["point_mm"]
                item["point_mm"] = [z-38,x+200,y+75]
        mate_list(self.spec)
        self.assertEqual(mate_diagnose(self.spec,self.intent)["status"],"OK")

    def test_finite_stock_and_unoriented_axis_points(self):
        for side,offset in (("a",80000),("b",-70000)):
            self.contact[side]["point_mm"][2] = offset
            self.contact[side]["direction"] = [0,0,-1]
        mate_list(self.spec)
        self.assertEqual(mate_diagnose(self.spec,self.intent)["status"],"OK")
        roller = named(self.discovery["instances"],"Roller")
        roller.update(rotation=[1,0,0,0,-1,0,0,0,-1],origin_mm=[126,55,23])
        draft = mate_add(self.discovery,self.contact)
        self.assertEqual(draft["status"],"DRAFT")
        self.assertTrue({"Cam","Roller"} <= set(draft["disconnected"]))
        self.assertEqual(mate_resolve(self.discovery,mate_catalog(self.discovery),
                                      candidate=self.contact)["status"],"RESOLVED")
        for xyz,reason in (([126,55,28],"axial overlap"),([126,55,28-1e-6],"axial overlap"),
                           ([126,55,17],"axial overlap"),([126.01,55,23],"external tangency"),
                           ([125.99,55,23],"external tangency")):
            roller["origin_mm"] = xyz
            with self.subTest(xyz=xyz),self.assertRaisesRegex(ValueError,reason):
                mate_add(self.discovery,self.contact)
        roller.update(rotation=[1,0,0,0,0,1,0,-1,0],origin_mm=[126,50,13])
        with self.assertRaisesRegex(ValueError,"parallel"):
            mate_add(self.discovery,self.contact)

    def test_tangency_checks_stock_and_selected_pair_separately(self):
        # Each radius is individually within tolerance. Their sum is not.
        for side in ("a","b"):
            self.contact[side]["radius_mm"] += 8e-6
        with self.assertRaisesRegex(ValueError,"external tangency"):
            mate_add(self.discovery,self.contact)
        # Moving the physical roller can satisfy the misleading selection
        # while the CAD stocks still have a gap larger than tolerance.
        named(self.discovery["instances"],"Roller")["origin_mm"][0] += 16e-6
        with self.assertRaisesRegex(ValueError,"external tangency"):
            mate_add(self.discovery,self.contact)

    def test_reject_holes_imported_contours_and_extra_options(self):
        cam_hole = named(self.spec["mates"],"CamLock")["b"]
        roller_hole = named(self.spec["mates"],"Sleeve_axis")["b"]
        for side,ref in (("a",cam_hole),("b",roller_hole)):
            with self.subTest(side=side),self.assertRaisesRegex(ValueError,"outer cylinder"):
                mate_add(self.discovery,dict(self.contact,**{side:ref}))
        for extra in (dict(alignment="aligned"),dict(reverse=0),dict(locked=True),
                      dict(distance_mm=25),dict(a=self.contact["b"])):
            with self.subTest(extra=extra),self.assertRaises(ValueError):
                mate_add(self.discovery,dict(self.contact,**extra))
        for side in ("a","b"):
            with self.subTest(side=side),self.assertRaises(ValueError):
                mate_add(self.discovery,{k:v for k,v in self.contact.items() if k!=side})
        for file in ("Cam.SLDPRT","Roller.SLDPRT"):
            d = deepcopy(self.discovery)
            part = next(p for p in d["parts"] if p["file"]==file)
            part["plate"].pop("profile")
            with self.assertRaises(ValueError):
                mate_add(d,self.contact)
            del part["plate"]
            part["sha256"] = "a"*64
            with self.assertRaisesRegex(ValueError,"generated disk"):
                mate_add(d,self.contact)

    def test_support_diagnostics_and_failing_staging(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)/"invalid"
            for omit,code in (("CamLock","cam_axis_not_fixed"),("GuideY","cam_follower_not_guided"),
                              ("GuideZ","unsupported_cam_motion"),("CamLevel","unsupported_cam_motion")):
                bad = dict(self.spec,mates=[s for s in self.spec["mates"] if s["id"]!=omit])
                with self.subTest(omit=omit),self.assertRaisesRegex(ValueError,code):
                    mate_prepare(bad,dest)
                self.assertIn(code,{i["code"] for i in mate_diagnose(bad,self.intent)["issues"]})
            self.assertFalse(dest.exists())
        for base in ("Cam","Roller"):
            with self.assertRaisesRegex(ValueError,"two moving"):
                mate_list(dict(self.spec,base=base))
        for name in ("Follower","SecondContact"):
            with self.assertRaisesRegex(ValueError,"duplicate mate"):
                mate_add(self.spec,dict(self.contact,id=name))
        flipped = deepcopy(self.spec)
        named(flipped["mates"],"Follower").update(a=self.contact["b"],b=self.contact["a"])
        with self.assertRaisesRegex(ValueError,"cam_spin_blocked"):
            mate_list(flipped)
        named(self.spec["mates"],"OutputBearing_axis")["kind"] = "concentric_locked"
        with self.assertRaisesRegex(ValueError,"cam_spin_blocked"):
            mate_list(self.spec)

    def test_reject_unguided_normal_motion(self):
        # Guide the slide along Y. Its center can move, but only tangentially.
        guide = named(self.spec["mates"],"GuideY")
        guide.update(distance_mm=124)
        for ref in (guide["a"],guide["b"]):
            ref.update(direction=[-1,0,0],point_mm=[0,0,0])
            ref.pop("area_mm2")
        with self.assertRaisesRegex(ValueError,"cam_missing_normal_travel"):
            mate_list(self.spec)

    def test_zero_eccentricity_and_initial_dead_center(self):
        for dx,code in ((0,"cam_zero_eccentricity"),(4,"cam_dead_center")):
            d,p = deepcopy(self.discovery),deepcopy(self.plan)
            cam = next(i for i in d["parts"] if i["file"]=="Cam.SLDPRT")
            cam["plate"]["holes"][0].update(x_mm=20-dx,y_mm=20)
            for name in ("Cam","Slide","Pin","Roller"):
                pos = named(d["instances"],name)["origin_mm"]
                pos[0] += dx
                pos[1] -= 4
            named(p["mates"],"GuideY")["distance_mm"] -= 4
            with self.subTest(code=code),self.assertRaisesRegex(ValueError,code):
                mate_compose(d,p)
            result = mate_compose(d,p,intent=self.intent)
            self.assertEqual((result["status"],result["request"],result["bindings"]),("FAIL",None,[]))
            issue = next(i for i in result["diagnosis"]["issues"] if i["code"]==code)
            self.assertEqual(issue["mates"],["Follower"])
            if dx:
                self.assertIn("initial cam phase",issue["remedy"])

    def test_patch_staged_copy_and_restoration(self):
        remove = dict(schema=1,remove=["Follower"],add=[],replace=[])
        before = mate_patch(self.spec,remove)["request"]
        self.assertEqual(mate_diagnose(before,self.intent)["instantaneous_dof"],2)
        restore = dict(schema=1,remove=[],add=[self.contact],replace=[])
        self.assertEqual(mate_patch(before,restore)["request"],self.spec)
        with TemporaryDirectory() as tmp:
            model = Path(tmp)/"model"
            model.mkdir()
            for name in [self.spec["name"]+".SLDASM"]+[p["file"] for p in self.spec["parts"]]:
                (model/name).write_bytes(b"Synthetic placeholder")
            names = {i["id"]:Path(i["file"]).stem+"-"+str(j)
                     for j,i in enumerate(self.spec["instances"],1)}
            result = mate_edit(before,model,names,restore,Path(tmp)/"edit")
            job = json.loads(Path(result["artifact"]).read_bytes())
            self.assertEqual(validate_edit(job),(before,self.spec))
            self.assertFalse(result["cad_started"])

    def test_role_sensitive_receipt(self):
        binding = named(self.result["bindings"],"Follower")
        a,b = binding["a"],binding["b"]
        row = dict(Id="Follower",Kind="cam_follower",First="Cam",Second="Roller",
                   KeyA=a["key"],KeyB=b["key"],Alignment=2,Locked=False)
        def check(record):
            _mates(dict(mates=[record]),dict(mates=[self.contact]),{"Follower":binding})
        check(row)
        for changes in (dict(First="Roller",Second="Cam",KeyA=b["key"],KeyB=a["key"]),
                        dict(KeyA="foreign"),dict(KeyB="foreign"),dict(Kind="tangent"),
                        dict(Alignment=0),dict(Alignment=True),dict(Alignment=2.),dict(Locked=True),dict(Locked=0)):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                check(dict(row,**changes))

    def test_job_and_plan_overflow(self):
        for field,limit in (("parts",192),("instances",192),("mates",512)):
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,str(limit)):
                mate_list(dict(self.spec,**{field:self.spec[field][:1]*(limit+1)}))
        with self.assertRaisesRegex(ValueError,"1536 selectors"):
            mate_compose(self.discovery,dict(self.plan,entities={str(i):{} for i in range(1537)}))
        with self.assertRaisesRegex(ValueError,"512 joint steps"):
            mate_compose(self.discovery,dict(self.plan,mates=[{}]*513))
        with self.assertRaisesRegex(ValueError,"operation list"):
            mate_patch(self.spec,dict(schema=1,remove=[],replace=[],add=[self.contact]*513))
