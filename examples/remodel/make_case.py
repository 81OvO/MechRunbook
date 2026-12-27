"""Generate self-contained synthetic examples in a NEW directory, with real STEP hashes."""
from hashlib import sha256
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mechrunbook.remodel.brep import export
from mechrunbook.solid import kernel as k


def plate(radius=5, pitch=50, blind=True):
    blank = k.BRepPrimAPI_MakeBox(80, 60, 10).Shape()
    def tube(x, y, z, r, h):
        return k.make(dict(op="cylinder", origin=[x, y, z], radius=r, height=h), {})
    for x, y in [(10, 10), (10+pitch, 20)]:
        blank = k.BRepAlgoAPI_Cut(blank, tube(x, y, -1, 3, 12)).Shape()
    if blind:
        blank = k.BRepAlgoAPI_Cut(blank, tube(65, 40, 5, 3, 8)).Shape()
    blank = k.BRepAlgoAPI_Fuse(blank, tube(30, 15, 10, radius, 8)).Shape()
    cutter = k.make(dict(op="extrude", origin=[40, 40, -1], height=12, profile=[
        [-5, -4], [5, -4], dict(via=[9, 0], to=[5, 4]), [-5, 4], dict(via=[-9, 0], to=[-5, -4])]), {})
    return k.one_solid(k.BRepAlgoAPI_Cut(blank, cutter).Shape())


def make(folder):
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=False)

    def step(name, solids):
        blob = export(solids)
        (root/name).write_bytes(blob)
        return dict(file=name, sha256=sha256(blob).hexdigest())

    bed = k.make(dict(op="box", size=[90, 70, 5], origin=[-5, -5, -5]), {})
    source = step("fixture.stp", [plate(), bed])
    other = k.make(dict(op="transform", base="part", axis=[0, 1, 0], angle=90, shift=[100, 245, 0]),
                   {"part": plate(6.5)})
    donor = step("alternate.step", [other])

    def write(name, fragment):
        data = dict(schema=1, units="mm", source=source, **fragment)
        (root/(name+".json")).write_bytes((json.dumps(data, indent=2)+"\n").encode("utf-8"))

    for name in ("change", "ambiguous"):
        path = Path(__file__).with_name(name+"-operations.json")
        write(name, json.loads(path.read_text(encoding="utf-8")))
    old = dict(mount=dict(kind="plane", at_mm=[10, 20, 0], axis=[0, 0, -1]),
               primary=dict(kind="hole", at_mm=[10, 10, 0]), clock=dict(kind="hole", at_mm=[60, 20, 0]))
    new = dict(mount=dict(kind="plane", at_mm=[100, 265, -10], axis=[-1, 0, 0]),
               primary=dict(kind="hole", at_mm=[100, 255, -10]), clock=dict(kind="hole", at_mm=[100, 265, -60]))
    body = dict(contains_mm=[5, 24, 5])
    write("replace", dict(operations=[dict(op="replace", body=body, part=donor, datums=old,
                                           replacement_datums=new)],
                          references=[dict(id="service", body=body, feature=dict(kind="slot"))]))


if __name__ == "__main__":
    make(sys.argv[1])
