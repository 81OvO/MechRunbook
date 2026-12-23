"""Compare C# algebraic poses against the Python linkage reference, offline."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from math import dist, remainder
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from mechrunbook.api import digest
from mechrunbook.sw.linkage import plan, sample


def check(ok, message):
    if not ok:
        raise ValueError(message)


def request(name):
    return json.loads((ROOT / "examples" / "sw" / "linkage" / (name + ".json")).read_bytes())


def verify(exe, temp):
    good, rejected = [], []
    slider = plan(request("slider"))
    rocker = plan(request("rocker"))

    def invoke(case, spec, code):
        data = spec if isinstance(spec, str) else json.dumps(spec, allow_nan=False)
        path = temp / (case + ".json")
        path.write_bytes(data.encode())
        run = subprocess.run([str(exe), "--simulate", str(path), "--series"], stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=20)
        check(not run.stderr and run.returncode == code, (case, run.returncode, run.stderr, run.stdout[:500]))
        doc = json.loads(run.stdout)
        check(doc["status"] == ("SIMULATED" if code == 0 else "ERROR")
              and doc["cad_started"] is False and doc["motion_verified"] is False
              and doc["engineering_release"] is False, case)
        if code:
            rejected.append(dict(case=case, code=run.returncode, message=doc["error"]["message"]))
        return doc

    def compare(case, spec):
        result = invoke(case, spec, 0)
        slide = spec["mechanism"] == "slider_crank"
        output = "Slider" if slide else "Rocker"
        support = "Guide" if slide else "D"
        check(result["plan_sha256"] == spec["plan_sha256"] and result["design_dof"] == 1
              and result["client_drag_verified"] is False and result["fixed_part"] == "Base"
              and result["floating"] == ["Crank", "Rod", output], case + " header")
        check([(cmd["Joint"], cmd["Kind"]) for cmd in result["commands"]] == [
            ("O", "concentric"), ("O", "coincident"), ("A", "concentric"), ("A", "coincident"),
            (support, "concentric"), (support, "parallel" if slide else "coincident"),
            ("B", "concentric")], case + " overconstraint or missing support")
        check(result["checked_positions"] == len(result["samples"]) == 361, case + " samples")
        max_angle = max_position = 0
        for i, actual in enumerate(result["samples"]):
            expected = sample(spec, i)
            check(i == actual["phase_deg"] and actual["bodies"].keys() == expected["bodies"].keys(),
                  case + " phase or inventory mismatch")
            for key, pose in expected["bodies"].items():
                observed = actual["bodies"][key]
                position = dist(pose[:2], observed[:2])
                rotation = abs(remainder(observed[2] - pose[2], 360))
                check(position < 1e-8 and rotation < 1e-8, (case, key, i, position, rotation))
                max_angle, max_position = max(max_angle, rotation), max(max_position, position)
        good.append(dict(case=case, poses=361, plan_sha256=spec["plan_sha256"],
                         maximum_position_difference_mm=max_position,
                         maximum_rotation_difference_deg=max_angle,
                         maximum_closure_mm=result["maximum_closure_mm"]))

    compare("slider", slider)
    compare("rocker", rocker)
    changed = request("slider")
    changed["parameters"].update(crank=[1.25, "cm"], rod=[0.066, "m"])
    compare("scaled_slider", plan(changed))
    changed = request("rocker")
    changed["parameters"].update(crank=[15, "mm"], ground=[87, "mm"], rocker=[93, "mm"])
    compare("alternate_upper", plan(changed))
    invoke("stale_hash", dict(rocker, name="changed"), 2)
    invoke("duplicate_key", '{"status":"PLANNED",' + json.dumps(slider)[1:], 2)

    def reject(case, original, mutate):
        doc = deepcopy(original)
        mutate(doc)
        doc.pop("plan_sha256")
        doc["plan_sha256"] = digest(doc)
        invoke(case, doc, 2)

    reject("extra_fixed", slider, lambda d: d["joints"].append(dict(kind="fixed", part="Slider")))
    reject("base_swapped", rocker, lambda d: d["joints"][0].update(part="Crank"))
    reject("locked_phase", slider, lambda d: d["joints"][1].update(angle=0))
    reject("lost_guide", slider, lambda d: d["joints"].pop())
    reject("wrong_guide_axis", slider, lambda d: d["joints"][4].update(axis=[0, 1, 0]))
    reject("reversed_pivot", rocker, lambda d: d["joints"][2].update(axis=[0, 0, -1]))
    reject("lower_branch_override", rocker, lambda d: d.update(branch="lower"))
    reject("wrong_closure_center", rocker, lambda d: d["joints"][3].update(second_mm=[0, 0]))
    reject("wrong_output", rocker, lambda d: d["joints"][3].update(second="Base"))
    reject("extra_axial_lock", rocker, lambda d: d["joints"][3].update(axial_stop=True))
    reject("false_dof", slider, lambda d: d.update(design_dof=True))
    reject("false_verified", rocker, lambda d: d.update(motion_verified=True))
    reject("snapshot", slider, lambda d: d.update(mode="snapshot"))
    reject("angle_tolerance", rocker, lambda d: d.update(angle_tol_deg=90))
    reject("length_tolerance", slider, lambda d: d.update(length_tol_mm=25))
    reject("numeric_type", slider, lambda d: d["dimensions_mm"].update(crank=True))
    reject("slider_toggle", slider, lambda d: d["dimensions_mm"].update(rod=25))
    reject("four_bar_outer_toggle", rocker, lambda d: d["dimensions_mm"].update(ground=135))
    reject("four_bar_inner_toggle", rocker, lambda d: d["dimensions_mm"].update(ground=35))
    return dict(schema=1, status="TESTED", scope="offline C# and Python linkage comparison",
                positive=len(good), rejection=len(rejected), comparisons=good, rejected=rejected,
                executable_sha256=sha256(exe.read_bytes()).hexdigest(), cad_started=False,
                client_drag_verified=False, motion_verified=False, engineering_release=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preview", type=Path, help="trusted local LinkagePreview.exe build")
    exe = parser.parse_args().preview.resolve(strict=True)
    check(exe.name == "LinkagePreview.exe" and exe.is_file(), "expected a trusted build")
    with TemporaryDirectory() as temp:
        print(json.dumps(verify(exe, Path(temp)), indent=2))
