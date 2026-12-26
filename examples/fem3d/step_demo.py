"""Create a synthetic STEP coupon and matching request in a new directory.

python -B examples/fem3d/step_demo.py work/coupon
python -B -m mechrunbook fem3d solve work/coupon/step.json --step work/coupon/coupon.step

The bore increases the local stress. The original stress limit is retained.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path


def build(folder):
    import gmsh

    if gmsh.isInitialized():
        raise ValueError("run this example outside any existing Gmsh session")
    request = json.loads(Path(__file__).with_name("axial.json").read_text(encoding="utf-8"))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    step = folder/"coupon.step"
    gmsh.initialize([], readConfigFiles=False, interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.SaveSession", 0)
        gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
        occ = gmsh.model.occ
        block = occ.addBox(0, 0, 0, 40, 10, 8)
        bore = occ.addCylinder(20, 5, -8, 0, 0, 24, 2)
        occ.cut([(3, block)], [(3, bore)])
        occ.synchronize()
        gmsh.write(str(step.resolve()))
    finally:
        gmsh.finalize()
    request.update(
        revision="coupon-bore-A",
        geometry=dict(kind="step", sha256=sha256(step.read_bytes()).hexdigest()),
        loads=request["loads"][:1], modes=0, repeats=None,
        watch_mm=[[15, 0, 0], [25, 10, 8]],
        meshes=[dict(size_mm=h, refine=dict(center_mm=[20, 5, 4], radius_mm=5, size_mm=s))
                for h, s in ((4, 2), (3, 1.5), (2.5, 1))])
    request["limits"]["minimum_frequency_Hz"] = None
    (folder/"step.json").write_text(json.dumps(request, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_directory", type=Path)
    build(parser.parse_args().new_directory)
