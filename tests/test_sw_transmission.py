"""Synthetic geometry and receipts only. No CAD binaries, processes or user data."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mechrunbook.sw import (mate_add, mate_diagnose, mate_edit, mate_list, mate_patch,
                            mate_prepare, mate_resolve, mate_validate)
from mechrunbook.sw.mate_edit import validate_edit
from mechrunbook.sw.mate_evidence import _mates
from mechrunbook.sw.mate_host import _job
from mechrunbook.sw.mates import _plate_edges, _plate_faces


def load(name):
    return json.loads((Path(__file__).resolve().parents[1]/"examples/sw/mates"/(name+".json")).read_bytes())


def rack():
    spec = load("guide")
    spec["parts"][0]["plate"]["holes"] = [dict(x_mm=32,y_mm=30,diameter_mm=4)]
    spec["parts"].append(dict(file="Pinion.SLDPRT",plate=dict(profile="disk",width_mm=18,height_mm=18,
                            thickness_mm=8,holes=[dict(x_mm=9,y_mm=9,diameter_mm=4)])))
    spec["instances"].append(dict(spec["instances"][1], id="Pinion",file="Pinion.SLDPRT",origin_mm=[23,21,5]))
    axis = dict(instance="Pinion",surface="cylinder",point_mm=[9,9,0],direction=[0,0,1],radius_mm=2)
    seat = spec["mates"][0]
    spec["mates"].extend([
        dict(id="Bearing",kind="concentric",alignment="aligned",
             a=dict(axis,instance="Bed",point_mm=[32,30,0]),b=deepcopy(axis)),
        dict(seat,id="Stop",b=dict(seat["b"],instance="Pinion")),
        dict(id="Drive",kind="rack_pinion",pitch_diameter_mm=20,reverse=0,
             a=dict(instance="Shoe",surface="line",point_mm=[0,20,0],direction=[1,0,0],length_mm=24),b=axis)])
    intent = dict(schema=1,base="Bed",rigid_pairs=[],
                  inputs=[dict(instance="Pinion",kind="rotation",point_mm=[32,30,0],axis=[0,0,1])],
                  followers=[dict(instance="Shoe",kind="translation",axis=[1,0,0],gains=[10])])
    return spec,intent


def locked():
    spec = load("laminated")
    spec["mates"].pop()  # replace the parallel index with a deliberate concentric lock
    spec["mates"][2]["kind"] = "concentric_locked"
    return spec, load("diagnostics/laminated")


def catalog(spec):
    shapes = {p["file"]:p["plate"] for p in spec["parts"]}
    rows = []
    for item in spec["instances"]:
        name, file = item["id"],item["file"]
        for gen in (_plate_faces,_plate_edges):
            for row in gen(name,shapes[file]):
                rows.append(dict(row,file=file,key="synthetic"+str(len(rows))))
    return dict(schema=1,job_sha256="1"*64,faces=rows)


def evidence(spec):
    refs = {r["id"]:r for r in mate_resolve(spec,catalog(spec))["bindings"]}
    rows = []
    for s in spec["mates"]:
        r = refs[s["id"]]
        row = dict(Id=s["id"],Kind=s["kind"],First=s["a"]["instance"],Second=s["b"]["instance"],
                   KeyA=r["a"]["key"],KeyB=r["b"]["key"],Locked=s["kind"]=="concentric_locked",
                   Alignment=int(s.get("alignment")=="opposed"))
        if "distance_mm" in s:
            row.update(Distance=s["distance_mm"],Flip=bool(s["flip"]),Min=s.get("min_mm"),Max=s.get("max_mm"))
        if "pitch_diameter_mm" in s:
            row.update(Reverse=bool(s["reverse"]),PitchDiameter=s["pitch_diameter_mm"])
        rows.append(row)
    return dict(mates=rows),refs


class Transmission(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_unoriented_finite_edges_and_legacy_catalog(self):
        spec,_ = rack()
        box,disk = (spec["parts"][i]["plate"] for i in (1,2))
        edges = list(_plate_edges("Shoe",box))
        self.assertEqual(len(edges),12)
        self.assertEqual(len({(tuple(e["point_mm"]),tuple(e["direction"])) for e in edges}),12)
        self.assertEqual(list(_plate_edges("Pinion",disk)),[])
        self.assertEqual(len(list(_plate_faces("Shoe",box))),6)
        self.assertEqual(mate_resolve(load("rocker"),load("catalog"))["status"],"RESOLVED")
        cat = catalog(spec)
        first = mate_resolve(spec,cat)
        key = first["bindings"][-1]["a"]["key"]
        edge = next(e for e in cat["faces"] if e["key"]==key)
        edge.update(point_mm=[24,20,0],direction=[-1,0,0])
        self.assertEqual(mate_resolve(spec,cat),first)
        for bad in (dict(length_mm=24.01),dict(point_mm=[23,20,0]),dict(point_mm=[24,21,0]),
                    dict(direction=[1,0,0]),dict(direction=[-2,0,0]),dict(area_mm2=10),
                    dict(file="Bed.SLDPRT"),dict(length_mm=0)):
            changed = deepcopy(cat)
            next(e for e in changed["faces"] if e["key"]==key).update(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                mate_resolve(spec,changed)
        cat["faces"].append(dict(edge,key="twin"))
        with self.assertRaisesRegex(ValueError,"2 catalog matches"):
            mate_resolve(spec,cat)

    def test_nominal_signed_gain_and_assembly_axes(self):
        spec,intent = rack()
        for reverse,diameter,expected in ((0,20,10),(1,20,-10),(0,15,7.5)):
            spec["mates"][-1].update(reverse=reverse,pitch_diameter_mm=diameter)
            check = mate_diagnose(spec,intent)
            self.assertEqual(check["instantaneous_dof"],1)
            self.assertEqual(check["constraint_rank"],11)
            self.assertAlmostEqual(check["responses"][1]["gains"][0],expected,places=10)
            self.assertFalse(check["native_direction_verified"] or check["motion_verified"])
            expected_codes = [] if expected==10 else ["wrong_direction" if expected<0 else "wrong_ratio"]
            self.assertEqual([i["code"] for i in check["issues"]],expected_codes)
        # Turn all parts and the independent motion intent through 90 degrees,
        # then shift the entire assembly away from the world origin.
        spec,intent = rack()
        for item in spec["instances"]:
            x,y,z = item["origin_mm"]
            item.update(rotation=[0,1,0,-1,0,0,0,0,1],origin_mm=[100-y,x-17,z])
        intent["inputs"][0]["point_mm"] = [70,15,0]
        intent["followers"][0]["axis"] = [0,1,0]
        self.assertEqual(mate_diagnose(spec,intent)["status"],"OK")
        mate_list(spec)
        spec["mates"][-1]["a"].update(point_mm=[24,20,0],direction=[-1,0,0])
        self.assertEqual(mate_diagnose(spec,intent)["responses"][1]["gains"],[-10])

    def test_support_and_grounding(self):
        spec,intent = rack()
        for omit in ({"Stop"},{"Side"},{"Bearing"},{"Seat","Side","Travel"}):
            bad = dict(spec,mates=[m for m in spec["mates"] if m["id"] not in omit])
            with self.subTest(omit=omit),self.assertRaisesRegex(ValueError,"unsupported_rack_motion|disconnected"):
                mate_prepare(bad,self.root/"invalid")
            codes = {i["code"] for i in mate_diagnose(bad,intent)["issues"]}
            self.assertIn("unsupported_rack_motion",codes)
            if "Travel" in omit:
                self.assertIn("disconnected",codes)
        self.assertFalse((self.root/"invalid").exists())
        # Ground cannot act as either side of a transmission.
        for base in ("Shoe","Pinion"):
            with self.assertRaisesRegex(ValueError,"moving"):
                mate_list(dict(spec,base=base))
        for bad in (dict(direction=[0,0,1],length_mm=8),dict(direction=[0,1,0],length_mm=20,point_mm=[0,0,0])):
            changed = deepcopy(spec)
            changed["mates"][-1]["a"].update(bad)
            with self.assertRaisesRegex(ValueError,"perpendicular|unsupported_rack_motion"):
                mate_list(changed)
        spec["mates"][-3]["kind"]="concentric_locked"
        with self.assertRaisesRegex(ValueError,"unsupported_rack_motion"):
            mate_list(spec)

    def test_parameters_and_composition(self):
        spec,_ = rack()
        drive = spec["mates"][-1]
        discovery = dict(spec,operation="discover",mates=[])
        draft = mate_add(discovery,drive)
        self.assertEqual(draft["disconnected"],["Pinion","Shoe"])
        self.assertEqual(mate_resolve(discovery,catalog(spec),candidate=drive)["status"],"RESOLVED")
        for s in spec["mates"][:-1]:
            draft = mate_add(draft["request"],s)
        mate_list(draft["request"])
        for bad in (dict(a=drive["b"],b=drive["a"]),dict(alignment="aligned"),
                    dict(a=dict(drive["a"],radius_mm=1)),dict(a=dict(drive["a"],length_mm=.01)),
                    dict(reverse=True),dict(reverse=-1),dict(reverse=1.0),
                    *(dict(pitch_diameter_mm=v) for v in (0,-1,10000.01,True,float("inf"),5e-324))):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                mate_add(discovery,dict(drive,**bad))
        mate_list(dict(spec,mates=spec["mates"][:-1]+[dict(drive,pitch_diameter_mm=10000)]))
        second = dict(drive,id="Other",a=dict(drive["a"],point_mm=[0,0,0]))
        with self.assertRaisesRegex(ValueError,"redundant_transmission"):
            mate_list(dict(spec,mates=spec["mates"]+[second]))

    def test_explicit_rotation_lock_and_edit(self):
        spec,intent = locked()
        report = mate_diagnose(spec,intent)
        self.assertEqual((report["status"],report["instantaneous_dof"]),("OK",1))
        self.assertEqual(report["mate_ranks"][2]["added_rank"],5)
        unlocked = dict(spec["mates"][2],kind="concentric")
        patch_spec = dict(schema=1,replace=[unlocked],remove=[],add=[])
        result = mate_patch(spec,patch_spec)
        self.assertEqual(result["rotation_locks"],dict(before=["Doubler_axis"],after=[]))
        self.assertEqual(mate_diagnose(result["request"],intent)["instantaneous_dof"],2)
        self.assertEqual(spec["mates"][2]["kind"],"concentric_locked")
        with self.assertRaisesRegex(ValueError,"duplicate mate"):
            mate_add(spec,dict(unlocked,id="Duplicate"))
        with self.assertRaises(ValueError):
            mate_add(dict(spec,operation="discover",mates=[]),dict(unlocked,locked=True))
        model = self.root/"model"
        model.mkdir()
        for file in ("LaminatedLever.SLDASM","LongBar.SLDPRT","ShortBar.SLDPRT"):
            (model/file).write_bytes(b"Synthetic placeholder")
        names = dict(Base="LongBar-1",Input="ShortBar-1",Doubler="ShortBar-2")
        staged = mate_edit(spec,model,names,patch_spec,self.root/"edit")
        _,job,_ = _job(staged["artifact"])
        before,after = validate_edit(job)
        self.assertEqual(before["mates"],spec["mates"])
        self.assertEqual(after["mates"],result["request"]["mates"])
        self.assertEqual(staged["rotation_locks"],result["rotation_locks"])

    def test_duplicate_axis_with_separate_lock_can_add_rank_but_must_fail(self):
        spec,intent = locked()
        joint = spec["mates"][2]
        extra = dict(joint,kind="concentric",id="Unlatched",a=joint["b"],b=joint["a"])
        spec["mates"].insert(2,extra)
        with self.assertRaisesRegex(ValueError,"duplicate mate"):
            mate_list(spec)
        report = mate_diagnose(spec,intent)
        self.assertEqual(report["instantaneous_dof"],1)
        self.assertEqual(report["status"],"FAIL")
        self.assertIn("redundant_concentric",{i["code"] for i in report["issues"]})

    def test_receipt_checks(self):
        for generate,index,changes in (
            (locked,2,[dict(Locked=False),dict(Locked=1),dict(Kind="concentric")]),
            (locked,0,[dict(Locked=True),dict(Kind="concentric_locked",Locked=True)]),
            (rack,-1,[dict(PitchDiameter=19),dict(PitchDiameter=None),dict(PitchDiameter=float("nan")),
                      dict(Reverse=True),dict(Reverse=0),dict(KeyA="different"),dict(KeyB="different"),dict(Locked=True)])):
            spec,_ = generate()
            record,refs = evidence(spec)
            _mates(record,spec,refs)
            for change in changes:
                bad = deepcopy(record)
                bad["mates"][index].update(change)
                with self.subTest(change=change),self.assertRaises(ValueError):
                    _mates(bad,spec,refs)
            row = record["mates"][index]
            row.update(First=row["Second"],Second=row["First"],KeyA=row["KeyB"],KeyB=row["KeyA"])
            if generate is rack:
                with self.assertRaises(ValueError):
                    _mates(record,spec,refs)
            else:
                _mates(record,spec,refs)

    def test_staged_mobility_crosscheck_without_starting_a_host(self):
        spec,_ = rack()
        staged = mate_prepare(spec,self.root/"stage")
        receipt = dict(status="VALIDATED", tool="sw.mate-check", operation="assemble",
                       job_sha256=staged["job_sha256"],instances=3,mates=len(spec["mates"]),
                       cad_started=False,cad_verified=False,client_drag_verified=False,
                       engineering_release=False,generated=3,imports=0,instantaneous_dof=1,offline_checks=None)
        with patch("mechrunbook.sw.mate_host._invoke",return_value=(0,receipt)):
            result = mate_validate(staged["artifact"],"unused")
            self.assertFalse(result["native_direction_verified"])
            receipt["instantaneous_dof"]=2
            with self.assertRaisesRegex(ValueError,"transmission mobility"):
                mate_validate(staged["artifact"],"unused")
