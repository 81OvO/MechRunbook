"""Strict, content-addressed input to an isolated drive migration."""
import hashlib
import json
from pathlib import Path
import runpy
import re
import shutil
import stat

base = runpy.run_path(str(Path(__file__).resolve().parents[1]/"axis/audit.py"))
need, digest, decode = (base[k] for k in ("need", "digest", "decode"))
MODES = ("retrofit", "retrofit-draw", "retrofit-verify")
OLD = {"ServoMotor.SLDPRT", "MotorShaft.SLDPRT"}
NEW = {"DriveHousing.SLDPRT", "DriveRotor.SLDPRT"}
MODELS = (base["MODELS"] - OLD) | NEW
SHEETS = MODELS | base["DRAWINGS"]
FULL = SHEETS | base["PDFS"]
INPUTS = dict(zip(MODES, (base["COMPLETE"] | {"housing.step", "rotor.step", "fit.json"},
                          SHEETS | {"fit.json"}, FULL | {"fit.json"})))
OUTPUTS = dict(zip(MODES, (SHEETS, FULL, FULL)))


def ordinary(p, directory=False):
    info = p.lstat()
    need(p.is_absolute() and p.resolve(strict=True) == p and
         not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
         and (stat.S_ISDIR(info.st_mode) if directory else
              stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 64 << 20),
         "expected an independent regular local copy")
    if p.drive:
        need(re.fullmatch("[A-Za-z]:", p.drive), "local volume required")


def scan(folder, names):
    ordinary(folder, True)
    need({p.name for p in folder.iterdir()} == set(names), "unexpected or missing file")
    result = {}
    for name in sorted(names):
        p = folder/name
        ordinary(p)
        result[name] = digest(p)
    return result


def description(mode, lead, files):
    return {"schema": "MR-change-1", "operation": mode, "lead_mm_rev": lead, "files": files}


def encoded(mode, lead, files):
    return (json.dumps(description(mode, lead, files), sort_keys=True, allow_nan=False,
                       separators=(",", ":"))+"\n").encode("ascii")


def approval(a):
    need(a.axis in MODES and a.change_set and a.manifest and a.expect_sha256 and a.controlled_local
         and not a.intake and not a.source and not a.drawings_from and .5 <= a.lead_mm <= 20,
         "supply only a pinned, separately reviewed change set")
    src, index, out = [p.absolute() for p in (a.change_set, a.manifest, a.out)]
    ordinary(index)
    need(index.stat().st_size <= 8192 and digest(index) == a.expect_sha256
         and out.resolve() == out and not out.exists() and not out.is_relative_to(src)
         and not src.is_relative_to(out), "wrong approval digest or output location")
    files = scan(src, INPUTS[a.axis])
    need(index.read_bytes() == encoded(a.axis, a.lead_mm, files), "change set differs from approval")
    return ["--axis", a.axis, "--lead-mm", str(a.lead_mm), "--source", str(out/"reviewed-copy")], files


def isolate(a, out, files, *, validator=None):
    dest = out/"reviewed-copy"
    dest.mkdir()
    index = out/"reviewed-index.json"
    with index.open("xb") as stream:
        stream.write(a.manifest.read_bytes())
    for name in files:
        with (a.change_set/name).open("rb") as f, (dest/name).open("xb") as stream:
            shutil.copyfileobj(f, stream)
    need(all((validator or checks)(a, out, files).values()), "staging changed the inputs")


def checks(a, out, files):
    return compare_copies(a, out, files, INPUTS[a.axis])


def compare_copies(a, out, files, names):
    result = dict(source_unchanged=False, copy_unchanged=False, approval_unchanged=False)
    try:
        result.update(source_unchanged=files == scan(a.change_set.absolute(), names),
                      copy_unchanged=files == scan(out/"reviewed-copy", names),
                      approval_unchanged=digest(a.manifest) == a.expect_sha256 == digest(out/"reviewed-index.json"))
    except (ValueError, OSError):
        pass
    return result
