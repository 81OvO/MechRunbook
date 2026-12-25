"""Pin a five-bar project before drawing creation or relocation. No CAD imports."""
from pathlib import Path
import argparse
import json
import runpy

common = runpy.run_path(str(Path(__file__).resolve().parents[1] / "retrofit/change_set.py"))
need, digest, ordinary, scan = (common[k] for k in ("need", "digest", "ordinary", "scan"))
MODES = BUILD, DRAW, VERIFY = ("five-build", "five-draw", "five-verify")
DELIVERY = ISSUE, REOPEN = ("five-issue", "five-reopen")
OPERATIONS = MODES + DELIVERY
MODELS = {"FiveBar.SLDASM", "FiveRigid.SLDASM", "FiveDrive.SLDASM", "FiveFrame.SLDPRT",
          "CrankL.SLDPRT", "CrankR.SLDPRT", "CouplerL.SLDPRT", "CouplerR.SLDPRT"}
SHEET = "FiveBar.SLDDRW"
FULL = MODELS | {SHEET, "FiveBar.pdf"}
INPUTS = {BUILD: set(), DRAW: MODELS, VERIFY: FULL, ISSUE: set(), REOPEN: FULL}
OUTPUTS = {BUILD: MODELS, DRAW: FULL, VERIFY: FULL, ISSUE: FULL, REOPEN: FULL}


def encoded(mode, files):
    need(mode in (DRAW, VERIFY, REOPEN) and set(files) == INPUTS[mode], "invalid five-bar input")
    return (json.dumps(dict(schema="MR-five-1", operation=mode, files=files),
                       sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def approval(a):
    need(a.axis in OPERATIONS and a.controlled_local and not a.source and not a.intake and
         not a.drawings_from and a.lead_mm is None, "choose only a controlled five-bar operation")
    args = ["--axis", a.axis]
    if a.axis in (BUILD, ISSUE):
        need(all(x is None for x in (a.change_set, a.manifest, a.expect_sha256)), "unexpected build input")
        return args, {}
    need(a.change_set and a.manifest and a.expect_sha256, "supply independently reviewed five-bar inputs")
    src, index, out = [p.absolute() for p in (a.change_set, a.manifest, a.out)]
    ordinary(index)
    need(index.stat().st_size <= 8192 and digest(index) == a.expect_sha256
         and out.resolve() == out and not out.exists() and not out.is_relative_to(src)
         and not src.is_relative_to(out), "wrong approval digest or output location")
    files = scan(src, INPUTS[a.axis])
    need(index.read_bytes() == encoded(a.axis, files), "reviewed five-bar project changed")
    return args + ["--source", str(out/"reviewed-copy")], files


def checks(a, out, files):
    return common["compare_copies"](a, out, files, INPUTS[a.axis])


def isolate(a, out, files):
    common["isolate"](a, out, files, validator=checks)


def check_output(mode, files, old):
    need(mode in OPERATIONS and set(files) == OUTPUTS[mode] and set(old) == INPUTS[mode]
         and all(files[k] == v for k, v in old.items()), "five-bar copy, contents or inventory changed")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=(DRAW, VERIFY, REOPEN))
    p.add_argument("folder", type=Path)
    p.add_argument("index", type=Path)
    a = p.parse_args()
    src, index = a.folder.absolute(), a.index.absolute()
    need(not index.resolve().is_relative_to(src.resolve()), "keep the index outside the sealed project")
    files = scan(src, INPUTS[a.mode])
    with index.open("xb") as f:
        f.write(encoded(a.mode, files))
    print(digest(index))


if __name__ == "__main__":
    main()
