"""Offline unit and rejection checks. These fixtures are not solver evidence."""
from pathlib import Path
from tempfile import TemporaryDirectory
import math
import unittest

from axis_plant import CASES, encode, prepare, read, reduce_mechanism
from verify_axis import COLUMNS, compare, verify, verify_case


def fixture(lead):
    rotating = [dict(id=stem, file=stem+".SLDPRT", motion="rotary", mass_kg=.3, inertia_kg_m2=j,
                     diameter_mm=24, length_mm=length)
                for stem, j, length in (("BallScrew", .000012, 250), ("MotorShaft", .000003, 50),
                                        ("Coupling", .000005, 32))]
    linear = [dict(id=stem+str(i), file=stem+".SLDPRT", motion="linear", mass_kg=.4)
              for i, stem in enumerate(("Table","BallNut","Slider","Slider"))]
    def pose(theta=0, z=0):
        c, s = math.cos(theta), math.sin(theta)
        return [c,s,0,-s,c,0,0,0,1,0,0,z,1,0,0,0]
    parts = rotating+linear
    for p in parts:
        mass = p["mass_kg"]
        p.setdefault("length_mm", 10)
        p.setdefault("inertia_kg_m2", .000001)
        p.update(pose=pose(), dimensions_mm=[24,24,p["length_mm"]], density_kg_m3=7800,
                 body_properties_si=[0,0,0,mass/7800,0,mass,0,0,p["inertia_kg_m2"]])
    rows = [dict(segment=0, step="initial", input_pose=pose(), output_pose=pose()),
            dict(segment=1, step="rebuilt", input_pose=pose(math.pi/2), output_pose=pose(z=lead/4000))]
    mates = [dict(type=17, name="Screw", refs=["BallScrew","BallNut1"]), dict(type=3), dict(type=5)]
    m = dict(assembly="Test.SLDASM", axis="Z", pitch_mate="Screw", lead_mm_rev=lead, mates=mates,
             min_mm=-50, max_mm=50, angle_deg=90, travel_mm=lead/4, parts=parts)
    return {"mechanism": m, "Test.SLDASM_motion": rows}


def synth(sw, root, case):
    """Use translating mass and exact constant-force segments as a test double."""
    f = root / case
    prepare(sw, f, case)
    plant = reduce_mechanism(sw)
    r = plant["m_per_rad"]
    dt, closed = CASES[case]
    csv = [",".join(COLUMNS)]
    req = [" A.R3 test double", "! screw_axis", "1 M_KGS_N_RACA 1.0", "1 5 0 0 0"]
    x = v = sense = old = current = prev = 0.
    last = (0.,0.)
    a = math.exp(-dt/.002)
    for k in range(round(.9/dt)+1):
        ms = round(k*dt*10000)/10
        target = 0 if ms < 20 else .003 if ms < 250 else -.002
        enabled = int(closed or ms < 500)
        ext = -40 if 500 <= ms < 600 else 0
        speed = (sense-old)/dt
        volts = enabled * max(-12, min(12, 2*(target-sense)/r - (.018/r)*speed))
        current = a*current + (1-a)*(volts - speed*.05/r)/2
        torque = current*.05
        new = (torque,ext)
        events = [(k*dt,new)]
        if new != last:
            events.insert(0,(k*dt-dt/100,last))
        for t, (u,load) in events:
            h = t-prev
            acc = (u/r+load)/plant["equivalent_kg"]
            v1 = v+h*acc
            x += h*(v+v1)/2
            v = v1
            prev = t
            req.extend([f"{t:.5E}",f"{x:.5E} {u/r:.5E} {load:.5E} 0 0 0"])
        csv.append(",".join(map(str,(k*dt,target,x,sense,speed,x/r,speed/r,volts,current,torque,
                                     ext,torque/r,ext,enabled))))
        old,sense,last = sense,x,new
    (f/"samples.csv").write_text("\n".join(csv),encoding="ascii")
    (f/"model/screw_axis.req").write_text("\n".join(req),encoding="ascii")


