"""Offline contract regression tests. Run only with a trusted build of MatePreview.exe."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from mechrunbook.api import digest
from mechrunbook.sw.motion_plan import plan


def check(test, why):
    if not test:
        raise ValueError(why)


def load(name):
    path = ROOT/"examples"/"sw"/"motion"/(name+".json")
    return json.loads(path.read_bytes())


def run(exe, folder):
    examples = []
    rack = plan(load("rack"))

    def simulate(name, data, expected=0):
        file = folder/(name+".json")
        raw = data if isinstance(data, str) else json.dumps(data, allow_nan=False)
        file.write_bytes(raw.encode())
        res = subprocess.run([str(exe), "--simulate", str(file)], stdin=subprocess.DEVNULL,
                             timeout=15, capture_output=True)
        check(res.returncode == expected and not res.stderr, (name, res.returncode, res.stdout))
        result = json.loads(res.stdout)
        check(result["status"] == ("SIMULATED" if expected == 0 else "ERROR")
              and result["cad_started"] is False and result["motion_verified"] is False
              and result["engineering_release"] is False, name)
        if not expected:
            check(result["design_dof"] == 1 and result["plan_sha256"] == data["plan_sha256"], name)
            check(set(result["rates"]) == set(data["rates"]), name)
            for key, value in data["rates"].items():
                check(isclose(result["rates"][key], value, rel_tol=1e-12), name)
        examples.append(dict(case=name, code=res.returncode, result=result["status"],
                             detail=result.get("error", {}).get("message")))
        return result

    simulate("rotary", plan(load("rotary")))
    simulation = simulate("rack", rack)
    calls = [(s["Kind"], s["Part"], s["Parent"]) for s in simulation["commands"]]
    check(calls[:5] == [("fix", "Base", None)] + [("float", key, None)
          for key in ("Shaft", "Cam", "Wheel", "Rack")], "only ground fixed")
    check(calls[5:] == [
        ("concentric", "Shaft", "Base"), ("coincident", "Shaft", "Base"),
        ("limit_angle", "Shaft", "Base"), ("lock", "Cam", "Shaft"),
        ("concentric", "Wheel", "Base"), ("coincident", "Wheel", "Base"),
        ("gear", "Wheel", "Shaft"), ("concentric", "Rack", "Base"),
        ("parallel", "Rack", "Base"), ("rack_pinion", "Rack", "Wheel"),
        ("limit_distance", "Rack", "Base")], "unexpected mate recipe")
    for row, deg in zip(simulation["samples"], (0, -40, 40, 0), strict=True):
        check(row["input_deg"] == deg and row["relative_coordinates"]["Wheel"] == -2*deg
              and isclose(row["relative_coordinates"]["Rack"], -deg/9), "rate or endpoint mismatch")
    req = load("rack")
    req["parts"] = [{"id": "Pad", "kind": "rigid", "parent": "Foot"},
                    {"id": "Foot", "kind": "rigid", "parent": "Base"}] + req["parts"][::-1]
    attached = simulate("base_and_nested_rigid", plan(req))
    locks = [(x["Part"], x["Parent"]) for x in attached["commands"] if x["Kind"] == "lock"]
    check(locks.index(("Foot", "Base")) < locks.index(("Pad", "Foot")), "base order mismatch")
    req = load("rack")
    req.update(angle_tol_deg=1e-6, travel_deg=[-45, 45])
    req["parts"][-1]["pitch_mm_per_rev"] = -20
    simulate("signed_pitch_exact_limit", plan(req))
    req = load("rack")
    req["angle_tol_deg"] = 19.9999999999
    simulate("resolution_above_boundary", plan(req))
    simulate("snapshot", plan(load("snapshot")), 2)
    bad = deepcopy(rack)
    bad["name"] = "Changed"
    simulate("checksum", bad, 2)
    simulate("duplicate_field", '{"mode":"movable",'+json.dumps(rack)[1:], 2)

    def reject(name, fn):
        doc = deepcopy(rack)
        fn(doc)
        doc.pop("plan_sha256")
        doc["plan_sha256"] = digest(doc)
        simulate(name, doc, 2)

    reject("hidden_phase_lock", lambda x: x["mates"].append(dict(kind="fixed", part="Shaft")))
    reject("missing_stop", lambda x: x["mates"].pop())
    reject("wrong_rate", lambda x: x["rates"].update(Wheel=2))
    reject("wrong_dof", lambda x: x.update(design_dof=0))
    reject("verified_claim", lambda x: x.update(motion_verified=True))
    reject("resolution_boundary", lambda x: x.update(angle_tol_deg=20))
    reject("disconnected", lambda x: x["parts"][1].update(parent="Cam"))
    reject("base_gear", lambda x: x["parts"][2].update(parent="Base"))
    reject("rigid_to_wrong_parent", lambda x: x["mates"][3].update(parent="Base"))
    reject("mislabeled_limit", lambda x: x["mates"][-1].update(limits_mm=[-4, 4]))
    reject("hidden_fix", lambda x: x["parts"][0].update(fixed=True))
    reject("root_mismatch", lambda x: x["mates"][0].update(part="Rack"))
    reject("invalid_numeric_type", lambda x: x.update(length_tol_mm=True))

    def short_travel(doc):
        for item in (doc["parts"][-1], doc["mates"][-1]):
            item["limits_mm"] = [-4.444444444444444, 5]

    reject("exact_stroke_violation", short_travel)
    return dict(schema=1, status="TESTED", positive=sum(e["code"] == 0 for e in examples),
                rejection=sum(e["code"] == 2 for e in examples), cad_started=False,
                native_execution="NOT_RUN", motion_verified=False, engineering_release=False,
                simulator_sha256=sha256(exe.read_bytes()).hexdigest(), tests=examples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("simulator", type=Path)
    args = parser.parse_args()
    path = args.simulator.resolve(strict=True)
    check(path.is_file() and path.name == "MatePreview.exe", "expected trusted local MatePreview.exe")
    with tempfile.TemporaryDirectory() as temp:
        print(json.dumps(run(path, Path(temp)), indent=2))
