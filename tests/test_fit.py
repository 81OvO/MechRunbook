"""Independent limit and decision checks for a radial bearing support."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import unittest

from mechrunbook.manufacture import fit
from mechrunbook.verification import bearings


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/manufacture/fit.json"


def sample():
    return json.loads(DATA.read_bytes())


def documented():
    s = sample()
    def fill(obj):
        if type(obj) is dict:
            if "basis" in obj:
                obj["basis"] = "documented"
            for item in obj.values():
                fill(item)
        elif type(obj) is list:
            for item in obj:
                fill(item)
    fill(s)
    return s


def run_cli(*args, data=b"", expected=0):
    p = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "manufacture", *args],
                       input=data, capture_output=True, cwd=ROOT)
    if p.returncode != expected or p.stderr:
        raise AssertionError((p.returncode, p.stdout[:500],p.stderr))
    return json.loads(p.stdout)


class Fit(unittest.TestCase):
    def test_recompute_and_no_mutation(self):
        s = sample()
        r = fit(s)
        self.assertEqual(s,sample())
        self.assertEqual(r["bearings"],bearings(s["bearings"]))
        self.assertEqual(r["candidate_id"],"B")
        self.assertEqual(r["status"],"UNVERIFIED")
        self.assertEqual(r["screening_status"],"PASS")
        self.assertFalse(r["engineering_release"])
        self.assertEqual(len(r["assumptions"]), 9)
        self.assertEqual(r["features"]["shaft"]["nominal_mm"],24)
        self.assertEqual(r["rings"]["D"]["nominal_mm"],50)
        self.assertEqual(r["rings"]["B"]["nominal_mm"],14)
        self.assertEqual(r["features"]["da"]["nominal_mm"],29)
        self.assertEqual(r["features"]["Da"]["nominal_mm"],45)
        self.assertEqual(r["features"]["ra"]["nominal_mm"],1)
        s["features"]["shaft"]["process"]["ra_um"] = 2
        self.assertEqual(r["features"]["shaft"]["process"]["ra_um"], .4)

    def test_fit_sign_and_equality(self):
        s = documented()
        s["fits"]["shaft"].update(min_mm=-.018,max_mm=-.001)
        s["fits"]["housing"].update(min_mm=0,max_mm=.032)
        r = fit(s)
        self.assertEqual(r["status"],"PASS")
        self.assertFalse(r["engineering_release"])
        for k, values in (("shaft",[i-j for i,j in product((-8,0),(1,10))]),
                          ("housing",[i-j for i,j in product((0,20),(-12,0))])):
            item = r["fits"][k]
            self.assertEqual(item["min_mm"],min(values)/1000)
            self.assertEqual(item["max_mm"],max(values)/1000)
            self.assertEqual((item["lower_margin_mm"],item["upper_margin_mm"]),(0,0))
        s["features"]["shaft"]["upper_um"] = 10.001
        s["rings"]["D"]["upper_um"] = .001
        self.assertEqual(set(fit(s)["failed"]), {"fits.shaft","fits.housing"})

    def test_all_chain_signs_against_integer_endpoints(self):
        s = sample()
        for a,b,c in product((-1,1),repeat=3):
            stack = s["stack"]
            stack["sign_B"] = c
            stack["terms"][0]["sign"] = a
            stack["terms"][1]["sign"] = b
            cases = [a*x+b*y+c*z for x,y,z in product((18175,18225),(3980,4020),(13900,14000))]
            stack["limits"].update(min_mm=min(cases)/1000,max_mm=max(cases)/1000)
            r = fit(s)["stack"]
            self.assertEqual((r["min_mm"],r["max_mm"]),(min(cases)/1000,max(cases)/1000))
            self.assertEqual(r["nominal_mm"], (a*18200+b*4000+c*14000)/1000)
            self.assertTrue(r["passed"])

    def test_nominal_does_not_hide_failure(self):
        s = sample()
        s["stack"]["terms"][0]["nominal_mm"] = 18.14
        r = fit(s)
        self.assertEqual(r["nominal_status"],"PASS")
        self.assertEqual(r["stack"]["min_mm"],.095)
        self.assertEqual(r["stack"]["lower_margin_mm"],-.005)
        self.assertEqual(r["failed"],["stack"])
        self.assertEqual(r["status"],"FAIL")

    def test_shoulders_fillets_and_overlap(self):
        for name, field, endpoint, reason in (
                ("da","lower_um",-1000,"da_min_mm"), ("da","upper_um",1000,"da_max_mm"),
                ("Da","upper_um",1000,"Da_max_mm"), ("ra","upper_um",0,"ra_max_mm")):
            s = sample()
            s["features"][name][field] = endpoint
            self.assertTrue(fit(s)["checks"][reason])
            s["features"][name][field] += -.001 if field == "lower_um" else .001
            self.assertEqual(fit(s)["failed"],[reason])
        s = sample()
        s["features"]["Da"]["lower_um"] = -16000
        self.assertIn("shoulder_order", fit(s)["failed"])

    def test_capability_all_seats_and_terms(self):
        for name in ("shaft","housing","da","Da","ra","depth","cover"):
            s = documented()
            if name in s["features"]:
                f, key = s["features"][name],"features."+name
            else:
                f = next(x for x in s["stack"]["terms"] if x["id"]==name)
                key = "stack."+name
            op = f["process"]
            op["basis"] = "assumed"
            op["tolerance_um"] = f["upper_um"]-f["lower_um"]
            op["ra_um"] = f["max_ra_um"]
            self.assertEqual(fit(s)["status"],"UNVERIFIED")
            op["tolerance_um"] += .001
            op["ra_um"] += .001
            r = fit(s)
            self.assertEqual(r["nominal_status"],"PASS")
            self.assertEqual(set(r["failed"]),{key+".tolerance",key+".Ra"})

    def test_independent_paths_and_extreme_ring_size(self):
        s = sample()
        install, remove = s["access"].values()
        install.update(passage_min_mm=51.5,available_min_mm=90)
        remove.update(passage_min_mm=55.5,available_min_mm=90)
        for item in fit(s)["access"].values():
            self.assertEqual((item["radial_surplus_mm"],item["axial_surplus_mm"]),(0,0))
        s["rings"]["D"]["upper_um"] = 1
        s["features"]["housing"]["lower_um"] = 1
        s["rings"]["B"]["upper_um"] = 2
        s["stack"]["limits"]["min_mm"] = .1
        remove["available_min_mm"] = 91
        r = fit(s)
        self.assertEqual(r["nominal_status"],"PASS")
        self.assertEqual(set(r["failed"]),{"access.installation.radial","access.installation.axial"})
        self.assertEqual(r["access"]["installation"]["radial_surplus_mm"],-.0005)
        self.assertEqual(r["access"]["installation"]["axial_surplus_mm"],-.002)
        remove["tool_max_mm"] = 55
        remove["stroke_mm"] = 16
        r = fit(s)
        self.assertEqual(r["access"]["maintenance"]["radial_surplus_mm"],-.5)
        self.assertIn("access.maintenance.axial",r["failed"])

    def test_ineligible_unknown_and_upstream(self):
        s = sample()
        s["candidate_id"] = "C"
        r = fit(s)
        self.assertEqual(r["status"],"FAIL")
        self.assertEqual(r["nominal_status"],"NOT_RUN")
        self.assertNotIn("stack",r)
        s["candidate_id"] = "absent"
        with self.assertRaises(ValueError):
            fit(s)
        s = sample()
        s["bearings"]["candidates"][1]["records"][0]["C_N"] = None
        self.assertEqual(fit(s)["status"],"UNVERIFIED")
        self.assertEqual(fit(s)["stop"],"upstream")
        s = sample()
        s["bearings"]["span"]["limits"]["deflection_mm"] = .1
        self.assertEqual(fit(s)["status"],"FAIL")
        self.assertNotIn("access",fit(s))

    def test_technical_review_without_eligible_offer(self):
        s = documented()
        b = s["bearings"]
        b["mode"] = "engineering"
        r = fit(s)
        self.assertEqual(r["status"],"UNVERIFIED")
        self.assertTrue(r["stack"]["passed"])
        b["prices"] = dict(currency="CNY",max_lead_days=10,quotes=[
            dict(id="A",basis="documented",source="Synthetic quote",currency="CNY",unit_minor=1,
                 available=2,lead_days=10,issued=b["as_of"],valid_until=b["as_of"])])
        self.assertEqual(fit(s)["bearings"]["recommended"],"A")
        self.assertEqual(fit(s)["status"],"UNVERIFIED")
        s["candidate_id"] = "A"
        self.assertEqual(fit(s)["status"],"PASS")

    def test_bad_limits_and_signs(self):
        for path, value in (
                (("stack","sign_B"),True), (("stack","sign_B"),0),
                (("stack","terms",0,"id"),"B"), (("stack","terms",1,"id"),"DEPTH"),
                (("stack","terms",0,"sign"),1.0), (("stack","terms",0,"nominal_mm"),float("inf")),
                (("rings","D","upper_um"),-12), (("rings","B","lower_um"),-14000),
                (("rings","B","nominal_mm"),10), (("features","ra","lower_um"),-1100),
                (("features","shaft","process","operation"),""), (("features","da","process","source")," "),
                (("features","Da","process","ra_um"),0), (("features","shaft","upper_um"),float("nan")),
                (("fits","shaft","min_mm"),1), (("access","installation","stroke_mm"),False),
                (("access","maintenance","eccentricity_mm"),-.01)):
            s = sample()
            item = s
            for k in path[:-1]:
                item = item[k]
            item[path[-1]] = value
            with self.assertRaises(ValueError,msg=path):
                fit(s)

    def test_discovery_cli_and_price_removal(self):
        desc = run_cli("tools")
        self.assertIn("manufacture fit INPUT",desc["commands"])
        self.assertEqual(desc["fit_api"],"mechrunbook.manufacture.fit")
        self.assertTrue((ROOT/desc["fit_guide"]).is_file())
        r = run_cli("fit",desc["examples"]["fit"],expected=3)
        s = sample()
        self.assertEqual({k:r[k] for k in fit(s)},fit(s))
        s["bearings"]["prices"] = dict(hidden=1)
        for value in (None, object(), {"quotes":[dict(currency="USD")]}):
            changed = deepcopy(s)
            changed["bearings"]["prices"] = value
            self.assertEqual(fit(changed),fit(sample()))
        raw = json.dumps(s).replace('"hidden": 1','"hidden": 1e10000').encode()
        self.assertEqual(run_cli("fit","-",data=raw,expected=3),r)
        self.assertNotRegex(json.dumps(r),"prices|quotes|currency|unit_minor|offer")
        s = documented()
        self.assertEqual(run_cli("fit","-",data=json.dumps(s).encode())["status"],"PASS")
        s["stack"]["sign_B"] = 1
        self.assertEqual(run_cli("fit","-",data=json.dumps(s).encode(),expected=1)["status"],"FAIL")
        self.assertEqual(run_cli("fit","-",data=b'{"schema":1,"schema":1}',expected=2)["status"],"ERROR")