class AxisTest(unittest.TestCase):
    def test_reduction_and_sign(self):
        p = reduce_mechanism(encode(fixture(-4)))
        self.assertAlmostEqual(p["m_per_rad"],-.004/math.tau)
        self.assertAlmostEqual(p["equivalent_kg"],1.6+2e-5*(math.tau/.004)**2)
        self.assertEqual(p["measured_mm_rev"],-4)

    def test_rejects_missing_native_evidence(self):
        doc = fixture(4)
        doc["mechanism"]["mates"][0]["refs"][1] = "Coupling"
        with self.assertRaises(ValueError):
            reduce_mechanism(encode(doc))
        doc = fixture(4)
        doc["Test.SLDASM_motion"][1]["output_pose"][11] *= -1
        with self.assertRaises(ValueError):
            reduce_mechanism(encode(doc))
        doc = fixture(4)
        doc["mechanism"]["parts"][0]["body_properties_si"][8] *= 1.1
        with self.assertRaises(ValueError):
            reduce_mechanism(encode(doc))

    def test_malformed_sources(self):
        for patch in (dict(lead_mm_rev=True),dict(travel_mm=-1),dict(angle_deg=0),dict(max_mm=1),
                      dict(min_mm=0),dict(axis="A"),dict(parts=[])):
            doc = fixture(4)
            doc["mechanism"].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                reduce_mechanism(encode(doc))
        for patch in (dict(id="Coupling"),dict(inertia_kg_m2=.2),dict(motion="fixed"),
                      dict(mass_kg=0),dict(length_mm=-1),dict(file="Unknown.SLDPRT")):
            doc = fixture(4)
            doc["mechanism"]["parts"][0].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                reduce_mechanism(encode(doc))
        with self.assertRaises(ValueError):
            reduce_mechanism(b'{"mechanism":0,"mechanism":1}')

    def test_two_leads_and_modes(self):
        summaries = []
        for lead in (4,-5):
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                sw = encode(fixture(lead))
                for case in CASES:
                    synth(sw,root,case)
                summaries.append(verify(sw,root))
                self.assertFalse(summaries[-1]["provenance_verified"])
                self.assertGreater(summaries[-1]["cases"]["cut"]["peak_disturbance_error_mm"],.9)
        result = compare(*summaries)
        self.assertLess(result["variant_minus_base"]["cut"]["terminal_mm"],-.5)
        with self.assertRaises(ValueError):
            compare(summaries[0],summaries[0])

    def test_altered_records(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root/"closed"
            sw = encode(fixture(4))
            synth(sw, root, "closed")
            def reject(path, data):
                file = f/path
                old = read(file)
                file.write_bytes(data)
                try:
                    with self.assertRaises(ValueError):
                        verify_case(sw,f,"closed")
                finally:
                    file.write_bytes(old)
            with self.assertRaises(ValueError):
                verify_case(encode(fixture(5)),f,"closed")
            for path in ("plant.json","config.json","model/screw_axis.adm"):
                reject(path, read(f/path)+b"\n")
            rows = read(f/"samples.csv").splitlines()
            for i in range(len(COLUMNS)):
                fields = rows[101].split(b",")
                fields[i] = b"1.5"
                with self.subTest(column=COLUMNS[i]):
                    reject("samples.csv",b"\n".join(rows[:101]+[b",".join(fields)]+rows[102:]))
            path = "model/screw_axis.req"
            req = read(f/path).splitlines()
            for i, row in ((2,b"1 WRONG 1.0"),(44,b"0.02"),(47,b"1 2 3 0 0 0"),
                           (49,b"0 0 0 0 1 0"),(51,b"nan 0 0 0 0 0")):
                reject(path,b"\n".join(req[:i]+[row]+req[i+1:]))
            reject(path,b"\n".join(req[:-2]))
            reject(path,b"\n".join(req+req[-2:]))


if __name__ == "__main__":
    unittest.main()
