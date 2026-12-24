from unittest import TestCase
from mechrunbook.machine.step import step
from mechrunbook.machine.geometry_export import _mesh
from mechrunbook.machine.geometry import body, turn


class ReviewStepTests(TestCase):
    def test_solids_and_repeatability(self):
        shapes = [{"shape":"box", "size_mm":[1, 2, 3]},
                  {"shape":"cylinder", "radius_mm":4, "height_mm":5}]
        meshes = {f"B{i}": _mesh(body(s, (13*i, 2, 3), turn("x", 41))) for i,s in enumerate(shapes)}
        result = step(meshes)
        self.assertEqual(result, step(meshes))
        self.assertEqual(result.count(b"=FACETED_BREP("), 2)
        self.assertEqual(result.count(b"=FACE_SURFACE("), 6 + 66)
        self.assertIn(b".MILLI.,.METRE.", result)
        self.assertTrue(result.endswith(b"END-ISO-10303-21;\n"))
        with self.assertRaises(ValueError):
            step({"bad'": meshes["B0"]})
