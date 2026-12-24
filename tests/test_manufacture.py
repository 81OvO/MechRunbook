"""Recompute the plate geometry, count parts and exercise the fixed-point limits."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import unittest

from mechrunbook.manufacture import build


class Manufacture(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads((Path(__file__).resolve().parents[1]/"examples/manufacture/welded.json").read_bytes())

    def test_instance_to_bom_and_weld_coordinates(self):
        spec = deepcopy(self.spec)
        r = build(spec)
        self.assertEqual(spec, self.spec)
        self.assertEqual(r["sheets"], {"base.svg":"MR-240-01", "rib.svg":"MR-240-02", "assembly.svg":"MR-240-00"})
        self.assertEqual([i["id"] for i in r["instances"]], ["B1","R1","R2"])
        self.assertEqual([i["item"] for i in r["instances"]], [1,2,2])
        self.assertEqual([i["part"] for i in r["instances"]], ["MR-240-01","MR-240-02","MR-240-02"])
        self.assertEqual([i["x_mm"] for i in r["instances"]], [0,46,186])
        self.assertEqual([i["z_mm"] for i in r["instances"]], [0,12,12])
        self.assertEqual([b["qty"] for b in r["bom"]], [1,2])
        self.assertEqual([b["material"] for b in r["bom"]], ["S235JR"]*2)
        self.assertEqual([b["revision"] for b in r["bom"]], ["A"]*2)
        self.assertEqual(sum(b["x_mm"]*b["y_mm"]*b["z_mm"]*b["qty"] for b in r["bom"]), 281600)
        self.assertEqual([w["id"] for w in r["welds"]], ["W1","W2","W3","W4"])
        self.assertEqual([w["x_mm"] for w in r["welds"]], [46,54,186,194])
        self.assertEqual([w["side"] for w in r["welds"]], ["-X","+X"]*2)
        self.assertEqual([w["rib"] for w in r["welds"]], ["R1","R1","R2","R2"])
        self.assertEqual([w["leg_mm"] for w in r["welds"]], [4]*4)
        self.assertEqual(sum(w["length_mm"] for w in r["welds"]), r["weld_total_mm"])
        self.assertEqual(r["weld_total_mm"], 320)

    def test_changed_dimensions_and_revision(self):
        new = dict(self.spec, drawing="BEAM", revision="B", material="A36", length_mm=300.1, width_mm=60.001,
                   thickness_mm=10, lower_mm=-0.121, upper_mm=0, ra_um=0.8,
                   ribs=dict(offset_mm=40, thickness_mm=5.003, height_mm=33, leg_mm=3))
        r = build(new)
        self.assertEqual(r["assembly"], "BEAM-00")
        self.assertEqual([b["revision"] for b in r["bom"]], ["B"]*2)
        self.assertEqual([b["material"] for b in r["bom"]], ["A36"]*2)
        self.assertEqual(r["length_min_mm"], 299.979)
        self.assertEqual(r["length_max_mm"], 300.1)
        self.assertEqual([row["maximum"] for row in r["inspection"]], [300.1, 0.8])
        self.assertEqual([row["unit"] for row in r["inspection"]], ["mm", "um"])
        self.assertEqual([w["x_mm"] for w in r["welds"]], [37.4985,42.5015,257.5985,262.6015])
        self.assertEqual([w["z_mm"] for w in r["welds"]], [10]*4)
        self.assertEqual(r["weld_total_mm"], 240.004)

    def test_single_part_no_welding(self):
        r = build(dict(self.spec, ribs=None, lower_mm=0, upper_mm=0.025))
        self.assertEqual(len(r["instances"]), 1)
        self.assertEqual([b["qty"] for b in r["bom"]], [1])
        self.assertEqual(r["welds"], [])
        self.assertIsNone(r["assembly"])
        self.assertIsNone(r["weld_type"])
        self.assertEqual(r["sheets"], {"base.svg":"MR-240-01"})
        self.assertEqual(r["length_min_mm"], 240)
        self.assertEqual(r["length_max_mm"], 240.025)

    def test_closed_request(self):
        for key in self.spec:
            bad = dict(self.spec)
            del bad[key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                build(bad)
        for change in (dict(extra=1), dict(schema=1.0), dict(schema=True), dict(ra_um="1.6"), dict(ra_um=False),
                       dict(drawing="A"*13), dict(revision="A\n"), dict(material="=malformed"),
                       dict(material="x</text>"), dict(drawing="../path"), dict(ribs=False), dict(ribs={}),
                       dict(ribs=dict(self.spec["ribs"], count=1)), dict(ribs=dict(self.spec["ribs"], leg_mm=True))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                build(dict(self.spec, **change))

    def test_units_precision_and_range(self):
        for key, low, high in (("length_mm",30,3000), ("width_mm",5,1000), ("thickness_mm",1,200),
                               ("ra_um",0.05,50), ("lower_mm",-5,0), ("upper_mm",0,5)):
            for v in (low,high):
                self.assertEqual(build(dict(self.spec, ribs=None, **{key:v}))["status"], "OK")
            for v in (low-0.001, high+0.001, float("nan"), float("inf"), Decimal(str(high))-Decimal("0.0001")):
                with self.subTest(field=key,value=v), self.assertRaises(ValueError):
                    build(dict(self.spec, ribs=None, **{key:v}))
        with self.assertRaisesRegex(ValueError,"positive span"):
            build(dict(self.spec, lower_mm=0, upper_mm=0))

    def test_weld_footprint_at_shortest_length(self):
        # At Lmin=239.9 the inside toes meet when center offset reaches 111.95.
        for off in (8.001,111.949):
            self.assertEqual(build(dict(self.spec, ribs=dict(self.spec["ribs"],offset_mm=off)))["status"], "OK")
        for change in (dict(offset_mm=8), dict(offset_mm=111.95), dict(offset_mm=112), dict(offset_mm=130),
                       dict(leg_mm=8.001), dict(leg_mm=7,height_mm=6), dict(height_mm=0), dict(leg_mm=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                build(dict(self.spec, ribs=dict(self.spec["ribs"],**change)))
        with self.assertRaisesRegex(ValueError, "weld leg"):
            build(dict(self.spec, thickness_mm=3.999))


if __name__ == "__main__":
    unittest.main()
