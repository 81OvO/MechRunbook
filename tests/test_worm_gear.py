"""Two occurrences of one shaft model, carried by perpendicular bearings."""

from copy import deepcopy
import unittest

from mechrunbook.sw import (mate_add, mate_catalog, mate_compose, mate_diagnose, mate_list,
                            mate_patch, mate_resolve, tools)
from mechrunbook.sw.mate_evidence import _mates


def assembly():
    z,y,x = [0,0,-1],[0,-1,0],[-1,0,0]
    upright = [1,0,0,0,1,0,0,0,1]
    side = [1,0,0,0,0,-1,0,1,0]
    bed = dict(width_mm=100,height_mm=80,thickness_mm=5,holes=[dict(x_mm=20,y_mm=20,diameter_mm=4)])
    block = dict(width_mm=50,height_mm=30,thickness_mm=6,holes=[dict(x_mm=35,y_mm=15,diameter_mm=4)])
    shaft = dict(width_mm=4,height_mm=4,thickness_mm=40,holes=[],profile="disk")
    bodies = [dict(id=name,file=file+".SLDPRT",origin_mm=origin,rotation=rotation)
              for name,file,origin,rotation in (("Bed","Bed",[0,0,0],upright),
                                               ("Block","Block",[0,0,35],side),
                                               ("A","Shaft",[18,18,0],upright),
                                               ("B","Shaft",[33,0,22],side))]
    parts = [dict(file=file+".SLDPRT",plate=plate)
             for file,plate in (("Bed",bed),("Block",block),("Shaft",shaft))]
    request = dict(schema=1,operation="discover",name="Drive",base="Bed",parts=parts,instances=bodies,mates=[])
    refs = {key:dict(surface="plane",instance=name,direction=axis)
            for key,name,axis in (("BedX","Bed",x),("BedY","Bed",y),("BedZ","Bed",z),("Top","Bed",[0,0,1]),
                                  ("BlockX","Block",x),("BlockY","Block",y),("BlockZ","Block",z),
                                  ("FaceA","A",z),("FaceB","B",y))}
    for name in ("Bed","Block","A","B"):
        refs["Axis"+name] = dict(surface="cylinder",instance=name,radius_mm=2)
    steps = [dict(id="Seat"+k,kind="coincident",a="Bed"+k,b="Block"+k) for k in ("X","Y")]
    steps.append(dict(id="SeatZ",kind="coincident",a="Top",b="BlockZ"))
    for key,base,plane in (("A","Bed","BedZ"),("B","Block","BlockY")):
        steps.append(dict(id="Support"+key,kind="revolute",a="Axis"+base,b="Axis"+key,
                          seat_a=plane,seat_b="Face"+key))
    steps.append(dict(id="DrivePair",kind="worm_gear",a="AxisA",b="AxisB",numerator=2,denominator=37,reverse=0))
    plan = dict(schema=1,entities=refs,mates=steps)
    intent = dict(schema=1,base="Bed",rigid_pairs=[["Bed","Block"]],
                  inputs=[dict(instance="A",kind="rotation",point_mm=[20,20,0],axis=[0,0,1])],
                  followers=[dict(instance="B",kind="rotation",point_mm=[35,0,20],axis=[0,1,0],gains=[-2/37]),
                             dict(instance="Block",kind="translation",axis=[1,0,0],gains=[0])])
    return request,plan,intent


