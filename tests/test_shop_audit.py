"""Public synthetic cases for the native drawing reviewer. No host or capture required."""
from copy import deepcopy
import json
from pathlib import Path, PureWindowsPath
import runpy
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from mechrunbook.manufacture import build, export

ROOT = Path(__file__).resolve().parents[1]
SW = ROOT/"examples/sw"
runner = runpy.run_path(str(SW/"advanced/run.py"))
review = runpy.run_path(str(SW/"manufacture/audit.py"))
SPEC = json.loads((ROOT/"examples/manufacture/welded.json").read_bytes())
DESIGN = build(SPEC)
FOLDER = PureWindowsPath("C:/fixture/lab/models")


def synthetic_bill():
    rows, balloons, occurrences = [], [], []
    for item in DESIGN["bom"]:
        key, code, qty = str(item["item"]), item["part"], item["qty"]
        names = [code+"-"+str(i+1) for i in range(qty)]
        rows.append(dict(part=code, count=qty, instances=names, number=key, cells=[key,code,"S235JR",str(qty)]))
        balloons.append(dict(number=key, target=str(FOLDER/(code+".SLDPRT")), instance=names[0], text=key,
                             position=[.1*int(key),.22,0], linked=True, table="items"))
    for i,(x,z) in enumerate(((0,0),(.046,.012),(.186,.012))):
        row = rows[int(i>0)]
        name = row["part"]+".SLDPRT"
        part = dict(file=name, material="S235JR", faces=6, volume_mm3=25600 if i else 230400,
                    centroid_mm=[4,40,20] if i else [120,40,6])
        occurrences.append(dict(instance=row["instances"][max(i-1,0)], file=name, part=part,
                                pose=[1,0,0,0,1,0,0,0,1,x,0,z,1,0,0,0]))
    return dict(rows=rows, balloons=balloons, instances=occurrences)


