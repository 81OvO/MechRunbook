"""Independent checks of local engineering sources and binding boundaries."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mechrunbook import knowledge as k, machine
from mechrunbook.knowledge.library import convert


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/"examples"/"knowledge"


def sample(name):
    return json.loads((DATA/(name+".json")).read_bytes())


def cli(*args, code=0, data=None):
    p = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "knowledge", *args],
                       capture_output=True, cwd=ROOT, input=data, timeout=30)
    if p.returncode != code or p.stderr:
        raise AssertionError((p.returncode, p.stdout[:500], p.stderr[:500]))
    return json.loads(p.stdout)


class Sources(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lib = self.root/"lib"
        self.lib.mkdir()
        self.out = self.root/"report"
        self.catalog = sample("catalog")
        for filename in ("synthetic.md", "offer.md"):
            (self.lib/filename).write_bytes((DATA/filename).read_bytes())
        self.write()

    def write(self):
        (self.lib/"catalog.json").write_text(json.dumps(self.catalog), "utf8")

    def test_known_conversions(self):
        for value, unit, target, expected in [
            (1, "in", "mm", 25.4), (1, "g/cm3", "kg/m3", 1000),
            (2, "N*m", "N*mm", 2000), (30, "rpm", "Hz", 0.5), (5, "%", "1", 0.05),
            (210, "GPa", "MPa", 210000), (0.24, "kN", "N", 240)
        ]:
            self.assertEqual(convert(value, unit, target), expected)
        with self.assertRaises(ValueError):
            convert(1, "mm", "N")

    def test_search_and_eligibility(self):
        req = sample("search")
        result = k.search(req, self.lib)
        self.assertEqual([r["id"] for r in result["matches"]], ["E", "L", "S"])
        self.assertEqual(k.search(dict(req, text="fixture capacity"), self.lib)["matches"][0]["id"], "L")
        self.assertEqual(k.search(dict(req, as_of="2027-01-01"), self.lib)["status"], "FAIL")
        self.assertEqual(k.search(dict(req, scope=["outdoor"]), self.lib)["matches"], [])
        self.assertEqual(k.search(dict(req, kind="manufacturer"), self.lib)["status"], "FAIL")

    def test_missing_and_conflicting_requirements(self):
        for patch, issue in [
            (dict(cards=["unknown"]), "CARD_MISSING"), (dict(fact="other"), "FACT_MISSING"),
            (dict(kind="standard"), "KIND_MISMATCH"), (dict(scope=["shaft"]), "SCOPE_MISMATCH"),
            (dict(unit="mm"), "UNIT_MISMATCH"), (dict(edition="B"), "EDITION_MISMATCH")
        ]:
            request = sample("resolve")
            request["bindings"]["loadRating"].update(patch)
            self.assertEqual(k.resolve(request, self.lib)["issues"][0]["code"], issue)
        self.catalog["cards"][0]["status"] = "withdrawn"
        self.write()
        self.assertEqual(k.resolve(sample("resolve"), self.lib)["issues"][0]["code"], "INACTIVE")

    def test_multiple_records_and_units(self):
        second = deepcopy(self.catalog["cards"][0])
        extra = self.lib/"second.md"
        second.update(id="other", file=extra.name)
        self.catalog["cards"].append(second)
        request = sample("resolve")
        request["bindings"]["loadRating"]["cards"].append("other")
        for value, status in [(240, "PASS"), (220, "FAIL")]:
            line = f"capacity = {value} N"
            extra.write_bytes(line.encode("ascii"))
            second["sha256"] = sha256(extra.read_bytes()).hexdigest()
            second["facts"]["capacity"].update(unit="N", value=value, evidence=line)
            self.write()
            result = k.resolve(request, self.lib)
            self.assertEqual(result["status"], status)
            if status == "FAIL":
                self.assertEqual(result["issues"][0]["code"], "CONFLICT")
                self.assertNotIn("loadRating", result["values"])

    def test_unavailable_and_changed_files(self):
        file = self.lib/"synthetic.md"
        file.write_text("replacement", "utf8")
        self.assertEqual(k.resolve(sample("resolve"), self.lib)["issues"][0]["code"], "SOURCE_CHANGED")
        file.unlink()
        result = k.run(sample("run"), self.lib, out=self.out)
        self.assertEqual(result["issues"][0]["code"], "SOURCE_MISSING")
        self.assertFalse((self.out/"machine").exists())
        self.assertEqual(k.verify(self.out, self.lib)["status"], "FAIL")

    def test_evidence_must_match_quantity_and_unit(self):
        row = self.catalog["cards"][0]["facts"]["capacity"]
        for value, unit in [(0.25, "kN"), (0.24, "N"), (-0.24, "kN")]:
            row.update(value=value, unit=unit)
            self.write()
            self.assertEqual(k.resolve(sample("resolve"), self.lib)["issues"][0]["code"], "EVIDENCE_MISMATCH")
        row.update(evidence="0.24 kN")
        self.write()
        self.assertEqual(k.resolve(sample("resolve"), self.lib)["issues"][0]["code"], "EVIDENCE_MISSING")

    def test_transcribed_scientific_notation(self):
        row = self.catalog["cards"][0]
        sample_file = self.lib/"data.txt"
        line = "capacity = 2.40E-01 kN"
        sample_file.write_text(line, "utf8")
        row["facts"]["capacity"]["evidence"] = line
        row.update(file=sample_file.name, basis="transcription", sha256=sha256(sample_file.read_bytes()).hexdigest(),
                   original_sha256=sha256(b"observed").hexdigest())

        def checked():
            self.write()
            return k.resolve(sample("resolve"), self.lib)["citations"]["loadRating"]["records"][0]["original_checked"]

        self.assertFalse(checked())
        row["original_file"] = "original.bin"
        (self.lib/"original.bin").write_bytes(b"observed")
        self.assertTrue(checked())
        (self.lib/"original.bin").write_bytes(b"changed")
        self.assertEqual(k.resolve(sample("resolve"), self.lib)["issues"][0]["code"], "ORIGINAL_CHANGED")

    def test_boundary_and_duplicates(self):
        row = self.catalog["cards"][0]
        for bad in ("../data.txt", "a/b.txt", "a\\b.txt", "CON.txt", "a:b.txt", "a."):
            row["file"] = bad
            self.write()
            with self.assertRaises(ValueError):
                k.resolve(sample("resolve"), self.lib)
        self.catalog["cards"].append(dict(row, id="l"))
        self.write()
        with self.assertRaises(ValueError):
            k.search(sample("search"), self.lib)

    def test_usage_and_signed_margins(self):
        spec = sample("run")
        result = k.run(spec, self.lib, out=self.out)
        self.assertEqual(result["values"]["loadRating"], 240)
        self.assertEqual(result["citations"]["loadRating"]["used_by"], ["node.pick"])
        self.assertEqual(result["machine"]["checks"]["reserve"]["margin"], 240-140*1.5)
        self.assertEqual(machine.verify(self.out/"machine")["status"], "PASS")
        self.assertEqual(k.verify(self.out, self.lib, expect_sha256=result["manifest_sha256"]), dict(result, verified=True))
        self.assertEqual(spec, sample("run"))
        spec["machine"]["requirements"]["design_N"] = 180
        failed = k.run(spec, self.lib)
        self.assertEqual(failed["status"], "FAIL")
        self.assertEqual(failed["issues"][0]["code"], "MACHINE_FAILED")

    def test_existing_input_and_unused_binding(self):
        spec = sample("run")
        spec["machine"]["inputs"]["factor"] = 2
        with self.assertRaises(ValueError):
            k.run(spec, self.lib)
        spec = sample("run")
        spec["bindings"]["unused"] = spec["bindings"]["factor"]
        with self.assertRaises(ValueError):
            k.run(spec, self.lib)

    def test_commercial_binding_and_validity(self):
        spec = sample("engineering")
        report = k.run(spec, self.lib)
        self.assertEqual(report["machine"]["nodes"]["pick"]["selected"]["quote"],
                         dict(amount=75, currency="CNY", source="Q"))
        for date, issue in [("2025-12-31", "NOT_YET_VALID"), ("2027-01-01", "EXPIRED")]:
            failed = k.run(dict(spec, as_of=date), self.lib)
            self.assertIn(dict(binding="unitOffer", id="Q", code=issue), failed["issues"])
            self.assertNotIn("machine", failed)
        self.catalog["cards"][-1]["currency"] = "HRC"
        self.write()
        with self.assertRaises(ValueError):
            k.run(spec, self.lib)

    def test_offer_identity_and_amount_cannot_be_replaced(self):
        spec = sample("engineering")
        candidates = spec["machine"]["nodes"]["pick"]["args"]["candidates"]
        del spec["bindings"]["unitOffer"]["quote"]
        raw = dict(amount="$inputs.unitOffer", currency="CNY", source="Q")
        candidates[0]["quote"] = raw
        self.assertEqual(k.run(spec, self.lib)["status"], "PASS")
        for patch in (dict(amount="=$inputs.unitOffer/1000"), dict(amount=1),
                      dict(currency="USD"), dict(source="X")):
            candidates[0]["quote"] = dict(raw, **patch)
            with self.assertRaises(ValueError):
                k.run(spec, self.lib)
        candidates[0]["quote"] = raw
        candidates.append(dict(candidates[0], id="other", quote=dict(raw, amount="=$inputs.unitOffer/1000")))
        with self.assertRaises(ValueError):
            k.run(spec, self.lib)
        self.catalog["cards"][-1]["id"] = "other"
        self.write()
        spec["bindings"]["unitOffer"]["cards"] = ["other"]
        self.assertEqual(k.run(spec, self.lib)["issues"][0]["code"], "EVIDENCE_MISMATCH")

    def test_course_ignores_pricing_before_resolution(self):
        before = k.run(sample("run"), self.lib, out=self.out)
        self.catalog["cards"][-1]["facts"]["fixture"]["value"] = -2
        self.write()
        (self.lib/"offer.md").unlink()
        self.assertEqual(k.run(sample("run"), self.lib), before)
        self.assertEqual(k.verify(self.out, self.lib)["status"], "PASS")
        for p in self.out.rglob("*"):
            if p.is_file():
                for word in (b"offer", b"quote", b"CNY", b"price"):
                    self.assertNotIn(word, p.read_bytes())

    def test_prior_case_never_becomes_a_hard_limit(self):
        self.catalog["cards"][0]["kind"] = "experience"
        self.write()
        self.assertEqual(k.run(sample("run"), self.lib)["issues"][0]["code"], "USE_EXPERIENCE_REPLAY")

    def test_replay_detects_changes(self):
        k.run(sample("engineering"), self.lib, out=self.out)
        with self.assertRaises(ValueError):
            k.verify(self.out, self.lib, expect_sha256="0"*64)
        with self.assertRaises(FileExistsError):
            k.run(sample("engineering"), self.lib, out=self.out)
        for p in self.out.rglob("*"):
            if p.is_file():
                original = p.read_bytes()
                p.write_bytes(original+b" ")
                with self.subTest(path=p), self.assertRaises(ValueError):
                    k.verify(self.out, self.lib)
                p.write_bytes(original)
        self.catalog["cards"][0]["edition"] = "B"
        self.write()
        with self.assertRaises(ValueError):
            k.verify(self.out, self.lib)

    def test_cli_and_malformed_machine(self):
        self.assertIn("standard", cli("tools")["kinds"])
        result = cli("run", DATA/"run.json", "--library", self.lib, "--out", self.out)
        self.assertTrue(cli("verify", self.out, "--library", self.lib, "--expect-sha256",
                            result["manifest_sha256"])["verified"])
        for key in ("checks", "inputs", "nodes"):
            req = sample("run")
            req["machine"][key] = []
            self.assertEqual(cli("run", "-", "--library", self.lib, data=json.dumps(req).encode(),
                                 code=2)["status"], "ERROR")


if __name__ == "__main__":
    unittest.main()
