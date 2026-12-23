from pathlib import Path
import json
import unittest

from mechrunbook.sw import mate_pick

ROOT=Path(__file__).resolve().parents[1]/"examples/sw/mates"


def read(case):
    return json.loads((ROOT/(case+".json")).read_bytes())


class Visibility(unittest.TestCase):
    def test_pick_start_and_hole(self):
        drive=read("rocker")
        self.assertTrue(mate_pick(drive,"Crank",xy=[5,15])["requested"]["clear"])
        self.assertFalse(mate_pick(drive,"Crank",xy=[5,5])["requested"]["on_material"])

    def test_covered_plate(self):
        result=mate_pick(read("laminated"),"Input",xy=[15,5])
        self.assertEqual(result["status"],"FAIL")
        self.assertIsNone(result["candidate"])
        self.assertEqual(result["requested"]["blockers"][0]["instance"],"Doubler")

    def test_known_snapshot(self):
        d=read("laminated")
        states=[dict(Id=b["id"],File=b["file"],Origin=b["origin_mm"],Rotation=b["rotation"],
                     Fixed=b["id"]==d["base"]) for b in d["instances"]]
        states[-1]["Origin"]=[10,0,10]
        result=mate_pick(d,"Input",states=states,xy=[20,5])
        self.assertEqual(result["status"],"FAIL")
        self.assertTrue(result["candidate"]["clear"])
        self.assertFalse(result["selection_verified"])
        with self.assertRaises(ValueError):
            mate_pick(d,"Input",states=states[:-1])

    def test_disk_and_exclusions(self):
        doc=read("extra/hub")
        self.assertFalse(mate_pick(doc,"Wheel",xy=[4,4])["requested"]["on_material"])
        self.assertTrue(mate_pick(doc,"Wheel",xy=[41,25])["requested"]["clear"])
        with self.assertRaises(ValueError):
            mate_pick(doc,"Stand")
        with self.assertRaises(ValueError):
            mate_pick(doc,"Shaft",margin=-.2)

    def test_invalid_pose_and_identity(self):
        d=read("rocker")
        states=[dict(Id=b["id"],File=b["file"],Origin=b["origin_mm"],Rotation=b["rotation"],
                     Fixed=b["id"]==d["base"]) for b in d["instances"]]
        for bad in (dict(states[0],Fixed=not states[0]["Fixed"]),states[1],
                    dict(states[0],Rotation=[1,0,0,0,0,1,0,-1,0]),
                    {k:v for k,v in states[0].items() if k!="Origin"}):
            with self.assertRaises(ValueError):
                mate_pick(d,"Crank",states=[bad]+states[1:])

    def test_clearance_near_hole(self):
        d=read("rocker")
        self.assertFalse(mate_pick(d,"Crank",xy=[5,7.1])["requested"]["clear"])
        self.assertTrue(mate_pick(d,"Crank",xy=[5,7.1],margin=.05)["requested"]["clear"])
        with self.assertRaises(ValueError):
            mate_pick(d,"Crank",xy=[float("inf"),7])
