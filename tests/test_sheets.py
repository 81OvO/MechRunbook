"""Independent dimensions, cuts, part identities, layout and sealed replay."""
import json
import math
import subprocess
import sys
import unittest
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from mechrunbook import machine, sheets


ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT/"examples/sheets"


def load(name):
    return json.loads((CASES/(name+".json")).read_bytes())


def cli(*args,code=0):
    job = subprocess.run([sys.executable,"-B","-m","mechrunbook","sheets",*args],
                         cwd=ROOT,capture_output=True,timeout=90)
    if job.returncode != code:
        raise AssertionError((job.returncode,job.stdout[:1500],job.stderr[:500]))
    return json.loads(job.stdout)


class Discovery(unittest.TestCase):
    def test_directory(self):
        result=cli("tools")
        self.assertEqual(result["status"],"OK")
        self.assertTrue((ROOT/result["example"]).is_file())
        self.assertTrue((ROOT/result["guide"]).is_file())


@unittest.skipUnless(find_spec("OCP"),"OCP required for actual geometry")
class SheetChecks(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"sheets"
        self.request=load("bracket")

    def test_shape_step_dimensions_and_real_cut_area(self):
        original=deepcopy(self.request)
        result=sheets.build(self.request,out=self.root)
        self.assertEqual(original,self.request)
        self.assertEqual(result["status"],"PASS")
        self.assertFalse(result["manufacturing_release"])
        plate=result["parts"]["Bearing"]
        self.assertEqual(plate["measured"]["primary"],"XY")
        section=plate["layout"]["section"]
        self.assertAlmostEqual(section["area_mm2"],112*14-12*14*2-(20-12)*4,places=6)
        self.assertEqual(section["regions"],3)
        v=112*54*14-math.pi*(6**2*14*2+(10**2-6**2)*4)
        self.assertAlmostEqual(plate["readback"]["volume_mm3"],v,places=5)
        self.assertEqual(result["assembly"]["bill"]["Pin"]["instances"],["guide1","guide2"])
        self.assertAlmostEqual(result["assembly"]["bill"]["Pin"]["mass_kg"],2*math.pi*5.9**2*30*7850e-9)
        self.assertFalse(plate["layout"]["conflicts"])
        tree=ElementTree.parse(self.root/"part_Bearing.svg")
        labels={e.get("data-ref"):e.text for e in tree.iter() if e.get("data-ref")}
        for key,mm in {"X":112,"Y":54,"Z":14,"Z1":10,"C1.D":12,"C2.D":20,"PITCH":72}.items():
            self.assertAlmostEqual(float(labels["dim."+key]),mm)
        self.assertIn("balloon.C3",labels)
        self.assertIn(b"url(#hatch)",(self.root/"part_Bearing.svg").read_bytes())
        self.assertIn(b"url(#detail)",(self.root/"part_Bearing.svg").read_bytes())
        self.assertEqual(sheets.verify(self.root,expect_sha256=result["manifest_sha256"]),dict(result,verified=True))

    def test_auto_draft_does_not_invent_material_or_tolerance(self):
        draft=sheets.inspect(load("model"))
        self.assertIsNone(draft["parts"]["Pin"]["material"])
        self.assertTrue(all(row["deviations_mm"] is None for row in draft["parts"]["Bearing"]["dimensions"]))
        result=sheets.build(draft)
        self.assertEqual(result["status"],"UNVERIFIED")
        self.assertIn("tolerance_pending",{r["code"] for r in result["issues"]})

    def test_replayable_model_ledger(self):
        raw=load("model")
        data=machine.model(raw)
        self.assertEqual(sheets.inspect(raw),sheets.inspect(data))
        pair=dict(arguments=raw,ledger=data)
        self.assertEqual(sheets.inspect(pair),sheets.inspect(raw))
        data["instances"]["bed"]["mass_kg"]+=.1
        with self.assertRaises(ValueError):
            sheets.inspect(pair)

    def test_bad_example_keeps_failures_during_cli_replay(self):
        expected={"nominal_mismatch","overconstrained_chain","duplicate_dimension","missing_dimension",
                  "bill_mismatch","balloon_occlusion","text_occlusion"}
        result=cli("build",CASES/"conflict.json","--out",self.root,code=1)
        self.assertLessEqual(expected,{row["code"] for row in result["issues"]})
        pin=sha256((self.root/"manifest.json").read_bytes()).hexdigest()
        self.assertTrue(cli("verify",self.root,"--expect-sha256",pin,code=1)["verified"])
        self.assertEqual(cli("verify",self.root,"--expect-sha256","0"*64,code=2)["status"],"ERROR")

    def test_mismatched_sheet_and_materialized_position(self):
        self.request["parts"]["Bearing"]["revision"]="A"
        self.request["assembly"]["placements"]["guide1"]["basis"]=[[0,1,0],[-1,0,0],[0,0,1]]
        self.request["model"]["parts"]["Pin"]["solid"]["features"][0]["radius"]=5.8
        result=sheets.build(self.request)
        self.assertLessEqual({"stale_geometry","stale_model","revision_mismatch","placement_mismatch",
                              "nominal_mismatch","bill_mismatch"},{r["code"] for r in result["issues"]})
        self.assertEqual(result["status"],"FAIL")

    def test_missing_control_targets_finish_and_bad_limits(self):
        sheet=self.request["parts"]["Bearing"]
        sheet["finish"][1]["feature"]="C999"
        sheet["controls"][1]["datums"]=["B","A","C"]
        sheet["controls"][0]["feature"]="Q"
        sheet["dimensions"][0]["deviations_mm"]=[.1,-.1]
        result=sheets.build(self.request)
        self.assertLessEqual({"finish_reference","geometric_control_conflict","control_reference",
                              "invalid_limits"},{row["code"] for row in result["issues"]})

    def test_empty_detail_and_external_section(self):
        view=self.request["parts"]["Bearing"]["views"]
        view["section_mm"]=70
        view["detail"]["center_mm"]=[100,600]
        result=sheets.build(self.request)
        self.assertLessEqual({"empty_section","cut_outside_solid","empty_or_unmagnified_detail"},
                             {row["code"] for row in result["issues"]})

    def test_repeated_orientation_and_duplicate_numbers(self):
        part=self.request["parts"]["Pin"]
        part["number"]=self.request["parts"]["Bearing"]["number"]
        part["datums"]["B"]=part["datums"]["A"]
        result=sheets.build(self.request)
        self.assertLessEqual({"duplicate_drawing_number","duplicate_or_gapped_datum"},
                             {row["code"] for row in result["issues"]})

    def test_side_cut_and_local_coordinate_frame(self):
        raw=load("model")
        raw.update(frame="cell",world_pose=dict(xyz_mm=[10,20,30],basis=[[0,1,0],[-1,0,0],[0,0,1]]))
        raw["parts"]["Pin"]["solid"]["features"][0]["axis"]=[1,0,0]
        spec=sheets.inspect(raw)
        self.assertEqual(spec["parts"]["Pin"]["views"]["primary"],"YZ")
        data=sheets.build(spec)
        self.assertEqual(data["frame"],"cell")
        self.assertAlmostEqual(data["parts"]["Pin"]["layout"]["section"]["area_mm2"],11.8*30)

    def test_cli_authoring_and_tamper_detection(self):
        path=self.root.with_suffix(".json")
        self.assertEqual(cli("inspect",CASES/"model.json","--out",path)["status"],"DRAFT")
        self.assertEqual(cli("inspect",CASES/"model.json","--out",path,code=2)["status"],"ERROR")
        self.assertEqual(cli("build",path,"--out",self.root,code=3)["status"],"UNVERIFIED")
        for filename in ("part_Pin.step","assembly.svg","part_Bearing.svg","bill.csv","result.json"):
            file=self.root/filename
            saved=file.read_bytes()
            file.write_bytes(saved+b" ")
            with self.assertRaises(ValueError):
                sheets.verify(self.root)
            file.write_bytes(saved)
        (self.root/"extra").write_bytes(b"unexpected")
        with self.assertRaises(ValueError):
            sheets.verify(self.root)

    def test_schema_and_output_guards(self):
        self.request["parts"]["Pin"]["finish"][0]["ra_um"]=True
        with self.assertRaises(ValueError):
            sheets.build(self.request,out=self.root)
        self.assertFalse(self.root.exists())
        self.root.mkdir()
        with self.assertRaises(FileExistsError):
            sheets.build(load("bracket"),out=self.root)

