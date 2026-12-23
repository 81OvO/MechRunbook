"""Hardware-free rejection checks for the example's motion audit."""
from copy import deepcopy
import math
from pathlib import Path
import runpy
import unittest

motion = runpy.run_path(str(Path(__file__).with_name("audit.py")))["motion"]


def pose(degrees, x, z):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return [c, s, 0, -s, c, 0, 0, 0, 1, x, 0, z, 1, 0, 0, 0]


def fixture(drive):
    name = "Transmission.SLDASM" if drive else "ScrewSlide.SLDASM"
    steps = ["initial"] + 2 * ["held_5", "held_10", "held_15", "held_20", "released", "rebuilt"]
    rows = []
    for i, theta in enumerate([0, 6, 12, 18, 24, 24, 24, 18, 12, 6, 0, 0, 0]):
        response = -theta / 2 if drive else theta / 360
        rows.append(dict(file=name, segment=(i + 5) // 6, step=steps[i], theta=theta, response=response,
                         input_pose=pose(theta, -.024, .012 if drive else .016 + response / 1000),
                         output_pose=pose(response, .024, .012) if drive else None))
    return rows, name


class MotionTests(unittest.TestCase):
    def test_nominal(self):
        for drive in (True, False):
            motion(*fixture(drive))

    def test_opposite_direction(self):
        for drive in (True, False):
            rows, name = fixture(drive)
            r = rows[8]
            r["response"] *= -1
            if drive:
                r["output_pose"] = pose(r["response"], .024, .012)
            else:
                r["input_pose"][11] = .016 + r["response"] / 1000
            with self.assertRaises(ValueError):
                motion(rows, name)

    def test_missing_or_stationary(self):
        for drive in (True, False):
            rows, name = fixture(drive)
            with self.assertRaises(ValueError):
                motion(rows[1:], name)
            rows[2] = deepcopy(rows[1])
            rows[2]["step"] = "held_10"
            with self.assertRaises(ValueError):
                motion(rows, name)

    def test_bad_axis(self):
        rows, name = fixture(True)
        rows[1]["output_pose"][9] += .001
        with self.assertRaises(ValueError):
            motion(rows, name)


if __name__ == "__main__":
    unittest.main()
