"""Independent serial accounting, physical timing, recovery and tamper tests."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import cell,cycle


ROOT=Path(__file__).resolve().parents[1]
CASES=ROOT/"examples/cell"


def load(name="line"):
    return json.loads((CASES/(name+".json")).read_bytes())


def command(*args,code=0):
    p=subprocess.run([sys.executable,"-B","-S","-m","mechrunbook",*args],
                     capture_output=True,timeout=45,cwd=ROOT)
    if p.returncode!=code:
        raise AssertionError((p.returncode,p.stdout[:900],p.stderr[:300]))
    return json.loads(p.stdout)


def codes(report):
    return {row["code"] for row in report["issues"]}


class Cell(unittest.TestCase):
    def setUp(self):
        self.data=load()
        self.plan=self.data["plan"]
        self.req=self.data["requirements"]
        self.cycle=self.plan["cycle"]
        self.first=self.data["batches"][0]["parts"][0]["readings"]
        self.tasks={row["id"]:row for row in self.cycle["events"] if "id" in row}
        self.fault=self.cycle["faults"][0]
        self.change=self.plan["changeovers"]["B"]

    def review(self,status):
        value=cell.run(self.data)
        self.assertEqual(value["screening_status"],status,value["issues"])
        self.assertEqual(value["status"],"FAIL" if status=="FAIL" else "UNVERIFIED")
        self.assertFalse(any(value[k+"_release"] for k in ("engineering","safety","manufacturing","production")))
        return value

    def test_discovery(self):
        self.assertIn("cell",command("tools")["tools"])
        info=command("cell","tools")
        for k in ("guide","example","counterexample"):
            self.assertTrue((ROOT/info[k]).is_file())

    def test_fixed_cycle_and_no_request_mutation(self):
        original=deepcopy(self.data)
        good=self.review("PASS")
        self.assertEqual(original,self.data)
        bad=cell.run(load("incorrect"))
        self.assertEqual(good["cycle"],cycle.run(self.cycle))
        self.assertEqual(good["requirements_sha256"],bad["requirements_sha256"])
        self.assertEqual(good["batch_sha256"],bad["batch_sha256"])
        self.assertNotEqual(good["plan_sha256"],bad["plan_sha256"])

    def test_fill_drain_counts_and_times(self):
        flow=self.review("PASS")["flow"]
        self.assertTrue(flow["complete"] and flow["conserved"])
        self.assertEqual(flow["counts"],{"OK":3,"NG":2})
        self.assertEqual(len(flow["timeline"]),(4+3-1)+(1+3-1))
        self.assertEqual(flow["elapsed_s"],9*3.2+2.5)
        self.assertAlmostEqual(flow["lot_good_units_h"],3*3600/31.3)
        self.assertEqual([x["part"] for x in flow["exits"]],["W1","W2","W3","W4","X1"])
        self.assertEqual(flow["timeline"][2]["stations"],{"Entry":"W3","Nest":"W2","Output":"W1"})
        self.assertEqual(flow["timeline"][5]["stations"],{"Output":"W4"})
        self.assertEqual(flow["timeline"][6]["stations"],{"Entry":"X1"})
        self.assertEqual(flow["exits"][0]["at_s"],8.4)

    def test_integrated_work_and_distinct_rejects(self):
        parts=self.review("PASS")["flow"]["serials"]
        self.assertAlmostEqual(parts["W1"]["readings"]["form"]["trapezoid_work_J"],1.75)
        self.assertEqual(parts["W2"]["readings"]["form"]["reason"],"insufficient_peak")
        self.assertEqual(parts["W3"]["readings"]["height"]["reason"],"size_outside_window")
        self.assertTrue(all(len(rec["history"])==3 for rec in parts.values()))

    def test_nonmonotone_trace_and_gap(self):
        self.first["form"][1][1]=11
        self.assertIn("reverse_displacement",codes(self.review("FAIL")))
        self.first["form"][1]=[.6,6,300]
        self.assertIn("sample_gap",codes(self.review("UNVERIFIED")))

    def test_peak_load_trip_and_containment(self):
        self.first["form"][1][2]=401
        report=self.review("FAIL")["flow"]
        self.assertEqual(report["quarantine"],["W1","W2"])
        self.assertEqual(report["halt"]["reason"],"overforce")
        self.assertEqual(report["halt"]["at_s"],4.2)
        brake=report["halt"]["axes"]
        self.assertEqual(brake["at_pitch_s"],1.)
        self.assertEqual(brake["moving"]["slide"]["predicted_mm"],5.7)
        self.assertAlmostEqual(brake["stopped_at_pitch_s"],1.12)
        self.assertFalse(brake["reset_verified"])
        self.assertEqual(report["counts"],{"OK":0,"NG":0})
        self.assertEqual(report["waiting"],["W3","W4","X1"])
        self.assertIsNone(report["serials"]["W2"]["decision"])
        self.assertTrue(report["conserved"])

    def test_triggered_stop_overrun_and_hard_travel(self):
        self.first["form"].insert(2,[.98,9.8,405])
        self.cycle["axes"]["slide"]["max_mm"]=10
        result=self.review("FAIL")
        self.assertTrue({"interruption_braking","unassessed_endpoint_overrun","overforce"}<=codes(result))
        self.assertEqual(result["flow"]["halt"]["axes"]["moving"]["slide"]["predicted_mm"],10.5)

    def test_sample_coverage(self):
        for row,reason in (([[.1,0,0],[.5,5,300],[1,10,100]],"missing_origin"),
                           ([[0,0,0],[.5,5,300],[.9,10,100]],"missing_final_sample"),
                           ([[0,0,0],[.5,5,300],[1.1,10,100]],"sample_outside_job")):
            self.first["form"]=row
            with self.subTest(reason=reason):
                self.assertIn(reason,codes(self.review("UNVERIFIED")))

    def test_exact_boundaries_and_guard_band(self):
        self.first["form"][1][2]=398
        self.first["height"]=.09
        self.review("PASS")
        self.first["height"]=.091
        self.assertIn("size_uncertainty",codes(self.review("UNVERIFIED")))
        self.first["form"][1][2]=399
        self.assertIn("force_uncertainty",codes(self.review("UNVERIFIED")))
        self.first["form"][1][2]=201
        self.assertIn("peak_uncertainty",codes(self.review("UNVERIFIED")))

    def test_missing_reading_blocks_sort(self):
        self.first["height"]=None
        flow=self.review("UNVERIFIED")["flow"]
        self.assertEqual(flow["halt"]["reason"],"missing_reading")
        self.assertEqual(flow["halt"]["axes"]["moving"],{})
        self.assertFalse(flow["complete"])
        self.assertEqual(flow["quarantine"],["W1","W2"])
        self.assertIsNone(flow["lot_good_units_h"])

    def test_wrong_or_unconfirmed_lane(self):
        self.plan["routes"]["W1"]="NG"
        flow=self.review("FAIL")["flow"]
        self.assertEqual(flow["halt"]["reason"],"wrong_lane")
        self.assertEqual(flow["quarantine"],["W1","W2","W3"])
        self.plan["routes"]["W1"]=None
        self.assertIn("route_unconfirmed",codes(self.review("UNVERIFIED")))

    def test_lane_capacity_half_open_holds(self):
        self.assertEqual(self.review("PASS")["flow"]["lane_peak"]["NG"],1)
        self.req["lanes"]["NG"]["hold_s"]=3.200001
        flow=self.review("FAIL")["flow"]
        self.assertEqual(flow["counts"],{"OK":1,"NG":1})
        self.assertEqual(flow["halt"]["reason"],"full_lane")
        self.assertEqual(flow["quarantine"],["W3","W4"])

    def test_transfer_and_station_windows(self):
        self.tasks["load"].update(at_s=.1,after=[])
        self.cycle["events"].sort(key=lambda row:row["at_s"])
        result=self.review("FAIL")
        self.assertIn("work_order",codes(result))
        self.assertEqual(result["flow"]["timeline"],[])

    def test_press_must_follow_real_axis_and_stroke(self):
        self.tasks["form"]["load_N"]=350
        self.assertIn("uncovered_press_load",codes(self.review("FAIL")))
        self.tasks["form"]["load_N"]=400
        self.tasks["form"]["target_mm"]=9
        self.assertIn("stroke_window",codes(self.review("FAIL")))

    def test_omitted_permit_and_lost_runtime_signal(self):
        self.tasks["form"]["requires"].pop("seat")
        self.assertIn("unwatched_permit",codes(self.review("FAIL")))
        self.tasks["form"]["requires"]["seat"]=True
        self.cycle["events"].insert(5,dict(op="signal",at_s=.8,sensor="seat",value=False))
        self.assertIn("cycle_blocked",codes(self.review("FAIL")))

    def test_unknown_permit_blocks_initial_pitch(self):
        self.cycle["sensors"]["guard"]=None
        result=self.review("UNVERIFIED")
        self.assertEqual(result["flow"]["waiting"],["W1","W2","W3","W4","X1"])
        self.assertIsNone(result["flow"]["nominal_units_h"])

    def test_shift_must_return_home(self):
        self.tasks["return"].update(target_mm=1)
        self.cycle["axes"]["slide"]["end_mm"]=1
        self.assertIn("axis_not_repeatable",codes(self.review("FAIL")))

    def test_resource_tail_crosses_pitch(self):
        hold=self.req["resources"]["nest"]["holds"][0]
        hold["tail_s"]=.7
        self.assertEqual(self.review("PASS")["reservations"]["nest"]["peak"],1)
        hold["tail_s"]=.700001
        row=self.review("FAIL")["reservations"]["nest"]
        self.assertEqual(row["peak"],2)
        hold["tail_s"]=10
        row=self.review("FAIL")["reservations"]["nest"]
        self.assertEqual(row["peak"],4)

    def test_same_resource_separate_jobs(self):
        self.req["resources"]["nest"]["holds"].append(dict(first="divert",last="divert",tail_s=0))
        self.assertIn("periodic_capacity",codes(self.review("FAIL")))
        self.req["resources"]["nest"]["capacity"]=2
        self.review("PASS")

    def test_bad_takt_and_backwards_release(self):
        self.req["takt_s"]=3
        self.req["resources"]["nest"]["holds"][0].update(first="height",last="form")
        self.assertTrue({"takt_limit","reversed_reservation"}<=codes(self.review("FAIL")))

    def test_counterfactual_braking_and_quarantine(self):
        result=self.review("PASS")
        drill=result["drills"]["button"]
        self.assertEqual(drill["expected_quarantine"],["W1","W2","W3"])
        self.assertAlmostEqual(drill["stop_positions_mm"]["slide"],4+10*(.02+.1/2))
        self.assertEqual(drill["ending"],"READY")
        self.assertFalse(result["cycle"]["faults"]["button"]["production_resumed"])
        self.plan["containment"]["button"]["quarantine"]=["W2"]
        self.assertIn("drill",codes(self.review("FAIL")))

    def test_drill_requires_relevant_motion_and_piece(self):
        self.plan["containment"]["button"]["pitch"]=1
        result=self.review("FAIL")
        self.assertIn("fault_misses_workpiece",codes(result["drills"]["button"]))
        self.plan["containment"]["button"]["pitch"]=99
        self.assertIn("no_reachable_pitch",codes(self.review("UNVERIFIED")["drills"]["button"]))

    def test_required_drill_fault_mode(self):
        self.fault["kind"]="trip"
        self.assertIn("wrong_fault_mode",codes(self.review("FAIL")["drills"]["button"]))
        self.fault["kind"]="estop"
        self.fault["at_s"]=.5
        self.assertIn("fault_misses_job",codes(self.review("FAIL")["drills"]["button"]))

    def test_short_stop_and_bad_manual_reset(self):
        self.cycle["limits"]["max_stop_s"]=.11
        self.assertIn("drill",codes(self.review("FAIL")))
        self.cycle["limits"]["max_stop_s"]=.15
        self.fault["actions"][-1]["manual"]=False
        self.assertIn("drill",codes(self.review("FAIL")))

    def test_empty_drills_are_unverified(self):
        self.req["drills"]={}
        self.cycle["faults"]=[]
        self.plan["containment"]={}
        self.assertIn("no_fault_drill",codes(self.review("UNVERIFIED")))

    def test_changeover_must_wait_for_outlets(self):
        self.req["lanes"]["OK"]["hold_s"]=3.21
        change=self.review("FAIL")["flow"]["changeovers"]["B"]
        self.assertIn("outlet_not_empty",codes(change))

    def test_must_isolate_before_tool_change(self):
        self.change.insert(0,dict(op="fit",at_s=0,location="die",part="Wide"))
        result=self.review("FAIL")
        self.assertIn("tooling_without_isolation",codes(result["flow"]["changeovers"]["B"]))
        self.assertEqual(result["flow"]["waiting"],["X1"])

    def test_unverified_energy_and_uncommanded_restart(self):
        self.change[2]["measured_J"]=None
        self.assertIn("changeover_unverified",codes(self.review("UNVERIFIED")["flow"]["changeovers"]["B"]))
        self.change[2]["measured_J"]=.1
        self.change.append(dict(op="start",at_s=2.6))
        self.assertIn("reset_must_end_trace",codes(self.review("FAIL")["flow"]["changeovers"]["B"]))

    def test_wrong_tool_and_qualification_without_installation(self):
        self.change[:]=[row for row in self.change if row["op"]!="fit"]
        self.assertIn("tool_not_installed",codes(self.review("FAIL")["flow"]["changeovers"]["B"]))
        self.plan["tooling"]["die"]["part"]="Wide"
        self.assertIn("tool_identity",codes(self.review("FAIL")))

    def test_missing_or_bad_tool_offset(self):
        self.plan["tooling"]["die"]["offset_mm"]=.05
        self.assertIn("tool_uncertainty",codes(self.review("UNVERIFIED")))
        self.plan["tooling"]["die"]["offset_mm"]=.06
        self.assertIn("tool_offset",codes(self.review("FAIL")))
        self.plan["tooling"]={}
        self.assertIn("unidentified_tool",codes(self.review("UNVERIFIED")))

    def test_refit_invalidates_prior_measurement(self):
        self.change.insert(7,dict(op="fit",at_s=2.07,location="die",part="Wide"))
        self.assertIn("unqualified_tool",codes(self.review("UNVERIFIED")["flow"]["changeovers"]["B"]))

    def test_duplicate_serial_or_unbound_channel(self):
        self.data["batches"][1]["parts"][0]["id"]="w1"
        with self.assertRaises(ValueError):
            cell.run(self.data)
        self.data["batches"][1]["parts"][0]["id"]="X1"
        self.first["extra"]=0
        with self.assertRaises(ValueError):
            cell.run(self.data)

    def test_reject_malformed_dimensions_and_event_identity(self):
        for value in (-1,True,float("nan"),float("inf")):
            self.first["form"][1][2]=value
            with self.subTest(value=value),self.assertRaises(ValueError):
                cell.run(self.data)
        self.first["form"][1][2]=300
        self.req["stations"][0]["jobs"]=["divert"]
        with self.assertRaises(ValueError):
            cell.run(self.data)

    def test_bundle_integrity_and_pin(self):
        with TemporaryDirectory() as work:
            target=Path(work)/"trace"
            report=cell.build(self.data,out=target)
            digest=sha256((target/"manifest.json").read_bytes()).hexdigest()
            self.assertEqual(report["manifest_sha256"],digest)
            self.assertTrue(cell.verify(target,expect_sha256=digest)["verified"])
            with self.assertRaises(FileExistsError):
                cell.build(self.data,out=target)
            with self.assertRaises(ValueError):
                cell.verify(target,expect_sha256="0"*64)
            for file in ("input.json","manifest.json","result.json","pitches.csv","trace.csv","inspections.csv"):
                path=target/file
                body=path.read_bytes()
                path.write_bytes(body+b" ")
                with self.subTest(file=file),self.assertRaises(ValueError):
                    cell.verify(target)
                path.write_bytes(body)
            (target/"other").write_bytes(b"other")
            with self.assertRaises(ValueError):
                cell.verify(target)

    def test_cli_status_and_rebuild(self):
        with TemporaryDirectory() as work:
            target=Path(work)/"before"
            report=command("cell","run",CASES/"incorrect.json","--out",target,code=1)
            replay=command("cell","verify",target,"--expect-sha256",report["manifest_sha256"],code=1)
            self.assertTrue(replay["verified"])
            command("cell","verify",target,"--expect-sha256","0"*64,code=2)
            command("cell","run",CASES/"line.json","--out",target,code=2)
            result=command("cell","run",CASES/"line.json",code=3)
            self.assertEqual(result["screening_status"],"PASS")


if __name__=="__main__":
    unittest.main()

