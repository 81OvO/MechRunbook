"""Deterministic, offline batch checks. No CAD, solver or file writes."""
import copy
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from mechrunbook.verification import solve, sweep


def check(ok, message):
    if not ok:
        raise ValueError(message)


def cli(op, spec, result, code):
    proc = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "verification", op, "-"],
                          cwd=ROOT, input=json.dumps(spec).encode(), capture_output=True, timeout=30)
    raw = json.loads(proc.stdout)
    check(proc.returncode == code and not proc.stderr and raw["status"] == result["status"] and
          all(raw[k] == v for k, v in result.items()), "CLI/API mismatch")


def batch():
    cases = []
    for name in ("engineering", "course", "impossible", "crossing"):
        spec = json.loads((HERE/(name+".json")).read_bytes())
        crossing = name == "crossing"
        result = (sweep if crossing else solve)(spec)
        cli("sweep" if crossing else "run", spec, result, int(name in ("impossible", "crossing")))
        cases.append([name, result])
    source = json.loads((HERE/"engineering.json").read_bytes())
    # Compare against an independent closed form for a transverse crossing.
    for i in range(1, 65):
        dx, offset = 19+i, (i % 8)-2
        dt = 7*i
        sample = {"schema": 1, "model": "linear_disks", "time_ms": [0, dt], "clearance_mm": .5,
                  "disks": [{"id": "a", "radius_mm": 1, "xy_mm": [[-dx, offset], [2*dx, offset]]},
                            {"id": "b", "radius_mm": 2, "xy_mm": [[0, 0], [0, 0]]}]}
        result = sweep(sample)
        row = result["pairs"][0]
        check(math.isclose(row["time_ms"], dt/3) and row["gap_mm"] == abs(offset)-3 and
              row["passed"] == (abs(offset) >= 3.5), "crossing oracle")
        cases.append([i, result])
    # Change load, diameter, material stiffness, catalog ids and cycle counts.
    for i in range(1, 49):
        spec = copy.deepcopy(source)
        item = spec["candidates"][1]
        item.update(id=f"SHAFT-{i}", d_mm=17+i/8, blank_mm=26)
        spec["candidates"] = [item]
        spec["prices"]["unit_fen"] = {item["id"]: 2000+7*i}
        spec["material"]["E_MPa"] = 185000+400*i
        spec["length_mm"] = 100+2*i
        b = spec["blocks"][0]
        b["cycles"] = i*20000
        b["b"]["T_Nmm"] = 65000+300*i
        d = item["d_mm"]-item["half_band_mm"]
        area = math.pi*d*d/4
        z = math.pi*d**3/32
        expected = math.sqrt((1000/area + 50000/z)**2 + 3*(b["b"]["T_Nmm"]/(2*z))**2)
        for mode in ("engineering", "course"):
            spec["mode"] = mode
            initial = copy.deepcopy(spec)
            result = solve(spec)
            entry, = result["candidates"]
            check(math.isclose(expected, entry["peak_vm_MPa"], rel_tol=1e-12) and spec == initial and
                  result == solve(copy.deepcopy(spec)), "section check or repeatability")
            if mode == "course":
                clean = {k: v for k, v in spec.items() if k != "prices"}
                check(result == solve(clean) and "cost" not in entry, "course data leak")
            else:
                check(entry["cost"]["total_fen"] == 2000+7*i, "quote mismatch")
            cases.append([i, result])
    counts = {k: sum(r["status"] == k for _, r in cases) for k in ("PASS", "FAIL")}
    raw = json.dumps(cases, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    return dict(cases=len(cases), cli_api=4, status_counts=counts, results_sha256=hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    print(json.dumps(batch(), sort_keys=True))
