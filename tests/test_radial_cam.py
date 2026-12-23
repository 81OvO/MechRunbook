"""Radial cam preparation, contact kinematics and rejection of invalid profiles."""

from copy import deepcopy
import json
from math import atan, cos, degrees, pi, sin, tau
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.sw import (mate_add, mate_cam_cycle, mate_catalog, mate_compose, mate_diagnose,
                            mate_list, mate_patch, mate_pick, mate_prepare, mate_resolve)


def design(count=144, dwell=False):
    pitch = [25+2*cos(tau*i/count) for i in range(count)]
    if dwell:
        pitch = [25+2*cos(tau*i/count)**3 for i in range(count)]
        for i in range(count//4-2,count//4+3):
            pitch[i] = 25
    h = tau/count
    slope = 0 if dwell else -2*sin(h)/h
    rotation = [1,0,0,0,1,0,0,0,1]
    stocks = [dict(width_mm=120,height_mm=80,thickness_mm=5,holes=[dict(x_mm=40,y_mm=40,diameter_mm=6)]),
              dict(profile="radial_cam",width_mm=72,height_mm=72,thickness_mm=6,
                   pitch_mm=pitch,roller_radius_mm=4,holes=[dict(x_mm=36,y_mm=36,diameter_mm=6)]),
              dict(width_mm=20,height_mm=10,thickness_mm=4,holes=[dict(x_mm=5,y_mm=5,diameter_mm=4)]),
              dict(profile="disk",width_mm=8,height_mm=8,thickness_mm=6,holes=[dict(x_mm=4,y_mm=4,diameter_mm=4)])]
    names = ["Frame","Cam","Guide","Roller"]
    origins = [[0,0,0],[4,4,5],[60,35,11],[61,36,5]]
    parts = [dict(file=name+".SLDPRT",plate=plate) for name,plate in zip(names,stocks)]
    bodies = [dict(id=name,file=name+".SLDPRT",rotation=list(rotation),origin_mm=origin)
              for name,origin in zip(names,origins)]
    doc = dict(schema=1,name="Radial",operation="discover",base="Frame",parts=parts,instances=bodies,mates=[])
    refs = {"Path":dict(instance="Cam",surface="cam_path",through_mm=[40,40,5],direction=[0,0,1]),
            "Rim":dict(instance="Roller",surface="cylinder",radius_mm=4)}
    for name,radius in zip(names,(3,3,2,2)):
        refs[name+"Axis"] = dict(instance=name,surface="cylinder",radius_mm=radius)
    for name,labels in (("Frame","YZ"),("Cam","Z"),("Guide","YZ")):
        for label in labels:
            axis = [0,-1,0] if label=="Y" else [0,0,-1]
            refs[name+label] = dict(instance=name,surface="plane",direction=axis)
    refs["Top"] = dict(instance="Frame",surface="plane",direction=[0,0,1])
    refs["RollerZ"] = dict(instance="Roller",surface="plane",direction=[0,0,1])
    steps = [dict(id="Bearing",kind="revolute",a="FrameAxis",b="CamAxis",seat_a="Top",seat_b="CamZ"),
             dict(id="Depth",kind="distance",a="FrameZ",b="GuideZ",distance_mm=11,flip=0),
             dict(id="Lateral",kind="distance",a="FrameY",b="GuideY",distance_mm=35,flip=0),
             dict(id="Hub",kind="shaft_hub",a="GuideAxis",b="RollerAxis",seat_a="GuideZ",seat_b="RollerZ"),
             dict(id="Contact",kind="cam_follower",a="Path",b="Rim")]
    plan = dict(schema=1,entities=refs,mates=steps)
    intent = dict(schema=1,base="Frame",rigid_pairs=[["Guide","Roller"]],
                  inputs=[dict(instance="Cam",kind="rotation",axis=[0,0,1],point_mm=[40,40,0])],
                  followers=[dict(instance=name,kind="translation",axis=[1,0,0],gains=[slope])
                             for name in ("Guide","Roller")])
    return doc,plan,intent


class RadialCam(unittest.TestCase):
    def setUp(self):
        self.doc,self.plan,self.intent = design()
        self.result = mate_compose(self.doc,self.plan,intent=self.intent)
        self.spec = self.result["request"]
        self.step = self.spec["mates"][-1]

    def test_stock_catalog_and_staging(self):
        self.assertEqual(self.result["status"],"COMPOSED")
        self.assertEqual(self.result["diagnosis"]["instantaneous_dof"],1)
        self.assertEqual(self.step["a"],dict(surface="cam_path",instance="Cam",point_mm=[36,36,0],direction=[0,0,1]))
        cat = mate_catalog(self.doc)
        cam = [e for e in cat["faces"] if e["instance"]=="Cam"]
        self.assertCountEqual([e["surface"] for e in cam],["plane","plane","cam_path","cylinder"])
        for face in cam:
            if face["surface"]=="plane":
                face["area_mm2"] += .1  # Native spline area differs from the nominal chord profile.
        spec = mate_compose(self.doc,self.plan,catalog=cat)["request"]
        self.assertEqual(spec,self.spec)
        before = mate_patch(spec,dict(schema=1,remove=["Contact"],replace=[],add=[]))["request"]
        after = mate_patch(before,dict(schema=1,remove=[],replace=[],add=[self.step]))["request"]
        self.assertEqual(after,self.spec)
        with TemporaryDirectory() as tmp:
            result = mate_prepare(spec,Path(tmp)/"job")
            self.assertEqual(json.loads(Path(result["artifact"]).read_bytes()),self.spec)
            self.assertFalse(result["cad_verified"])
        with self.assertRaisesRegex(ValueError,"spline"):
            mate_pick(self.spec,"Cam")

    def test_nominal_cycle_slope_and_pressure(self):
        report = mate_cam_cycle(self.spec,self.intent,"Contact",samples=144)
        self.assertFalse(report["actual_profile_verified"] or report["full_assembly_travel_verified"])
        self.assertAlmostEqual(report["initial_phase_deg"],90)
        self.assertAlmostEqual(report["stroke_mm"],4)
        rows = report["curve"]
        self.assertEqual(len(rows),145)
        for i,row in enumerate(rows):
            theta = pi/2+tau*i/144
            r = 25+2*cos(theta)
            slope = -2*sin(theta)*sin(tau/144)/(tau/144)
            self.assertAlmostEqual(row["pitch_radius_mm"],r,places=10)
            self.assertAlmostEqual(row["travel_mm"],r-25,places=10)
            self.assertAlmostEqual(row["slope_mm_per_rad"],slope,places=10)
            self.assertAlmostEqual(row["pressure_deg"],degrees(atan(abs(slope)/r)),places=10)
            self.assertLessEqual(row["pressure_deg"],report["max_pressure_deg"]+1e-10)
        coarse = mate_cam_cycle(self.spec,self.intent,"Contact",samples=13)
        self.assertEqual(coarse["stroke_mm"],report["stroke_mm"])
        self.assertEqual(coarse["max_pressure_deg"],report["max_pressure_deg"])

    def test_reversed_shaft_and_guide(self):
        for spin,slide in ((-1,1),(1,-1),(-1,-1)):
            intent = deepcopy(self.intent)
            intent["inputs"][0]["axis"] = [0,0,spin]
            for movement in intent["followers"]:
                movement["axis"] = [slide,0,0]
                movement["gains"][0] *= spin*slide
            curve = mate_cam_cycle(self.spec,intent,"Contact",samples=72)
            self.assertEqual((curve["branch"],curve["phase_direction"]),(slide,spin))
            self.assertAlmostEqual(curve["curve"][18]["travel_mm"],-2*spin*slide)

    def test_dwell_and_roller_spin(self):
        doc,plan,intent = design(144,True)
        result = mate_compose(doc,plan,intent=intent)
        self.assertEqual(result["status"],"COMPOSED")
        report = mate_cam_cycle(result["request"],intent,"Contact",samples=144)
        self.assertAlmostEqual(report["curve"][0]["slope_mm_per_rad"],0)
        self.assertAlmostEqual(report["curve"][1]["travel_mm"],0)
        self.assertGreater(report["stroke_mm"],3.99)
        plan["mates"][-2]["kind"] = "revolute"
        design_free = mate_compose(doc,plan,intent=intent)
        self.assertEqual(design_free["diagnosis"]["instantaneous_dof"],2)
        self.assertIsNone(design_free["request"])

    def test_bad_stock_and_roller_contact(self):
        for bad in (dict(pitch_mm=[25]*72),dict(pitch_mm=[25]*71),dict(pitch_mm=[25]*1441),
                    dict(pitch_mm=[25,26]*36),dict(pitch_mm=[25,True]*36),dict(roller_radius_mm=3.99),
                    dict(roller_radius_mm=0),dict(height_mm=80),dict(profile="disk")):
            doc = deepcopy(self.doc)
            doc["parts"][1]["plate"].update(bad)
            with self.subTest(keys=bad.keys()),self.assertRaises(ValueError):
                mate_add(doc,self.step)
        for dx,dz in ((.001,0),(-.001,0),(0,6),(0,-6)):
            doc = deepcopy(self.doc)
            doc["instances"][-1]["origin_mm"] = [61+dx,36,5+dz]
            with self.assertRaises(ValueError):
                mate_add(doc,self.step)
        for wrong in (dict(point_mm=[36,36,.01]),dict(direction=[0,0,-1]),dict(area_mm2=300),dict(radius_mm=24)):
            with self.assertRaises(ValueError):
                mate_add(self.doc,dict(self.step,a=dict(self.step["a"],**wrong)))

    def test_hidden_extrema_between_samples(self):
        cam = self.doc["parts"][1]["plate"]
        def pitch(base, lift):
            return [base+lift*cos(tau*(i-.125)/72) for i in range(72)]
        cam["pitch_mm"] = pitch(33.5,2.50012)
        with self.assertRaisesRegex(ValueError,"bounds"):
            mate_catalog(self.doc)
        cam["pitch_mm"] = pitch(25,2.5)
        t = tau*36.125/72
        cam["holes"].append(dict(x_mm=36+17.50006*sin(t),y_mm=36+17.50006*cos(t),diameter_mm=2))
        with self.assertRaisesRegex(ValueError,"core"):
            mate_catalog(self.doc)

    def test_nonradial_motion_even_if_initial_center_is_on_pitch(self):
        # Swap the guide to Y. At this pose its normal speed is nonzero,
        # but its trajectory cannot follow a centered radial lift law.
        self.plan["entities"]["FrameY"]["direction"] = [-1,0,0]
        self.plan["entities"]["GuideY"]["direction"] = [-1,0,0]
        self.plan["mates"][2]["distance_mm"] = 60
        with self.assertRaisesRegex(ValueError,"cam_missing_normal_travel"):
            mate_compose(self.doc,self.plan)

    def test_missing_split_or_changed_reference(self):
        cat = mate_catalog(self.doc)
        rim = next(e for e in cat["faces"] if e["surface"]=="cam_path")
        cat["faces"].remove(rim)
        with self.assertRaisesRegex(ValueError,"0 catalog matches"):
            mate_resolve(self.spec,cat)
        cat["faces"].extend([rim,dict(rim,key="other")])
        with self.assertRaisesRegex(ValueError,"2 catalog matches"):
            mate_resolve(self.spec,cat)
        cat["faces"][-1]["point_mm"] = [35,36,0]
        with self.assertRaisesRegex(ValueError,"unsplit"):
            mate_resolve(self.spec,cat)
        cat["faces"].pop()
        rim["area_mm2"] += .5
        with self.assertRaisesRegex(ValueError,"area"):
            mate_resolve(self.spec,cat)

    def test_no_centered_pivot_or_missing_guide(self):
        doc,plan = deepcopy(self.doc),deepcopy(self.plan)
        doc["parts"][1]["plate"]["holes"][0]["x_mm"] += 1
        for obj in doc["instances"][1:]:
            obj["origin_mm"][0] -= 1
        plan["entities"]["Path"]["through_mm"][0] -= 1
        with self.assertRaisesRegex(ValueError,"radial_cam_off_axis"):
            mate_compose(doc,plan)
        self.spec["mates"] = [row for row in self.spec["mates"] if row["id"]!="Lateral"]
        with self.assertRaisesRegex(ValueError,"cam_follower_not_guided"):
            mate_list(self.spec)
        self.assertEqual(mate_diagnose(self.spec,self.intent)["status"],"FAIL")
