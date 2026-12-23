"""Offline tests. Dummy .SLDASM and .SLDPRT paths contain plain text only."""

from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import sw

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT/"examples"/"sw"


def sample(name):
    return json.loads((EXAMPLES/(name+".json")).read_bytes())


class SwTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.out = self.root/"离线 job"
        self.src = self.root/"input"
        self.src.mkdir()
        for name in ["Guide.SLDASM", "Block.SLDPRT"]:
            (self.src/name).write_text("Synthetic offline placeholder for "+name, encoding="ascii")
        self.request = sw.manifest(self.src,"Guide.SLDASM",["Block.SLDPRT"])["request"]
        self.driver = {"name":"Phase_deg", "unit":"deg", "values":[0,35.5,0]}

    def cli(self, *args, data=b"", code=0):
        proc = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "sw", *args],
                              input=data, capture_output=True, timeout=20, cwd=ROOT)
        self.assertEqual(proc.returncode, code, proc.stdout+proc.stderr)
        self.assertFalse(proc.stderr)
        value = json.loads(proc.stdout)
        self.assertEqual(value["native_status"], "NOT_RUN")
        self.assertEqual(value["schema"], 1)
        if code == 2:
            self.assertEqual(value["status"], "ERROR")
            self.assertTrue(value["error"]["message"])
        return value

    def test_discovery_and_probe_missing_home(self):
        self.assertEqual(set(self.cli("tools")["tools"]),
                         {"probe", "manifest", "package-index", "package-check", "screen", "validate", "execute", "audit", "isolation-test", "motion-plan", "motion-pair", "drag-check", "linkage-plan", "linkage-pose", "linkage-view", "linkage-check",
                          "mate-list", "mate-add", "mate-prepare", "mate-resolve", "mate-validate",
                          "mate-execute", "mate-audit", "mate-patch", "mate-edit", "mate-diagnose", "mate-pick", "mate-catalog", "mate-compose", "mate-cam-cycle", "mate-train-cycle",
                          "mate-scan", "mate-build", "mate-repair", "mate-from-receipt",
                          "mate-plan", "mate-autofix", "mate-readback", "live", "live-compare", *sw.JOBS})
        probe = self.cli("probe", "--home", self.root/"absent")
        self.assertEqual(probe["status"], "OK")
        self.assertFalse(probe["available"])
        self.assertFalse(probe["live_ready"])
        self.assertFalse((self.root/"absent").exists())

    def test_fake_installation_without_version_is_not_ready(self):
        (self.root/"SLDWORKS.exe").write_bytes(b"no PE metadata")
        result = sw.probe(self.root)
        self.assertFalse(result["available"])
        self.assertTrue(result["candidates"][0]["executable_found"])

    def test_example_plate_and_drawing(self):
        data = (EXAMPLES/"plate.json").read_bytes()
        result = self.cli("part", "-", "--out", self.out, data=data)
        self.assertEqual(result["status"], "PREPARED")
        stats = result["geometry"]
        self.assertAlmostEqual(stats["area_mm2"], 4000-85*math.pi)
        self.assertAlmostEqual(stats["volume_mm3"], 6*(4000-85*math.pi))
        self.assertAlmostEqual(stats["centroid_mm"][0], 40+14*49*math.pi/(4000-85*math.pi))
        self.assertAlmostEqual(stats["centroid_mm"][1], 25)
        self.assertAlmostEqual(stats["centroid_mm"][2], 3)
        job = Path(result["artifact"]).read_bytes()
        self.assertEqual(sha256(job).hexdigest(), result["job_sha256"])
        self.assertEqual(json.loads(job), dict(sample("plate"), operation="part"))
        dxf = Path(result["dxf"]).read_bytes()
        self.assertEqual(sha256(dxf).hexdigest(), result["dxf_sha256"])
        self.assertEqual(dxf.count(b"CIRCLE"), 5)
        self.assertIn(b"$INSUNITS\r\n70\r\n4\r\n", dxf)
        self.assertIn(b"90\r\n4\r\n70\r\n1\r\n", dxf)
        self.assertFalse(list(self.out.glob("*.SLDPRT")))

    def test_plate_without_holes(self):
        request = sample("plate")
        request["part"]["holes"] = []
        stats = sw.prepare("part", request, self.out)["geometry"]
        self.assertEqual(stats["volume_mm3"], 24000)
        self.assertEqual(stats["centroid_mm"], [40,25,3])

    def test_plate_invalid_input_no_output(self):
        def hole(x):
            return {"x_mm":x, "y_mm":12, "diameter_mm":.4}
        for change in [{"holes":[hole(79.8)]}, {"holes":[hole(10),hole(10.4)]},
                       {"holes":[hole(10),hole(10.2)]}, {"holes":[hole(79.9)]},
                       {"holes":[hole(0)]}, {"holes":[hole(11)]*257},
                       {"holes":[{"z_mm":7}]}, {"thickness_mm":True},
                       {"width_mm":float("inf")}, {"height_mm":0}, {"name":"CON"},
                       {"name":"Test\\file"}, {"source_dir":"."}]:
            request = sample("plate")
            request["part"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                sw.prepare("part", request, self.out)
            self.assertFalse(self.out.exists())

    def test_assembly_flat_manifest_and_independent_copies(self):
        req = self.cli("manifest",self.src,"--entry","Guide.SLDASM","--part","Block.SLDPRT")["request"]
        self.assertEqual(req,self.request)
        req["source_dir"] = "input"
        req["assembly"]["files"].reverse()
        for op in ["inspect","rebuild","drive","interference"]:
            if op in ("drive","interference"):
                req["driver"] = self.driver
            path = self.root/(op+".json")
            path.write_text(json.dumps(req),encoding="utf-8")
            value = self.cli(op,path,"--out",self.out/op)
            self.assertFalse(value["references_verified"])
            job = json.loads(Path(value["artifact"]).read_bytes())
            self.assertEqual(job["assembly"]["files"][0]["name"],"Guide.SLDASM")
            self.assertEqual(job["driver"], req.get("driver"))
            for file in self.src.iterdir():
                target = self.out/op/"model"/file.name
                self.assertEqual(target.read_bytes(),file.read_bytes())
                self.assertFalse(target.samefile(file))
        self.assertEqual(sw.prepare("interference",self.request,self.out/"static")["positions"],1)

    def test_driver_contract(self):
        for op, driver in [("drive",None),("inspect",self.driver), ("rebuild",self.driver),
                           ("drive",dict(self.driver, name="A = 1")), ("drive",dict(self.driver, unit="rad")),
                           ("drive",dict(self.driver, values=[True])), ("drive",dict(self.driver, values=[])),
                           ("drive",dict(self.driver,values=[0]*513))]:
            with self.assertRaises(ValueError):
                sw.prepare(op,dict(self.request,driver=driver),self.out)
        self.assertFalse(self.out.exists())

    def test_manifest_rejects_nested_or_missing_files(self):
        for name in ["../Block.SLDPRT","D:Block.SLDPRT","CON.SLDPRT","A..B.SLDPRT",
                     "sub.SLDASM","Block.SLDPRT:other","Block.sldprt\\bad.SLDPRT"]:
            with self.assertRaises(ValueError):
                sw.manifest(self.src, "Guide.SLDASM", [name])
        for parts in [[],["Block.SLDPRT","block.sldprt"],["Unknown.SLDPRT"]]:
            with self.assertRaises(ValueError):
                sw.manifest(self.src,"Guide.SLDASM",parts)

    def test_manifest_rejects_wrong_digest_or_malformed_mapping(self):
        for variant in ("missing","duplicate","changed","bad","extra"):
            req = deepcopy(self.request)
            files = req["assembly"]["files"]
            if variant == "missing":
                files.pop(0)
            elif variant == "duplicate":
                files.append(files[1])
            elif variant == "extra":
                req["live"] = True
            else:
                files[1]["sha256"] = "0"*64 if variant=="changed" else "bad"
            with self.assertRaises(ValueError):
                sw.prepare("inspect",req,self.out)
            self.assertFalse(self.out.exists())

    def test_reject_existing_and_nested_out(self):
        self.out.mkdir()
        marker = self.out/"note"
        marker.write_bytes(b"Keep")
        with self.assertRaises(FileExistsError):
            sw.prepare("inspect",self.request,self.out)
        self.assertEqual(marker.read_bytes(), b"Keep")
        with self.assertRaises(ValueError):
            sw.prepare("inspect",self.request,self.src/"subfolder"/"new")
        self.assertFalse((self.src/"subfolder").exists())

    def test_link_rejection(self):
        link = self.root/"link"
        if sys.platform == "win32":
            # A junction exercises reparse-point refusal without symlink privileges.
            import _winapi
            _winapi.CreateJunction(str(self.src), str(link))
            self.addCleanup(link.rmdir)
        else:
            link.symlink_to(self.src, target_is_directory=True)
        with self.assertRaises(ValueError):
            sw.manifest(link,"Guide.SLDASM",["Block.SLDPRT"])
        with self.assertRaises(ValueError):
            sw.prepare("part",sample("plate"),link/"output")
        self.assertFalse((self.src/"output").exists())

    def test_screen_contact_and_overlap(self):
        clear = self.cli("screen",EXAMPLES/"screen.json")
        self.assertEqual((clear["status"],clear["touching_count"]), ("PASS",1))
        hit = self.cli("screen",EXAMPLES/"screen-overlap.json",code=1)
        self.assertEqual((hit["worst_index"],hit["maximum_overlap_mm3"]), (2,112))
        self.assertFalse(hit["native_interference_verified"])
        self.assertEqual(hit["overlap_extents_mm"],[2,14,4])

    def test_screen_decimal_threshold(self):
        payload = (b'{"schema":1,"fixed":{"min_mm":[0,0,0],"max_mm":[1,1,1]},'
                   b'"moving":{"min_mm":[0,0,0],"max_mm":[1,1,1]},'
                   b'"offsets_mm":[[SHIFT,0,0]]}')
        def at(shift, code):
            return self.cli("screen", "-", data=payload.replace(b"SHIFT",shift), code=code)
        hit = at(b"0.99999999999999999", 1)
        self.assertEqual(hit["maximum_overlap_mm3"], 1e-17)
        self.assertEqual(hit["overlap_extents_mm"], [1e-17,1,1])
        self.assertEqual(hit["touching_count"], 0)
        self.assertEqual(at(b"1.00000000000000000", 0)["touching_count"], 1)
        self.assertEqual(at(b"1.00000000000000001", 0)["touching_count"], 0)
        for value in (b"NaN", b"Infinity", b"1e-999", b"0."+b"9"*65, b"1000000000.00000000001"):
            at(value, 2)
        self.cli("screen", "-", data=payload.replace(b"SHIFT",b"1")+b" "*1048576, code=2)

    def test_screen_rejects_volume_underflow(self):
        payload = (b'{"schema":1,"fixed":{"min_mm":[-1,-1,-1],"max_mm":[0,0,0]},'
                   b'"moving":{"min_mm":[0,0,0],"max_mm":[1,1,1]},'
                   b'"offsets_mm":[[-1e-150,-1e-150,-1e-150]]}')
        self.assertIn("underflow", self.cli("screen","-",data=payload,code=2)["error"]["message"])

    def test_screen_bad_data(self):
        for change in [dict(offsets_mm=[]),dict(offsets_mm=[[1,2]]),
                       dict(offsets_mm=[[0,1,True]]),dict(fixed=dict(min_mm=[1,2,3],max_mm=[1,5,6]))]:
            with self.assertRaises(ValueError):
                sw.screen(dict(sample("screen"),**change))

    def test_no_live_or_permissive_json(self):
        self.cli("inspect","-","--out",self.out,"--live",code=2)
        for data in (b'{"schema":1,"schema":1}', b'{"schema":NaN}',b'{"schema":true}',b'[]'):
            self.cli("part","-","--out",self.out,data=data,code=2)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
