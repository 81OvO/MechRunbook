"""No external software required."""
import unittest
from math import sqrt

from mechrunbook.crosscheck import _compare

CASE = dict(id="a", mechanism="slider_crank", parameters={"crank":[1,"cm"], "rod":[50,"mm"]},
            steps=4, period_s=8)
X = [0,90,180,270,360]
V = [0,60-sqrt(2400),20,60-sqrt(2400),0]
OK = dict(calculation=True, measurement=True, saved=True, exited_cleanly=True)


class CrossCheck(unittest.TestCase):
    def test_known_position_and_equality(self):
        a = _compare(CASE,X,V,OK,["0.001","mm"])[0]
        self.assertEqual((a["status"],a["points"]), ("PASS",5))
        v = list(V)
        v[2] += .005
        a = _compare(CASE,X,v,OK,[5,"um"])[0]
        self.assertEqual((a["status"],a["phase_deg"],a["time_s"]), ("PASS",180,4))
        b = _compare(CASE,X,v,OK,["4.99999999999999999","um"])[0]
        self.assertEqual((b["status"],b["worst_index"]), ("FAIL",2))

    def test_phases_and_identity(self):
        for case, phases, values in [(CASE, X[:-1], V), (CASE, X, V[:-1]),
                                     (CASE, X[::-1], V), (CASE,X,[False,*V[1:]]),
                                     (dict(CASE,period_s=0),X,V),
                                     (dict(CASE,parameters=dict(CASE["parameters"],bias=[1,"mm"])),X,V)]:
            with self.assertRaises(ValueError):
                _compare(case,phases,values,OK,[1,"mm"])

    def test_incomplete_native_evidence(self):
        for k in OK:
            with self.assertRaises(ValueError):
                _compare(CASE,X,V,dict(OK,**{k:False}),[1,"mm"])

    def test_invalid_tolerance(self):
        for pair in [["NaN","mm"],[-1,"mm"],[1,"deg"],["1e-400","mm"],[True,"mm"]]:
            with self.assertRaises(ValueError):
                _compare(CASE,X,V,OK,pair)