class WormGear(unittest.TestCase):
    def setUp(self):
        self.discovery,self.plan,self.intent = assembly()
        self.design = mate_compose(self.discovery,self.plan,intent=self.intent)
        self.spec = self.design["request"]
        self.worm = self.spec["mates"][-1]

    def test_each_axis_has_its_own_signed_projection(self):
        self.assertIn("worm_gear",tools()["mates"]["kinds"])
        self.assertEqual(self.design["status"],"COMPOSED")
        report = self.design["diagnosis"]
        self.assertEqual((report["instantaneous_dof"],report["constraint_rank"]),(1,17))
        self.assertAlmostEqual(report["responses"][1]["gains"][0],-2/37)
        self.assertEqual(report["responses"][1]["angular_gains"],[[0,-2/37,0]])
        self.assertFalse(report["native_direction_verified"] or report["cad_started"])
        changed = dict(self.worm,reverse=1)
        spec = mate_patch(self.spec,dict(schema=1,remove=[],add=[],replace=[changed]))["request"]
        check = mate_diagnose(spec,self.intent)
        self.assertEqual(check["status"],"FAIL")
        self.assertIn("wrong_direction",{issue["code"] for issue in check["issues"]})
        self.assertEqual(check["incompatible_mates"][0]["mate"],"DrivePair")
        self.intent["followers"][0]["gains"] = [2/37]
        self.assertEqual(mate_diagnose(spec,self.intent)["status"],"OK")

    def test_incidental_axis_sign_in_supplied_catalog(self):
        catalog = mate_catalog(self.discovery)
        for face in catalog["faces"]:
            if face["surface"]=="cylinder" and face["instance"]=="B":
                face["direction"] = [0,0,-1]
        result = mate_compose(self.discovery,self.plan,intent=self.intent,catalog=catalog)
        self.assertEqual(result["status"],"COMPOSED")
        self.assertEqual(result["request"]["mates"][-1],self.worm)
        self.plan["entities"]["AxisB"]["direction"] = [0,-1,0]
        with self.assertRaisesRegex(ValueError,"canonical"):
            mate_compose(self.discovery,self.plan)
        self.worm["a"]["direction"] = [0,0,-1]
        with self.assertRaisesRegex(ValueError,"canonical"):
            mate_list(self.spec)

    def test_invalid_counts_and_phase_flags(self):
        for key in ("numerator","denominator"):
            for count in (0,-1,1.0,True,1.5,1000001):
                with self.subTest(key=key,count=count),self.assertRaises(ValueError):
                    mate_add(self.discovery,dict(self.worm,**{key:count}))
        for flag in (False,1.0,2):
            with self.assertRaises(ValueError):
                mate_add(self.discovery,dict(self.worm,reverse=flag))
        with self.assertRaises(ValueError):
            mate_add(self.discovery,dict(self.worm,lead_mm=10))

    def test_intersecting_parallel_or_unseated(self):
        with self.assertRaisesRegex(ValueError,"directions"):
            mate_add(self.discovery,dict(self.worm,kind="gear"))
        for dx in (-15,-15+1e-6):
            body = deepcopy(self.discovery)
            body["instances"][-1]["origin_mm"][0] += dx
            with self.assertRaisesRegex(ValueError,"intersect"):
                mate_add(body,self.worm)
        self.discovery["instances"][-1]["rotation"] = self.discovery["instances"][-2]["rotation"]
        with self.assertRaisesRegex(ValueError,"perpendicular"):
            mate_add(self.discovery,self.worm)
        for omit in ("SupportA_seat","SupportB_axis","SeatX"):
            incomplete = dict(self.spec,mates=[r for r in self.spec["mates"] if r["id"]!=omit])
            with self.subTest(omit=omit),self.assertRaisesRegex(ValueError,"unsupported_worm_motion"):
                mate_list(incomplete)
            self.assertIn("unsupported_worm_motion",{r["code"] for r in mate_diagnose(incomplete,self.intent)["issues"]})

    def test_duplicate_and_locked_spins(self):
        with self.assertRaisesRegex(ValueError,"duplicate mate"):
            mate_add(self.spec,dict(self.worm,id="Redundant"))
        self.spec["mates"][3]["kind"] = "concentric_locked"
        with self.assertRaisesRegex(ValueError,"unsupported_worm_motion"):
            mate_list(self.spec)

    def test_evidence_rejects_wrong_order_instance_ratio_and_flag(self):
        binding = mate_resolve(self.spec,mate_catalog(self.discovery))["bindings"][-1]
        row = dict(Id="DrivePair",Kind="worm_gear",Locked=False,First="A",Second="B",Reverse=False,
                   Numerator=2,Denominator=37,KeyA=binding["a"]["key"],KeyB=binding["b"]["key"])

        def audit(receipt):
            _mates(dict(mates=[receipt]),dict(mates=[self.worm]),{"DrivePair":binding})

        audit(row)
        for change in (dict(First="B",Second="A"),dict(Second="A"),dict(KeyB="foreign"),
                       dict(Kind="gear"),dict(Numerator=3),dict(Denominator=38),dict(Reverse=True)):
            with self.subTest(change=change),self.assertRaises(ValueError):
                audit(dict(row,**change))
