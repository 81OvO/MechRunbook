"""Two independent axes, repeated arm stock and simultaneous repairs."""

from copy import deepcopy
from pathlib import Path
import json
import unittest

from mechrunbook.sw import mate_autofix, mate_diagnose, mate_patch, mate_plan


DEMO = Path(__file__).resolve().parents[1] / "examples/sw/mates/independent_axes"


def load(stem):
    return json.loads((DEMO / (stem + ".json")).read_bytes())


class IndependentAxes(unittest.TestCase):
    def setUp(self):
        self.discovery = load("discover")
        self.intent = load("intent")

    def check_axes(self, draft):
        self.assertEqual(draft["status"], "DRAFT")
        spec = draft["request"]
        checks = mate_diagnose(spec, self.intent)
        self.assertEqual(checks["status"], "OK")
        self.assertEqual((checks["input_rank"], checks["instantaneous_dof"],
                          checks["constraint_rank"], checks["uncontrolled_dof"]), (2, 2, 16, 0))
        self.assertEqual(len(spec["mates"]), 8)
        observed = {x["instance"]: x["gains"] for x in checks["responses"]}
        for name, gains in (("Motor", [1, 0]), ("Slide", [0, 1]), ("Dial", [-1.5, 0])):
            for actual, expected in zip(observed[name], gains):
                self.assertAlmostEqual(actual, expected, places=8)
        self.assertFalse(draft["cad_started"])
        self.assertFalse(draft["full_travel_verified"])

    def test_supports_and_drive_have_independent_responses(self):
        for reverse in [False, True]:
            data = deepcopy(self.discovery)
            if reverse:
                data["instances"].reverse()
                data["parts"].reverse()
            before = deepcopy(data)
            result = mate_plan(data, self.intent)
            self.assertEqual(data, before)
            self.check_axes(result)
            self.assertEqual(result["request"]["mates"][-1]["kind"], "gear")

    def test_two_edits_are_necessary_and_replayable(self):
        source = load("damaged")
        before = deepcopy(source)
        draft = mate_autofix(source, self.intent)
        self.check_axes(draft)
        self.assertEqual(source, before)
        self.assertEqual(draft["before"]["status"], "FAIL")
        self.assertEqual(draft["changes"], 2)
        patch = draft["patch"]
        self.assertFalse(patch["remove"])
        self.assertEqual([x["kind"] for x in patch["replace"]], ["gear"])
        self.assertEqual([x["kind"] for x in patch["add"]], ["coincident"])
        self.assertEqual(mate_patch(source, patch)["request"], draft["request"])
        for operation in ("add", "replace"):
            partial = mate_patch(source, dict(patch, **{operation: []}))["request"]
            self.assertEqual(mate_diagnose(partial, self.intent)["status"], "FAIL")

    def test_spurious_second_gain_prevents_planning(self):
        self.intent["followers"][0]["gains"][1] = .5
        result = mate_plan(self.discovery, self.intent)
        self.assertEqual(result["status"], "FAIL")
        self.assertIsNone(result.get("request"))
