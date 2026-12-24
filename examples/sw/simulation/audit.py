"""Offline evidence review of one controlled Simulation benchmark. No CAD imports."""
import argparse
import json
import math
from pathlib import Path, PureWindowsPath
import re
import runpy

common = runpy.run_path(str(Path(__file__).resolve().parents[1]/"axis/audit.py"))
need, digest, decode = (common[k] for k in ("need", "digest", "decode"))
PART = "Cantilever.SLDPRT"
STUDIES = ("static", "frequency", "buckling")


def read(p):
    return decode(p.read_bytes())


def inventory(folder):
    found = {}
    for f in folder.iterdir():
        need(f.resolve(strict=True) == f and not f.is_symlink() and not f.is_junction(), "linked output")
        if f.is_dir():
            found.update({f.name+"/"+k: v for k, v in inventory(f).items()})
        else:
            need(f.is_file() and f.stat().st_nlink == 1, "irregular output")
            found[f.name] = digest(f)
    return found


class Session:
    NO_LEAD = True

    @staticmethod
    def output(operation, folder):
        files = inventory(folder)
        need(operation in ("simulation-probe", "simulation-solve") and set(files) == {PART}
             and (folder/PART).stat().st_size > 4096, "expected only the benchmark part")
        return files

    @staticmethod
    def inputs(root, data, before, checks, select):
        need(before["source_sha256"] == before["paired_parents"] == {} and before["change_sha256"] is None
             and checks["simulation_inputs"] is True, "unexpected input or installation change")
        hashes = read(root/"simulation-inputs.json")
        request, = select("simulation_load_request")
        module, = select("simulation_load")
        need(len(hashes) == 6 and all(re.fullmatch("[0-9a-f]{64}", v) for v in hashes.values())
             and request["hash"] == hashes[request["path"]] == hashes[module["module"]]
             and PureWindowsPath(request["path"]).name.lower() == "cosworks.dll"
             and module["code"] in (0, 2), "unexpected Simulation module")
        need(select("beam_check") == [dict(dimensions_mm=[20, 10, 300], volume_mm3=60000, faces=6)]*2
             and select("save") == [dict(file=PART, ok=True, e=0, w=0)]
             and select("open") == [dict(file=PART, e=0, w=0)]
             and select("close_doc") == [dict(title=PART)]*2 and len(select("rebuild")) == 2
             and all(v["ok"] is True and v["pending"] == 0 for v in select("rebuild")), "geometry or reopen")
        solve = data["operation"] == "simulation-solve"
        api, = select("simulation_api")
        need(api["version"] and select("simulation_ready") == [dict(count=0, solve=solve)]
             and select("simulation_end") == [data["simulation"]]
             and data["simulation"] == dict(api=api["version"], studies=3 if solve else 0, solved=solve),
             "wrong analysis scope")
        if not solve:
            need(not select("simulation_begin") and "analysis_sha256" not in data
                 and not (root/"lab/analysis").exists(), "unexpected studies")
            return
        base = root/"lab/analysis"
        need(select("save_studies") == [dict(ok=True, e=0, w=0)]
             and select("simulation_study_end") == [dict(study=k, status="PASS") for k in STUDIES]
             and inventory(base) == data["analysis_sha256"], "missing studies or changed output")
        for i, key in enumerate(STUDIES):
            result = read(base/(key+".json"))
            mesh = result["mesh"]
            solver = result["solver"]
            need(result["study"] == key and result["analysis_type"] == i and result["status"] == "PASS"
                 and all(v == 0 for v in result["api_codes"].values()) and solver["code"] == 0
                 and result["api_codes"]["RunAnalysis"] == result["api_codes"]["CreateMesh"] == 0
                 and mesh["quality"] == mesh["state"] == 1 and not mesh["failed"]
                 and mesh["nodes"] > 0 and mesh["elements"] > 0 and mesh["unit"] == 0
                 and math.isclose(mesh["size"], .004, rel_tol=1e-6)
                 and result["boundary"]["load_N"] == ([0, -100, 0], [0, 0, 0], [0, 0, -1000])[i]
                 and (base/(key+"-db")/("Cantilever-MR_"+key+".CWR")).stat().st_size > 0,
                 "solver evidence: "+key)
            for name in ("begin", "mesh", "material", "boundary", "solver", "run", "options"):
                need(select("simulation_"+name)[i] == dict(study=key, data=result[name]), "trace mismatch")
            for step in range(1, 2 if i == 0 else 4):
                field = result["field_"+str(step)]
                need(field["nodes"] == mesh["nodes"] and field["peak"] > 0
                     and field["rootPeak"] <= 1e-5*field["peak"]
                     and field["file"] == f"{key}-{step}.csv" and (base/field["file"]).stat().st_size > 0,
                     "incomplete nodal field")
            if i == 0:
                need(result["extrema"]["uy_mm"][1] < 0 and result["field_1"]["tip_mean_y"] < 0
                     and abs(result["reaction_N_Nm"][9]-100) < .2
                     and result["extrema"]["von_MPa"][3] == result["nodal_stress"]["maxVon"] > 0
                     and (base/"stress-field.json").is_file(), "static response")
            else:
                values = result["frequency_Hz" if i == 1 else "buckling_factor"]
                need(len(values) == 3 and all(math.isfinite(v) and v > 0 for v in values)
                     and sorted(values) == values, "invalid spectrum")


def audit(root, functional=False):
    root = root.absolute()
    need(root.is_dir() and root.resolve() == root, "regular run directory required")
    data, events, pid, report = common["_session"](root, None, None, None, functional, package=Session)
    if not functional:
        report = common["functional_exit"](root, read(root/"lab/supervisor.json"),
            read(root/"lab/worker.json"), read(root/"before.json"), read(root/"after.json"), events, False)
    return dict(report, operation=data["operation"], pid=pid, engineering_release=False,
                simulation=data["simulation"], evidence_sha256=digest(root/"lab/results.json"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("--functional", action="store_true", help="separately report a fully documented late access violation")
    args = p.parse_args()
    try:
        result = audit(args.run, args.functional)
    except (ValueError, KeyError, IndexError, TypeError, OSError, AttributeError, OverflowError) as exc:
        print(json.dumps(dict(status="ERROR", error=str(exc))))
        raise SystemExit(2)
    print(json.dumps(result, allow_nan=False))

