from copy import deepcopy
from pathlib import Path
import json
import tempfile
import unittest

from mechrunbook.reopen import review


def sample():
    return json.loads((Path(__file__).parents[1]/"examples/reopen/fixture.json").read_bytes())


class Reopen(unittest.TestCase):
    def test_unobserved(self):
        d = dict(sample(), runs=[], relocation=False)
        r = review(d)
        self.assertEqual(r["sessions"], [])
        self.assertEqual(r["verified_directories"], 0)
        self.assertFalse(r["orientation_checked"])
        for key in ("status", "open_status", "host_status", "functional_status", "relocation_status"):
            self.assertEqual(r[key], "UNVERIFIED")
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(review(d, package=td)["status"], "FAIL")
            for k in d["files"]:
                (Path(td)/k).write_bytes(("synthetic-"+k).encode())
            self.assertEqual(review(d, package=td)["status"], "UNVERIFIED")
        d["fixed"] = dict.fromkeys(d["fixed"], True)
        self.assertEqual(review(dict(d, purpose="motion"))["status"], "FAIL")
        with self.assertRaises(ValueError):
            review(dict(d, runs=None))

    def test_same_directory(self):
        d = sample()
        self.assertEqual(review(d)["status"], "PASS")
        d["runs"][1] = dict(deepcopy(d["runs"][0]), id="copy")
        d["runs"][1]["directory"] = d["runs"][1]["directory"].upper()
        r = review(d)
        self.assertEqual((r["status"],r["verified_directories"]), ("UNVERIFIED",1))

    def test_offsite_reference(self):
        d = sample()
        d["runs"][1]["references"][1] = d["runs"][0]["references"][1]
        self.assertEqual(review(d)["status"], "FAIL")

    def test_stale(self):
        for k in ("bodies","poses","files","fixed"):
            d = sample()
            d["runs"][1][k].popitem()
            self.assertEqual(review(d)["status"], "FAIL")

    def test_moves_and_rotations(self):
        d = sample()
        item = d["runs"][1]["poses"]["rotor.SLDPRT"]
        item[11] += .05
        self.assertEqual(review(d)["status"], "FAIL")
        item[11] -= .05
        item[:6] = [0,1,0,-1,0,0]
        self.assertEqual(review(d)["status"], "FAIL")
        item[1] = -1
        with self.assertRaises(ValueError):
            review(d)

    def test_fixed(self):
        d = sample()
        d["purpose"] = "limited"
        self.assertEqual(review(d)["status"], "UNVERIFIED")
        for x in [d]+d["runs"]:
            x["fixed"]["rotor.SLDPRT"] = True
        self.assertEqual(review(d)["status"], "FAIL")

    def test_exit(self):
        d = sample()
        for k, v in (("events",[1000]),("exit",-1),("closed",False),("worker",2)):
            x = deepcopy(d)
            x["runs"][0]["host"][k] = v
            r = review(x)
            self.assertEqual((r["status"],r["functional_status"]), ("ERROR","PASS"))

    def test_rebuild(self):
        d = sample()
        run = d["runs"][0]
        run["rebuilds"] = []
        self.assertEqual(review(d)["status"], "UNVERIFIED")
        run["rebuilds"] = [{"ok":True,"pending":1}]
        self.assertEqual(review(d)["status"], "FAIL")
        run["rebuilds"][0]["pending"] = 0
        run["opens"][0]["warning"] = 16
        self.assertEqual(review(d)["status"], "UNVERIFIED")
        run["opens"][0]["error"] = 1
        self.assertEqual(review(d)["status"], "FAIL")

    def test_measure_files(self):
        d = sample()
        with tempfile.TemporaryDirectory() as td:
            for k in d["files"]:
                (Path(td)/k).write_bytes(("synthetic-"+k).encode())
            self.assertEqual(review(d,package=td)["package_status"],"PASS")
            (Path(td)/d["entry"]).write_bytes(b"replaced")
            self.assertEqual(review(d,package=td)["status"],"FAIL")
            (Path(td)/d["entry"]).unlink()
            self.assertEqual(review(d,package=td)["package_mismatches"],[d["entry"]])

    def test_safe_inventory(self):
        for k in ("../foreign", "nul", ".","bad:stream", "dup."):
            with self.assertRaises(ValueError):
                review(dict(sample(), entry=k))
