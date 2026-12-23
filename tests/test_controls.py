"""Portable preflight and diagnostics tests. Never start Adams or MATLAB."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

from mechrunbook import adams

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/adams/controls"


class ControlsTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name)
        self.config = self.path / "config.json"
        self.data = json.loads((EXAMPLE / "config.json").read_bytes())
        self.config.write_bytes((EXAMPLE / "config.json").read_bytes())
        self.deck = self.path / "cart_axis.adm"
        self.raw = (EXAMPLE / "cart_axis.adm.in").read_text(encoding="utf8")
        self.deck.write_text(self.raw, encoding="utf8")
        self.log = self.path / "cart_axis.msg"

    def check(self, **extra):
        return adams.controls_check(self.deck, self.config, **extra)

    def test_example(self):
        x = self.check()
        self.assertEqual((x["status"], x["solver"]), ("PREPARED", "NOT_RUN"))
        self.assertEqual((x["pin"], x["pout"], x["declared_output_list"]), (17, 0, 23))
        self.assertEqual(x["expected_samples"], 51)
        self.assertFalse(x["cosimulation_verified"])
        self.assertIn("controls-check", adams.tools()["tools"])

    def test_explicit_pout_and_quotes(self):
        self.config.write_text(json.dumps(dict(self.data, pout=23)))
        self.deck.write_text(self.raw.replace("'Drive'", '"Drive"'))
        self.assertEqual(self.check()["pout"], 23)

    def test_bad_configs(self):
        for key, value in [("model","other"), ("pin",0), ("pin",31), ("pin",True),
                           ("pout",1), ("steps",3.5), ("step_s",False), ("step_s",0),
                           ("inputs",[]), ("outputs",self.data["outputs"][::-1]),
                           ("inputs",[dict(name="Drive", id=42)]),
                           ("outputs",[dict(name="drive", id=100)]), ("extra",None)]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.config.write_text(json.dumps({**self.data, key:value}))
                self.check()

    def test_duplicate_json(self):
        self.config.write_text('{"pin":2,'+json.dumps(self.data)[1:])
        with self.assertRaises(ValueError):
            self.check()

    def test_bad_decks(self):
        for a,b in [("'Drive'", "'Unknown'"), ("! adams_view_name='Drive'", ""),
                    ("PINPUT/17","PINPUT/0"), ("VARIABLES=42,43","VARIABLES=43,42"),
                    ("PINPUT/17","END\nPINPUT/17"), ("VARIABLES=31","VARIABLES=31,"),
                    ("PINPUT/17","PINPUT/17, VARIABLES=31\nPINPUT/17"),
                    ("PINPUT/17","POUTPUT/24, VARIABLES=42,43\nPINPUT/17"),
                    ("VARIABLE/31","VARIABLE/31, FUNCTION=0\nVARIABLE/31")]:
            with self.subTest(a=a,b=b), self.assertRaises(ValueError):
                self.deck.write_text(self.raw.replace(a,b))
                self.check()

    def test_msg_code_and_cli(self):
        for text,code,status in [("---- START: ERROR ----\nPINPUT/0\nFinished -----",1,"FAIL"),
                                 ("PINPUT / 0\nFinished -----",1,"FAIL"),
                                 ("Fatal: solver\nFinished -----",1,"FAIL"),
                                 ("---- START: WARNING ----",3,"UNVERIFIED"),
                                 ("---- START: WARNING ----\nFinished -----",0,"OK")]:
            with self.subTest(status=status):
                self.log.write_text(text + "\n", encoding="utf8")
                run = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "adams",
                                      "controls-check", self.deck, self.config, "--msg", self.log],
                                     capture_output=True, cwd=ROOT, timeout=20)
                self.assertEqual(run.returncode, code, run.stdout)
                result = json.loads(run.stdout)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["messages"]["warnings"], int("WARNING" in text))
                self.assertFalse(result["cosimulation_verified"])

    def test_diagnostic_prefixes(self):
        for msg in ("---- START: ERROR ----", "FATAL: invalid", "12:34 ---- START: ERROR ----",
                    "[0.000] ERROR: input failure"):
            self.log.write_bytes(("\ufeff" + msg + "\rFinished -----\r").encode())
            result = self.check(msg=self.log)
            self.assertEqual(result["status"], "FAIL")
            self.assertEqual(result["messages"]["first_error_line"], 1)

    def test_incomplete_deck(self):
        self.deck.write_text(self.raw.replace("END", ""))
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_or_invalid_log(self):
        with self.assertRaises(ValueError):
            self.check(msg=self.config)
        for bad in (b"", b"\x00Finished -----"):
            self.log.write_bytes(bad)
            with self.assertRaises(ValueError):
                self.check(msg=self.log)
