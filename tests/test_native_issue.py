"""Offline five-bar delivery component checks. No host, COM, or session receipts."""
from copy import deepcopy
from math import inf, nextafter, pi
from pathlib import Path, PureWindowsPath
import runpy
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parents[1]/"examples/sw/fivebar"
audit = runpy.run_path(str(HERE/"issue.py"))
fixture = runpy.run_path(str(HERE/"test_kinematics.py"))
project = audit["p"]


class Issue(unittest.TestCase):
    def test_reopened_volume_roundoff_only(self):
        same = audit["same_depth"]
        v = 6504.26
        row = dict(phase="reopened", file=audit["link"], feature="MR_Arm", id=83,
                   dimension="D1@MR_Arm", depth_mm=6, span_mm=[114,14,6], volume_mm3=v)
        self.assertTrue(same(row, dict(row, volume_mm3=nextafter(v, inf))))
        for key, value in (("volume_mm3",v+2e-8), ("volume_mm3",v-1e-5),
                           ("phase","restored"), ("file","Other.SLDPRT"), ("feature","MR_Arm2"),
                           ("id",84), ("id",83.0), ("dimension","D2@MR_Arm"),
                           ("depth_mm",6.00000001), ("span_mm",[114,14,6.00000001])):
            with self.subTest(field=key, value=value):
                self.assertFalse(same(row, {**row, key:value}))
        with self.assertRaises(ValueError):
            same(row, dict(row, volume_mm3=inf))

    def test_mode_and_seal(self):
        opts = SimpleNamespace(axis="five-issue", controlled_local=True, source=None, intake=None,
                               change_set=None, manifest=None, expect_sha256=None, lead_mm=None, drawings_from=None)
        self.assertEqual(project["approval"](opts), (["--axis","five-issue"], {}))
        hashes = {n:"a"*64 for n in project["FULL"]}
        project["check_output"]("five-issue", hashes, {})
        project["check_output"]("five-reopen", hashes, hashes)
        self.assertNotEqual(project["encoded"]("five-reopen", hashes), project["encoded"]("five-verify", hashes))
        opts.axis = "five-reopen"
        with self.assertRaises(ValueError):
            project["approval"](opts)
        for name in hashes:
            with self.subTest(file=name), self.assertRaises(ValueError):
                project["check_output"]("five-reopen",{**hashes,name:"b"*64},hashes)

    def test_extrusion(self):
        dim = "D1@MR_Arm"
        values = [6,5.5,6,6]
        area = 1400+49*pi - 336-9*pi - 2*16.81*pi
        rows = [dict(phase=k,file=audit["link"],feature="MR_Arm",dimension=dim,id=83,depth_mm=v,
                     volume_mm3=area*v,span_mm=[114,14,v])
                for k,v in zip(("nominal","trial","restored","reopened"), values)]
        calls = [dict(dimension=dim,status=0,from_mm=values[i],to_mm=values[i+1]) for i in range(2)]
        events = dict(five_depth=rows, five_set_depth=calls,
                      five_dimension_candidates=[dict(phase=r["phase"], count=1, matches=1) for r in rows])
        audit["depth"](rows, events.get, True)
        for key,value in (("volume_mm3",area*6),("span_mm",[114,14,6]),("dimension","D2@MR_Arm"),("id",42)):
            copy = deepcopy(events)
            copy["five_depth"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit["depth"](copy["five_depth"], copy.get, True)
        calls[1]["status"]=1
        with self.assertRaises(ValueError):
            audit["depth"](rows, events.get, True)

    def test_document_flow_and_dimension_rebuild(self):
        # Only the file/edit stages are modeled here. No simulated process receipt.
        events=[]
        def add(stage, **payload):
            events.append(dict(stage=stage,details=payload))
        def request(stage,name):
            events.append(dict(stage=stage,details=name))
        def opened(file):
            request("open_request",file)
            add("open",file=file,e=0,w=32)
            add("rebuild",doc=Path(file).stem,pending=0,ok=True)
        def check(create):
            select=lambda s:[e["details"] for e in events if e["stage"]==s]
            audit["operations"](events,select,data,create)
        rigid,flex,sheet,link=(audit[k] for k in ("rigid","flex","sheet","link"))
        files=["FiveFrame.SLDPRT","CrankL.SLDPRT","CrankR.SLDPRT","FiveDrive.SLDASM","CouplerL.SLDPRT",link]
        data=dict(sha256={rigid:"a"*64,flex:"c"*64},five=dict(bom=dict(name="Table")))
        add("ready")
        add("five_project")
        for i,f in enumerate(files[:3]+files[4:]+[files[3],rigid,sheet]):
            request("new_doc",1 if i<5 else (2 if i<7 else 3))
            if i==4:
                add("five_depth")
                for _ in range(2):
                    add("five_set_depth")
                    add("rebuild",pending=0,ok=True)
                    add("five_dimension_candidates")
                    add("five_depth")
            if i in (5,6):
                for part in files[3*(i-5):3*(i-4)]:
                    opened(part)
                    add("insert",file=part)
                for _ in range(2):
                    add("five_initial_placement")
                for _ in range(4+(i==6)):
                    add("mate")
                for _ in range(4+2*(i==6)):
                    add("five_cylinder",count=1)
            if i==7:
                opened(flex)
                source=dict(template=r"D:\standard\bom-standard.sldbomtbt",sha256="d"*64)
                add("axis_bom_create",**source)
                add("five_bom_link",linked=True,feature="Table",**source)
            request("save_request",f)
            add("save",file=f,ok=True,e=0,w=0)
            add("close_doc")
            if i==6:
                add("five_edit_copy",file=flex,source=rigid,original="a"*64,e=0,w=0)
                add("five_set_flexible",file=flex,ok=True,grounded=True,solving=1,config="A",ref_config="A")
                add("axis_save_edit",file=flex,original="a"*64,ok=True,e=0,w=0)
                opened(link)
                opened(rigid)
                add("five_after_motion")
                add("five_open_position",file=flex,original="b"*64,e=0,w=0)
                add("five_after_motion")
                add("five_before_save",original="b"*64)
                add("rebuild",pending=0,ok=True)
                add("axis_save_edit",file=flex,original="b"*64,ok=True,e=0,w=0)
                opened(flex)
                add("five_saved")
        opened(sheet)
        add("five_sheet")
        add("five_bom")
        add("axis_publish")
        add("close_doc")
        add("five_end")
        add("document_scope_drained",documents=0)
        add("modules_pre_shutdown")
        check(True)
        events.remove(next(e for e in events if e["stage"]=="five_dimension_candidates"))
        with self.assertRaises(ValueError):
            check(True)
        events.clear()
        add("ready")
        add("five_project")
        for f,stage in ((sheet,"five_bom"),(link,"five_depth"),(rigid,"five_snapshot"),(flex,"five_snapshot")):
            opened(f)
            add(stage)
            if f==flex:
                add("five_saved")
            add("close_doc")
        add("five_end")
        add("document_scope_drained",documents=0)
        add("modules_pre_shutdown")
        check(False)
        events.insert(4,dict(stage="five_open_position",details={}))
        with self.assertRaises(ValueError):
            check(False)

    def test_solved_and_relocated(self):
        five,_ = fixture["synthetic"](lag=True)
        for s in five["snapshots"]:
            for m in s["top_mates"]+s["sub_mates"]:
                m.update(healthy=True,locked=False)
        snap = five["snapshots"][-1]
        saved = dict(poses=five["samples"][-1]["poses"],file=snap["file"],solving=1,
                     top_mates=snap["top_mates"],sub_mates=snap["sub_mates"])
        five["saved"]=saved
        events={"five_saved":[saved],"five_before_save":[dict(poses=saved["poses"])]}
        position=audit["position"]
        a=position(five,events.get,True)
        five.update(samples=[],interference=[])
        events.pop("five_before_save")
        with self.assertRaises(ValueError):
            position(five,events.get,False)
        for k,stem in audit["motion"]["PARTS"].items():
            c, = [c for c in snap["components"] if Path(c["file"]).stem==stem]
            c["pose"]=saved["poses"][k]
        self.assertEqual(a, position(five,events.get,False))
        saved["top_mates"][0]["locked"]=True
        with self.assertRaises(ValueError):
            position(five,events.get,False)

    def test_bill(self):
        folder=PureWindowsPath(r"D:\new\lab\models")
        five,_=fixture["synthetic"]()
        parts,rows=[],[]
        for m in five["snapshots"][1]["components"]:
            if m["file"] not in audit["base"]["parts"]:
                continue
            i=len(parts)+1
            name=Path(m["file"]).stem
            role=f"member{i}"
            parts.append(dict(file=m["file"],phase="flexible",role=role))
            rows.append(dict(i=i,number=str(i),partNumber=name,count=1,role=role,cells=[str(i),name,role,"1"],
                             components=[dict(instance=m["id"],path=str(folder/m["file"]))]))
        five["sheet"]=dict(views=[dict(box=[.04,.06,.2,.15])],CustomPropertyView="Front")
        table=dict(name="BOM",type=1,property="MR_Role",view="Front",table="BOM",linked=True,TitleVisible=False,
                   AnchorType=1,columns=[202,201,0,203],widths=[.02]*4,heights=[.0075]*6,position=[.28,.24,0])
        five["bom"]=dict(table,rows=rows)
        def check():
            cells=[dict(i=0,count=0)]+[{k:r[k] for k in ("i","number","partNumber","count","cells")} for r in rows]
            events=dict(five_bom=[five["bom"]],five_bom_header=[table],five_bom_row=rows,
                        five_bom_cells=cells,five_part=parts)
            return audit["bill"](five,events.get,folder)
        self.assertEqual(len(check()),5)
        for key,value in (("role","wrong"), ("count",2), ("number","2"), ("cells",["1","1","1","1"]),
                          ("components",[dict(instance=rows[0]["components"][0]["instance"],
                                              path=str(folder.parent/"outside"/"FiveFrame.SLDPRT"))])):
            old=rows[0][key]
            rows[0][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                check()
            rows[0][key]=old


if __name__=="__main__":
    unittest.main()
