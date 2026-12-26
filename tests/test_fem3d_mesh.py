"""Independent geometry, resultant, moment and support checks on synthetic solids."""

from hashlib import sha256
from importlib.util import find_spec
import json
from math import pi
from pathlib import Path
import re
import runpy
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.fem3d.mapping import map_model
from mechrunbook.fem3d.mesh import _step_references, generate

try:
    import numpy as np
except ImportError:
    np = None


BOX = dict(kind="box", origin_mm=[-5, 2, -1], size_mm=[12, 6, 4])
TIP = dict(body="member", interface="end", patch=dict(face="x_max"))
LOAD = dict(body="member", interface="end", frame="world", time_s=0,
            point_m=[.007, .005, .001], force_N=[240, 0, 0], moment_Nm=[0, 0, 0],
            units=dict(time="s", point="m", force="N", moment="N*m"))


class ExchangeReferences(unittest.TestCase):
    def test_comments_quoted_references_and_conversion_units(self):
        # Lexical examples only. The actual solid round trip is tested below.
        data = b"""ISO-10303-21; HEADER; ENDSEC; DATA;
            #1=SHAPE_REPRESENTATION('note '' #999 /* '' ; #3 = ''',(),#2);
            /* #9999 = EXAMPLE(#10); 'not a string' */
            #2=(GEOMETRIC_REPRESENTATION_CONTEXT(3)
                GLOBAL_UNIT_ASSIGNED_CONTEXT((#3)) REPRESENTATION_CONTEXT('',''));
            #3=(CONVERSION_BASED_UNIT('INCH',#4) LENGTH_UNIT() NAMED_UNIT(*));
            #4=MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4),#5);
            #5=(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.));
            ENDSEC; END-ISO-10303-21;"""
        self.assertEqual(_step_references(data), 25.4)
        for key, replacement in ((b"#2=", b"#9="), (b"#3=", b"#1="),
                                 (b"LENGTH_UNIT()", b"PLANE_ANGLE_UNIT()"),
                                 (b"SI_UNIT(.MILLI.,.METRE.)", b""),
                                 (b".MILLI.", b".UNKNOWN."),
                                 (b"25.4", b"0."), (b"25.4", b"-25.4"),
                                 (b"25.4", b"1.E999"), (b"25.4),#5", b"25.4),#3"),
                                 (b"LENGTH_MEASURE(", b"PLANE_ANGLE_MEASURE("),
                                 (b"NAMED_UNIT(*));", b"NAMED_UNIT(*)SI_UNIT($,.METRE.));")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                _step_references(data.replace(key, replacement))

    def test_every_3d_context_needs_one_unambiguous_length(self):
        data = b"""ISO-10303-21; HEADER; ENDSEC; DATA;
            #1=ADVANCED_BREP_SHAPE_REPRESENTATION('',(#9),#2);
            #2=(GEOMETRIC_REPRESENTATION_CONTEXT(3)
                GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#9))
                GLOBAL_UNIT_ASSIGNED_CONTEXT((#3,#4)) REPRESENTATION_CONTEXT('',''));
            #3=(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.));
            #4=(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.));
            #5=(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.CENTI.,.METRE.));
            #6=(GEOMETRIC_REPRESENTATION_CONTEXT(3)
                GLOBAL_UNIT_ASSIGNED_CONTEXT((#3)) REPRESENTATION_CONTEXT('Other',''));
            #7=SHAPE_REPRESENTATION('',(),#6);
            #8=(GEOMETRIC_REPRESENTATION_CONTEXT(2) PARAMETRIC_REPRESENTATION_CONTEXT()
                REPRESENTATION_CONTEXT('2D',''));
            #9=UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-7),#3,'','');
            #10=DEFINITIONAL_REPRESENTATION('',(#9),#8);
            #11=REPRESENTATION('metadata',(),#12);
            #12=REPRESENTATION_CONTEXT('descriptions','');
            ENDSEC; END-ISO-10303-21;"""
        self.assertEqual(_step_references(data), 1.)
        for refs in (b"#4", b"#5,#3,#4", b"#3,#4,#5", b"#3,#3,#4", b"#3,#003,#4",
                     b"#3,#9", b"#9,#4"):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                _step_references(data.replace(b"#3,#4", refs))
        for old, new in ((b"((#3))", b"((#5))"), (b"(#9),#2", b"(#9),#8"),
                         (b"(#9),#2", b"(#9),$"), (b"(#9),#2", b"(#9),#12"),
                         (b"((#3,#4))", b"((#3)) GLOBAL_UNIT_ASSIGNED_CONTEXT((#4))"),
                         (b"GLOBAL_UNIT_ASSIGNED_CONTEXT((#3,#4))", b""),
                         (b".RADIAN.", b".METRE."),
                         (b".MILLI.,.METRE.)", b".MILLI.,.METRE.) SI_UNIT($,.METRE.)")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                _step_references(data.replace(old, new))


@unittest.skipIf(np is None, "NumPy unavailable")
class BoxMesh(unittest.TestCase):
    def setUp(self):
        self.x, self.t, _ = generate(BOX, dict(divisions=[4, 2, 2]))

    def mapped(self, *, loads=None, interfaces=None, supports=None, connections=None):
        return map_model(self.x, self.t, supports or [], connections or [],
                         [TIP] if interfaces is None else interfaces,
                         [LOAD] if loads is None else loads)

    def test_refined_box_centroid_and_explicit_round_trip(self):
        x, t, info = generate(BOX, dict(divisions=[4, 2, 2],
                                         refine=dict(axis="x", range_mm=[-2, 1], factor=3)))
        np.testing.assert_allclose(np.unique(x[:, 0]), [-5, -2, -1, 0, 1, 4, 7])
        self.assertEqual((len(x), len(t)), (63, 144))
        a, b, c, d = x[t].transpose(1, 0, 2)
        volumes = ((b-a)*np.cross(c-a, d-a)).sum(axis=1)/6
        self.assertTrue((volumes > 0).all())
        self.assertAlmostEqual(volumes.sum(), 12*6*4)
        np.testing.assert_allclose(volumes @ x[t].mean(axis=1)/volumes.sum(), [1, 5, 1])
        self.assertEqual(info["refinement"]["slabs"], 1)
        y, cells, metrics = generate(dict(kind="tet4", nodes_mm=x.tolist(), tets=t.tolist()), {})
        np.testing.assert_array_equal(y, x)
        np.testing.assert_array_equal(cells, t)
        self.assertEqual(metrics["min_mean_ratio"], info["min_mean_ratio"])
        other = dict(BOX, size_mm=[12., 6., 4.])
        _, _, coarse = generate(other, dict(divisions=[1, 1, 1]))
        self.assertEqual(coarse["geometry_properties"], info["geometry_properties"])
        for report in (info, metrics):
            props = report["geometry_properties"]
            self.assertAlmostEqual(props["volume_mm3"], 288)
            np.testing.assert_allclose(props["centroid_mm"], [1, 5, 1])
            np.testing.assert_allclose(props["inertia_mm5"], np.diag([1248, 3840, 4320]), atol=1e-10)

    def test_tet_volume_moments_in_world_axes(self):
        vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 2, 0], [0, 0, 3]])
        # Right tetrahedron with unit volume. Products of inertia about
        # the centroid have sign opposite to the central coordinate products.
        expected = np.array([[39, 2, 3], [2, 30, 6], [3, 6, 15]])/80
        rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
        for r, shift in ((np.eye(3), np.zeros(3)), (rotation, np.array([5e7, -4e7, 1e6]))):
            v = vertices @ r.T + shift
            _, _, info = generate(dict(kind="tet4", nodes_mm=v.tolist(), tets=[[0, 1, 2, 3]]), {})
            props = info["geometry_properties"]
            self.assertAlmostEqual(props["volume_mm3"], 1)
            np.testing.assert_allclose(props["centroid_mm"]-shift, r @ [.25, .5, .75])
            inertia = np.array(props["inertia_mm5"])
            np.testing.assert_array_equal(inertia, inertia.T)
            np.testing.assert_allclose(inertia, r @ expected @ r.T, atol=1e-13)

    def test_reject_invalid_refinement_and_budget(self):
        mesh = dict(divisions=[4, 2, 2])
        for bad in (dict(divisions=[1000]*3), dict(divisions=[1, True, 3]),
                    dict(mesh, refine=dict(axis="x", range_mm=[3, 5], factor=1)),
                    dict(mesh, refine=dict(axis="y", range_mm=[0, 10], factor=2)),
                    dict(mesh, unknown=False)):
            with self.subTest(mesh=bad), self.assertRaises(ValueError):
                generate(BOX, bad)
        for size in ([1, 1, 0], [1, 1, float("inf")], [2, 3], [1, 1, True]):
            with self.subTest(size=size), self.assertRaises(ValueError):
                generate(dict(BOX, size_mm=size), mesh)

    def test_inverted_unused_collapsed_overlapping_and_pinched_meshes(self):
        v = [[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]]
        inner = [[1, 1, 1], [2, 1, 1], [1, 2, 1], [1, 1, 2]]
        t = [[0, 1, 2, 3]]
        for nodes, cells in ((v, [[0, 2, 1, 3]]), (v, t+t), (v, [[0, 1, 2, 4]]),
                             (v, [[False, 1, 2, 3]]), (v+[[1, 1, 1]], t),
                             (v[:3]+[[1, 1, 0]], t), (v[:3]+[[0, 0, 1e-12]], t),
                             (v+inner, t+[[4, 5, 6, 7]]),
                             (v+[[-1, 0, 0], [0, -1, 0], [0, 0, -1]], t+[[0, 5, 4, 6]])):
            with self.subTest(nodes=nodes, cells=cells), self.assertRaises(ValueError):
                generate(dict(kind="tet4", nodes_mm=nodes, tets=cells), {})

    def test_area_quadrature_and_support_axes(self):
        support = dict(patch=dict(axis="x", value_mm=-5), axes="yz")
        fixed, _, f, info = self.mapped(supports=[support])
        np.testing.assert_array_equal(fixed[:, 1], self.x[:, 0] == -5)
        np.testing.assert_array_equal(fixed[:, 2], fixed[:, 1])
        self.assertFalse(fixed[:, 0].any())
        self.assertEqual(info["interfaces"][0]["area_mm2"], 24)
        # Eight equal triangles of area 3, integral of each shape function 1.
        tip = self.x[:, 0] == 7
        np.testing.assert_allclose(f[0, tip, 0], [20, 30, 10, 30, 60, 30, 10, 30, 20])
        np.testing.assert_allclose(f[0, ~tip], 0)
        # Pure My = 32 N mm, rectangular I_y = 32 mm^4. Linear traction
        # sigma_x = z-1 gives -1.5 and -1 N on the two lower corner triangles.
        _, _, couple, _ = self.mapped(loads=[dict(LOAD, force_N=[0]*3, moment_Nm=[0, .032, 0])])
        self.assertAlmostEqual(couple[0, tip, 0][0], -2.5)
        self.assertAlmostEqual(couple[0, tip, 0][-1], 2.5)
        np.testing.assert_allclose(couple[0, :, 1:], 0, atol=1e-13)

    def test_eccentric_wrench_and_time_ordered_superposition(self):
        first = dict(LOAD, point_m=[.008, .001, -.003], force_N=[72, -6, 100],
                     moment_Nm=[.11, -.28, .13])
        second = dict(LOAD, interface="top", force_N=[0, 0, 0], moment_Nm=[.02, .009, .1])
        top = dict(TIP, interface="top", patch=dict(face="z_max"))
        rows = [first, second, dict(second, time_s=.04), dict(first, time_s=.04)]
        _, _, f, info = self.mapped(interfaces=[TIP, top], loads=rows)
        self.assertEqual(info["time_s"], [0, .04])
        # Reference about world origin: [8,1,-3] cross [72,-6,100] +
        # [110,-280,130] + [20,9,100] = [212,-1287,110] N mm.
        for nodal in f:
            np.testing.assert_allclose(nodal.sum(axis=0), [72, -6, 100], atol=1e-11)
            np.testing.assert_allclose(np.cross(self.x, nodal).sum(axis=0),
                                       [212, -1287, 110], atol=1e-11)
        json.dumps(info, allow_nan=False)

    def test_partial_patch_and_ground_stiffness(self):
        patch = dict(face="x_max", window_mm=[[7, 2, -1], [7, 5, 3]])
        link = dict(patch=patch, direction=[1, 0, 0], k_N_mm=987., gap_mm=.003)
        for n in (2, 4):
            x, t, _ = generate(BOX, dict(divisions=[4, n, n]))
            _, links, _, info = map_model(x, t, [], [link], [TIP], [LOAD])
            self.assertAlmostEqual(sum(r["k_N_mm"] for r in links), 987)
            self.assertTrue(all(r["other"] is None and r["gap_mm"] == .003 for r in links))
            self.assertEqual(len(links), (n//2+1)*(n+1))
            self.assertAlmostEqual(info["connections"][0]["area_mm2"], 12)

    @unittest.skipUnless(find_spec("scipy"), "SciPy unavailable")
    def test_axial_links_and_mismatched_pairs(self):
        link = dict(patch=dict(face="x_max"), other_patch=dict(face="x_min"),
                    direction=[-1, 0, 0], k_N_mm=350.)
        _, links, _, _ = self.mapped(connections=[link])
        self.assertAlmostEqual(sum(r["k_N_mm"] for r in links), 350)
        self.assertTrue(all(r["gap_mm"] is None for r in links))
        for r in links:
            np.testing.assert_allclose(self.x[r["node"]]-self.x[r["other"]], [12, 0, 0])
        for change in (dict(direction=[0, 0, 1]), dict(other_patch=dict(face="y_max")),
                       dict(other_patch=dict(face="x_max"))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.mapped(connections=[dict(link, **change)])

    def test_reject_unmatched_patches_and_invalid_links(self):
        for patch in (dict(face="x_mid"), dict(axis="x", value_mm=-2),
                      dict(axis="z", value_mm=1), dict(face="z_max", tol=1),
                      dict(face="x_max", window_mm=[[7, 2, 0], [7, 2, 1]])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.mapped(interfaces=[dict(TIP, patch=patch)])
        link = dict(patch=TIP["patch"], direction=[1, 0, 0], k_N_mm=100.)
        for bad in (dict(link, direction=[2, 0, 0]), dict(link, gap_mm=-1),
                    dict(link, k_N_mm=0), dict(link, gap_mm=True)):
            with self.subTest(link=bad), self.assertRaises(ValueError):
                self.mapped(connections=[bad])
        with self.assertRaises(ValueError):
            self.mapped(supports=[dict(patch=TIP["patch"], axes="xx")])

    def test_reject_malformed_or_stale_loads(self):
        pin = "a"*64
        self.mapped(loads=[dict(LOAD, input_sha256=pin)])
        for change in (dict(body="wrong"), dict(interface="tip"), dict(frame="body"),
                       dict(units=dict(LOAD["units"], moment="N*mm")), dict(force_N=[True, 2, 3]),
                       dict(point_m=[1, 2]), dict(time_s=float("nan")), dict(power_W=0),
                       dict(input_sha256="1"), dict(input_sha256=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.mapped(loads=[dict(LOAD, **change)])
        for rows in ([], [LOAD, LOAD], [LOAD, dict(LOAD, time_s=-1)],
                     [LOAD, dict(LOAD, time_s=1, input_sha256=pin)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.mapped(loads=rows)
        other = dict(TIP, interface="other")
        for faces, rows in (([TIP, TIP], [LOAD, LOAD]), ([TIP, other], [LOAD, LOAD]),
                            ([TIP, other], [LOAD]),
                            ([TIP, other], [LOAD, dict(LOAD, interface="other", time_s=1)]),
                            ([TIP, dict(other, body="opposite")],
                             [LOAD, dict(LOAD, interface="other", body="opposite")])):
            with self.subTest(interfaces=faces, rows=rows), self.assertRaises(ValueError):
                self.mapped(interfaces=faces, loads=rows)


@unittest.skipUnless(np is not None and find_spec("gmsh"), "Gmsh and NumPy required")
class NativeMesh(unittest.TestCase):
    def test_offset_bore_exact_centroid_and_inertia(self):
        # Subtract a unit-radius cylinder centered 2 mm left and 1 mm below
        # the box center. Shift both contributions to the remaining centroid.
        removed = 4*pi
        volume = 288-removed
        arm = np.array([-2, -1, 0])
        centroid = [1, 5, 1]-removed/volume*arm
        inertia = np.diag([1248., 3840., 4320.])-removed*np.diag([19/12, 19/12, .5])
        inertia -= 288*removed/volume*(5*np.eye(3)-np.outer(arm, arm))
        for shift in (np.zeros(3), np.array([1e6, -1e6, 5e5])):
            solid = dict(BOX, kind="holed_box", radius_mm=1,
                         origin_mm=(BOX["origin_mm"]+shift).tolist(),
                         hole_xy_mm=([-1, 4]+shift[:2]).tolist())
            _, _, result = generate(solid, dict(size_mm=1.5))
            geom = result["geometry_properties"]
            self.assertAlmostEqual(geom["volume_mm3"], volume, places=6)
            np.testing.assert_allclose(geom["centroid_mm"]-shift, centroid, atol=1e-8)
            np.testing.assert_allclose(geom["inertia_mm5"], inertia, rtol=1e-10, atol=1e-8)

    def test_true_step_replay_units_sha_and_refinement(self):
        demo = Path(__file__).resolve().parents[1]/"examples/fem3d/step_demo.py"
        build = runpy.run_path(str(demo))["build"]
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)/"model"
            build(folder)
            data = (folder/"coupon.step").read_bytes()
            spec = json.loads((folder/"step.json").read_bytes())
            with self.assertRaises(FileExistsError):
                build(folder)
        geometry = spec["geometry"]
        self.assertEqual(geometry["sha256"], sha256(data).hexdigest())
        m = spec["meshes"][-1]
        x, cells, info = generate(geometry, m, data)
        y, more, copy = generate(geometry, m, data)
        np.testing.assert_array_equal(x, y)
        np.testing.assert_array_equal(cells, more)
        self.assertEqual(info, copy)
        self.assertEqual(info["step_length_unit_mm"], 1.)
        volume = 40*10*8-pi*2**2*8
        self.assertAlmostEqual(info["cad_volume_mm3"], volume, places=6)
        props = info["geometry_properties"]
        np.testing.assert_allclose(props["centroid_mm"], [20, 5, 4])
        inertia = np.diag([164., 1664., 1700.])*3200/12 - 32*pi*np.diag([76/12, 76/12, 2])
        np.testing.assert_allclose(props["inertia_mm5"], inertia, atol=1e-8)
        rewritten = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", b"2000-01-02T03:04:05",
                           data, count=1)
        changed = dict(kind="step", sha256=sha256(rewritten).hexdigest())
        _, _, coarse = generate(changed, spec["meshes"][0], rewritten)
        self.assertNotEqual(info["elements"], coarse["elements"])
        self.assertEqual(props, coarse["geometry_properties"])
        self.assertLess(info["volume_error_fraction"], .01)
        self.assertGreater(info["refinement"]["elements"], 0)
        self.assertLess(info["refinement"]["mean_edge_mm"],
                        info["refinement"]["outside_mean_edge_mm"])
        fixed, _, f, mapping = map_model(x, cells, spec["supports"], spec["connections"],
                                          spec["interfaces"], spec["loads"])
        self.assertAlmostEqual(mapping["interfaces"][0]["area_mm2"], 80.)
        np.testing.assert_allclose(f[0].sum(axis=0), [800, 0, 0], atol=1e-9)
        self.assertTrue(fixed.any())
        with self.assertRaises(ValueError):
            generate(geometry, m, data+b" ")
        # Preserve the digest binding while breaking a real reference. Some
        # CAD readers would silently import at a default length scale.
        missing = re.sub(rb"#\d+(\s*=\s*\(\s*GEOMETRIC_REPRESENTATION_CONTEXT\s*\(3\))",
                         rb"#9999999\1", data, count=1)
        if missing == data:
            missing = re.sub(rb"#\d+(\s*=\s*)", rb"#9999999\1", data)
        geo = dict(kind="step", sha256=sha256(missing).hexdigest())
        with self.assertRaisesRegex(ValueError, "STEP entity"):
            generate(geo, m, missing)
        # Same numeric STEP coordinates declared in metres must scale by 1000.
        if b".MILLI.,.METRE." in data:
            metres = data.replace(b".MILLI.,.METRE.", b"$,.METRE.")
            geo = dict(kind="step", sha256=sha256(metres).hexdigest())
            _, _, result = generate(geo, dict(size_mm=3000), metres)
            self.assertEqual(result["step_length_unit_mm"], 1000.)
            self.assertAlmostEqual(result["cad_volume_mm3"]/(1e9*volume), 1)
            np.testing.assert_allclose(np.array(result["geometry_properties"]["inertia_mm5"])/1e15,
                                       inertia, atol=1e-8)
        unit = (rb"(#[0-9]+\s*=\s*)\(\s*LENGTH_UNIT\(\)\s*NAMED_UNIT\(\*\)\s*"
                rb"SI_UNIT\(\.MILLI\.,\.METRE\.\)\s*\);")
        inch = re.sub(unit, rb"""\1(CONVERSION_BASED_UNIT('INCH',#9001) LENGTH_UNIT() NAMED_UNIT(#9002));
            #9001=LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4),#9003);
            #9002=DIMENSIONAL_EXPONENTS(1.,0.,0.,0.,0.,0.,0.);
            #9003=(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.));""", data, count=1)
        if inch != data:
            geo = dict(kind="step", sha256=sha256(inch).hexdigest())
            _, _, result = generate(geo, dict(size_mm=76.2), inch)
            self.assertEqual(result["step_length_unit_mm"], 25.4)
            self.assertAlmostEqual(result["cad_volume_mm3"]/(25.4**3*volume), 1)
            np.testing.assert_allclose(np.array(result["geometry_properties"]["inertia_mm5"])/25.4**5,
                                       inertia, atol=1e-8)

    def test_parametric_bore_and_negative_inputs(self):
        solid = dict(BOX, kind="holed_box", radius_mm=1.5, hole_xy_mm=[1, 5])
        _, _, info = generate(solid, dict(size_mm=1.5))
        self.assertAlmostEqual(info["cad_volume_mm3"], 12*6*4-pi*1.5**2*4, places=6)
        for geo, mesh in ((dict(solid, radius_mm=3), dict(size_mm=2)),
                          (solid, dict(size_mm=.001)),
                          (solid, dict(size_mm=2, refine=dict(center_mm=[0]*3,
                                                              radius_mm=3, size_mm=2)))):
            with self.subTest(geo=geo, mesh=mesh), self.assertRaises(ValueError):
                generate(geo, mesh)
        for data in (b"not a STEP file", b"ISO-10303-21; END-ISO-10303-21;"):
            with self.assertRaises(ValueError):
                generate(dict(kind="step", sha256=sha256(data).hexdigest()), dict(size_mm=2), data)