class ShopReview(unittest.TestCase):
    def test_repeat_formats_and_reuse_order(self):
        rib, base, top = (review[k] for k in ("RIB","BASE","TOP"))
        data = {top:synthetic_bill()["instances"], "sha256":{rib:"a"*64}}
        check = review["check_placement"]
        def put(file,x,z):
            return dict(stage="insert",details=dict(file=file,x=x,y=0,z=z,ground=True))
        first = [put(base,0,0), put(rib,46,12)]
        old = dict(stage="axis_repeat", details={k:data[top][-1][k] for k in ("file","instance","pose")})
        reuse = dict(stage="reuse_component",details=dict(file=rib,sha256="a"*64,instances=1))
        last = put(rib,186,12)
        self.assertEqual(check(first+[old],data), "axis_repeat")
        self.assertEqual(check(first+[reuse,last],data), "reuse_component insert")
        for suffix in ([], [last], [old,reuse,last], [reuse], [last,reuse], [reuse,reuse,last],
                       [reuse,put(rib,46,12)], [reuse,put(base,186,12)]):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                check(first+suffix,data)
        for change in ({"sha256":"b"*64}, {"instances":True}, {"instances":2}, {"file":base}):
            bad = deepcopy(reuse)
            bad["details"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(first+[bad,last],data)

    def test_fixture_rejects_external_inputs(self):
        args = runner["axis_args"]
        opts = dict(controlled_local=True, axis="manufacture")
        self.assertEqual(args(SimpleNamespace(**opts)), (["--axis","manufacture"],{}))
        for k in ("source","lead_mm","intake","manifest","change_set","expect_sha256","drawings_from"):
            with self.subTest(key=k), self.assertRaises(ValueError):
                args(SimpleNamespace(**opts, **{k:"other"}))
        with self.assertRaises(ValueError):
            args(SimpleNamespace(controlled_local=False, axis="manufacture"))

    def test_instances_balloons_and_columns(self):
        def check(b):
            review["check_bill"](b,DESIGN,FOLDER,"items",[202,201,0,203])
        original = synthetic_bill()
        check(original)
        for key, problem in (("rows",dict(count=1)), ("rows",dict(instances=["second"])),
                             ("rows",dict(cells=["2","MR-240-02","S235JR","1"])),
                             ("balloons",dict(instance="MR-240-01-1")), ("balloons",dict(text="1")),
                             ("balloons",dict(table="old")), ("balloons",dict(linked=False)),
                             ("balloons",dict(target=str(FOLDER/"MR-240-01.SLDPRT"))),
                             ("instances",dict(instance="MR-240-02-1"))):
            b = deepcopy(original)
            b[key][-1].update(problem)
            with self.subTest(field=key, change=problem), self.assertRaises(ValueError):
                check(b)
        b = deepcopy(original)
        b["instances"][2]["pose"][9] = .046
        with self.assertRaisesRegex(ValueError,"pose"):
            check(b)
        b = deepcopy(original)
        b["instances"][1]["part"]["volume_mm3"] += 1
        with self.assertRaisesRegex(ValueError,"volume"):
            check(b)

    def test_sheet_dimensions_notes_and_model_links(self):
        path = str(FOLDER/review["BASE"])
        views = [dict(orientation=n, name=str(n), visible=True, stale=False, model=path, reference=path, scale=1,
                      box=[.02+.1*n,.1,.1+.1*n,.2]) for n in (1,3)]
        notes = ["MR-240-01","底板加工图","S235JR","1:1","MR-240-01    /    底板加工图    ·    A",
                 "第一角法    /    mm    /    S235JR","仅供设计评审，禁止据此加工。",
                 "成品长度范围    239.9 至 240.2 mm","底板下表面（-Z）    焊后加工    Ra ≤ 1.6 μm"]
        dims = [dict(view=v, attachments=1, dangling=False, overridden=False, type=t, mm=w,
                     lower_mm=lo, upper_mm=hi, position=[.19,.18,0])
                for v,t,w,lo,hi in (("3",0,12,0,0),("1",0,80,0,0),("1",2,240,-.1,.2))]
        sheet = dict(views=views, dimensions=dims, notes=notes)
        check = review["check_sheet"]
        check(sheet,0,FOLDER)
        for key, change in (("views",dict(stale=True)), ("views",dict(reference=str(FOLDER/"other.SLDPRT"))),
                            ("dimensions",dict(upper_mm=.1)), ("dimensions",dict(attachments=0)),
                            ("dimensions",dict(overridden=True)), ("dimensions",dict(dangling=True))):
            bad = deepcopy(sheet)
            bad[key][-1].update(change)
            with self.subTest(key=key,change=change), self.assertRaises(ValueError):
                check(bad,0,FOLDER)
        notes.pop()
        with self.assertRaisesRegex(ValueError,"note"):
            check(sheet,0,FOLDER)

    def test_inventory_and_truncated_pdf(self):
        with TemporaryDirectory() as d:
            root = Path(d).resolve()
            check = review["Session"].output
            for i,name in enumerate(sorted(review["FILES"])):
                payload = bytes([i])*5000
                if name.endswith(".pdf"):
                    payload = b"%PDF-1.4\n"+payload+b"\n%%EOF"
                (root/name).write_bytes(payload)
            self.assertEqual(set(check("manufacture",root)), review["FILES"])
            with self.assertRaises(ValueError):
                check("draw",root)
            (root/"extra").touch()
            with self.assertRaises(ValueError):
                check("manufacture",root)
            (root/"extra").unlink()
            (root/review["PDFS"][0]).write_bytes(b"%PDF-"+b"x"*5000)
            with self.assertRaisesRegex(ValueError,"PDF"):
                check("manufacture",root)

    def test_wrong_design_and_abnormal_exit(self):
        with TemporaryDirectory() as d:
            root = Path(d).resolve()
            lab, drawings = root/"lab",root/"drawings"
            lab.mkdir()
            drawings.mkdir()
            for name,data in export(dict(SPEC,revision="B")).items():
                (drawings/name).write_bytes(data)
            with self.assertRaisesRegex(ValueError,"fixture"):
                review["audit"](root,drawings)
            for name,data in export(SPEC).items():
                (drawings/name).write_bytes(data)
            for code,hexcode in ((-1073740940,"0xC0000374"),(-1073741819,"0xC0000005")):
                for filename in ("supervisor.json","worker.json"):
                    (lab/filename).write_text(json.dumps(dict(sw_exit_code=code,sw_exit_hex=hexcode)),encoding="ascii")
                with self.assertRaisesRegex(ValueError,"abnormal exit"):
                    review["audit"](root,drawings)
                with self.assertRaises((ValueError,FileNotFoundError)):
                    review["audit"](root,drawings,True)
            self.assertFalse((root/"checked.json").exists())


if __name__ == "__main__":
    unittest.main()
