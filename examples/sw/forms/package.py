"""Check a set of form dimensions, or seal a project for one controlled operation."""
import argparse
import json
import math
from pathlib import Path
import runpy

common = runpy.run_path(str(Path(__file__).resolve().parents[1] / "retrofit/change_set.py"))
need, digest, ordinary, scan, decode = (common[k] for k in ("need", "digest", "ordinary", "scan", "decode"))
MODES = BUILD, DRAW, VERIFY = ("form-build", "form-draw", "form-verify")
SPEC = "dimensions.json"
PARTS = [n + ".SLDPRT" for n in ("Bend", "Thread", "Loft", "Skin")]
SHEET = "Forms.SLDDRW"
MODELS = set(PARTS) | {SPEC}
FULL = MODELS | {SHEET, "Forms.pdf"}
INPUTS = {BUILD: {SPEC}, DRAW: MODELS, VERIFY: FULL}
OUTPUTS = {BUILD: MODELS, DRAW: FULL, VERIFY: FULL}
LIMITS = dict(bend_in=(25, 65), bend_out=(20, 55), bend_radius=(14, 32), bend_diameter=(6, 14),
              thread_diameter=(16, 26), thread_pitch=(2, 4), loft_length=(65, 130),
              loft_offset=(5, 18), skin_length=(65, 130), skin_offset=(5, 18))


def dimensions(path):
    need(0 < path.stat().st_size <= 2048, "invalid dimensions file size")
    q = decode(path.read_bytes())
    need(type(q) is dict and set(q) == set(LIMITS), "supply exactly the ten dimensions in mm")
    for name, (low, high) in LIMITS.items():
        x = q[name]
        need(type(x) in (int, float) and low <= x <= high and round(x, 1) == x,
             f"{name} must be {low} through {high} mm in 0.1 mm steps")
    return q


def predict(q):
    radius, diameter, pitch = q["bend_radius"], q["bend_diameter"], q["thread_pitch"]
    length = q["bend_in"] + q["bend_out"] + math.pi*radius/2
    return dict(bend_path_mm=length, bend_volume_mm3=math.pi*diameter**2*length/4,
                bend_span_mm=[q["bend_in"]+radius+diameter/2, q["bend_out"]+radius+diameter/2, diameter],
                thread_length_mm=8*pitch, ideal_thread_root_mm=q["thread_diameter"]-.8*pitch,
                loft_stations_mm=[0, q["loft_length"]/2, q["loft_length"]],
                skin_stations_mm=[0, q["skin_length"]/2, q["skin_length"]])


def encoded(mode, files):
    need(mode in MODES and set(files) == INPUTS[mode], "invalid forms inventory")
    return (json.dumps(dict(schema="MR-forms-1", operation=mode, files=files),
                       sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def approval(a):
    need(a.axis in MODES and a.controlled_local and not a.source and not a.intake and
         not a.drawings_from and a.lead_mm is None and a.change_set and a.manifest and a.expect_sha256,
         "supply only an approved set of form inputs")
    src, index, out = [p.absolute() for p in (a.change_set, a.manifest, a.out)]
    ordinary(index)
    need(index.stat().st_size <= 8192 and digest(index) == a.expect_sha256
         and out.resolve() == out and not out.exists() and not out.is_relative_to(src)
         and not src.is_relative_to(out), "wrong approval digest or output location")
    files = scan(src, INPUTS[a.axis])
    dimensions(src/SPEC)
    need(index.read_bytes() == encoded(a.axis, files), "reviewed input changed")
    return ["--axis", a.axis, "--source", str(out/"reviewed-copy")], files


def checks(a, out, files):
    return common["compare_copies"](a, out, files, INPUTS[a.axis])


def isolate(a, out, files):
    common["isolate"](a, out, files, validator=checks)


def check_output(mode, files, old):
    need(mode in MODES and set(files) == OUTPUTS[mode] and set(old) == INPUTS[mode]
         and all(files[k] == v for k, v in old.items()), "forms inputs or inventory changed")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("plan", *MODES))
    p.add_argument("path", type=Path)
    p.add_argument("index", nargs="?", type=Path)
    a = p.parse_args()
    if a.mode == "plan":
        need(a.index is None, "plan needs only a dimensions file")
        q = dimensions(a.path)
        print(json.dumps(dict(input_mm=q, prediction=predict(q), native_verified=False), indent=2))
        return
    src, index = a.path.absolute(), a.index
    need(index and not index.resolve().is_relative_to(src.resolve()), "keep the index outside the input")
    files = scan(src, INPUTS[a.mode])
    dimensions(src/SPEC)
    with index.open("xb") as stream:
        stream.write(encoded(a.mode, files))
    print(digest(index))


if __name__ == "__main__":
    main()
