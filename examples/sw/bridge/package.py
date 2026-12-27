"""Prepare a reviewed, data-only input for one supervised bridge issue."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
common = runpy.run_path(str(HERE.parent / "retrofit/change_set.py"))
need, decode, digest, ordinary, scan = (common[k] for k in ("need", "decode", "digest", "ordinary", "scan"))
bolted = runpy.run_path(str(HERE / "bolted.py"))
MODES = ("bridge-issue",)
INPUT = {"bridge.json"}
PRIOR = {"Bridge.SLDPRT", "Bridge.SLDDRW", "Bridge.pdf"}
OUTPUT = PRIOR | {"Guide.SLDPRT", "Foot.SLDPRT", "Ring.SLDPRT", "Ram.SLDPRT",
                  "Bed.SLDASM", "Press.SLDASM", "Press.SLDDRW", "Press.pdf"}
RANGES = {
    "length_mm": (120, 180), "width_mm": (60, 90), "initial_mm": (4, 25), "gauge_mm": (4, 25),
    "hole_mm": (8, 30), "foot_width_mm": (12, 30), "foot_height_mm": (20, 55),
    "ring_od_mm": (34, 80), "ring_id_mm": (16, 62), "ring_height_mm": (15, 40),
    "ram_od_mm": (20, 72), "ram_height_mm": (40, 70), "stroke_mm": (15, 40),
    "cap_mm": (6, 18), "post_depth_mm": (12, 45), "sleeve_od_mm": (30, 84),
    "sleeve_clearance_mm": (.05, .8), "sleeve_length_mm": (25, 65),
}


def validate(d):
    need(type(d) is dict and type(d.get("schema")) is int and d["schema"] in (1, 2), "bridge schema")
    ranges = RANGES if d["schema"] == 1 else dict(RANGES, home_mm=(80, 145), bolt_y_mm=(13, 37))
    need(set(d) == set(ranges) | {"schema", "revision"} and type(d["revision"]) is str and
         re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,23}", d["revision"]), "bridge schema or revision")
    for field, (lo, hi) in ranges.items():
        need(type(d[field]) in (float, int) and lo <= d[field] <= hi, "bridge parameter " + field)
    if d["schema"] == 2:
        bolted["validate_joint"](d)
    envelope = (d["home_mm"] if d["schema"] == 2 else
                sum(d[k + "_mm"] for k in ("foot_height", "gauge", "ring_height", "stroke")))
    need(abs(d["initial_mm"] - d["gauge_mm"]) >= .5 and
         d["hole_mm"] + 4 <= d["ring_id_mm"] and
         d["ring_id_mm"] + 4 <= d["ram_od_mm"] <= d["ring_od_mm"] - 4 and
         d["ram_od_mm"] + 4 <= d["sleeve_od_mm"] and
         max(d["ring_od_mm"], d["sleeve_od_mm"]) + 6 <=
         min(d["width_mm"], d["length_mm"] - 2 * d["foot_width_mm"]) and
         d["post_depth_mm"] + 6 <= d["width_mm"] and
         d["stroke_mm"] + 5 <= d["sleeve_length_mm"] <= d["ram_height_mm"] - 5 and
         envelope + d["ram_height_mm"] + d["cap_mm"] <= 210,
         "incompatible contact, support, stroke or drawing envelope")
    return d


def inventory(src):
    files = scan(src, INPUT)
    spec = src / "bridge.json"
    need(spec.stat().st_size <= 8192, "bridge parameter file too large")
    validate(decode(spec.read_bytes()))
    need(files == scan(src, INPUT), "bridge input changed during validation")
    return files


def encoded(files):
    need(set(files) == INPUT, "bridge input inventory")
    return (json.dumps(dict(schema="MR-bridge-1", operation=MODES[0], files=files),
                       sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def approval(a):
    need(a.axis in MODES and a.controlled_local and a.change_set and a.manifest and a.expect_sha256
         and not a.intake and not a.source and not a.drawings_from and a.lead_mm is None,
         "supply only a supervised pinned bridge project")
    src, index, out = [p.absolute() for p in (a.change_set, a.manifest, a.out)]
    ordinary(index)
    need(index.stat().st_size <= 8192 and digest(index) == a.expect_sha256 and out.resolve() == out
         and not out.exists() and not out.is_relative_to(src) and not src.is_relative_to(out),
         "unexpected manifest or output location")
    files = inventory(src)
    need(index.read_bytes() == encoded(files), "bridge project changed")
    return ["--axis", a.axis, "--source", str(out / "reviewed-copy")], files


def checks(a, out, files):
    return common["compare_copies"](a, out, files, INPUT)


def isolate(a, out, files):
    common["isolate"](a, out, files, validator=checks)


def check_bed(assembly, trace, design):
    """Check each observation in its own document, then bind the same four occurrences."""
    number, original = common["base"]["fnum"], common["base"]["original"]
    phase = assembly["phase"]
    local = assembly.get("local_components")
    top = assembly.get("components")
    need(type(local) is list and len(local) == 4 and type(top) is list and len(top) == 7,
         "require four direct bed occurrences and seven top-context occurrences")
    folder = original(assembly["path"]).parent
    bed_path = folder / "Bed.SLDASM"
    need(phase in ("saved", "relocated") and folder.name == ("models" if phase == "saved" else "relocated")
         and folder.parent.name == "lab" and original(assembly["path"]).name == "Press.SLDASM"
         and original(assembly.get("local_path")) == bed_path and assembly.get("read_only") is True
         and assembly.get("pending") == 0, "assembly or bed document scope")

    def observed(stage):
        return [e["details"] for e in trace if e["stage"] == stage and e["details"]["phase"] == phase]

    scope = observed("bridge_local_scope")
    need(len(scope) == 1 and original(scope[0]["path"]) == bed_path and scope[0]["read_only"] is True
         and scope[0]["count"] == 4 and scope[0]["pending"] == 0, "missing independent bed readback")
    for stage, members in (("bridge_local_member", local), ("bridge_member", top)):
        raw = [e["component"] for e in observed(stage)]
        need(json.dumps(raw, sort_keys=True) == json.dumps(members, sort_keys=True),
             "assembly observations differ from the trace")
    foot, plate, guide = "Foot.SLDPRT", "Bridge.SLDPRT", "Guide.SLDPRT"
    bed, ring, ram = "Bed.SLDASM", "Ring.SLDPRT", "Ram.SLDPRT"
    count = Counter((foot, foot, plate, guide))
    need(all(type(m) is dict and type(m.get("id")) is str and m["id"] and
             type(m.get("file")) is str and type(m.get("occurrence")) is int and m["occurrence"] > 0
             for m in local + top), "bad occurrence identity")
    need(Counter(m["file"] for m in local) == count and
         Counter(m["file"] for m in top) == count + Counter((bed, ring, ram)) and
         len({m["id"] for m in top}) == 7 and len({m["id"] for m in local}) == 4 and
         len({m["occurrence"] for m in local}) == 4, "incorrect or repeated bed occurrence")
    root = next(m["id"] for m in top if m["file"] == bed)
    span = (design["length_mm"] - design["foot_width_mm"]) / 2
    h = design["foot_height_mm"]
    home = h + design["gauge_mm"] + design["ring_height_mm"] + design["stroke_mm"]
    heights = {foot: 0, plate: h, guide: home + design["ram_height_mm"], bed: 0,
               ring: h + design["gauge_mm"], ram: home}
    by_id = {root + "/" + m["id"]: m for m in local}
    for direct, members in ((True, local), (False, top)):
        for m in members:
            file, pose = m["file"], m["pose"]
            nested = not direct and file in count
            need(m["parent"] == (root if nested else None) and m["revision"] == design["revision"]
                 and type(m["config"]) is str and m["config"] and m["suppression"] in (2, 3)
                 and m["hidden"] is m["suppressed"] is m["virtual_part"] is False
                 and original(m["path"]) == original(m["model"]) == folder / file
                 and type(pose) is list and len(pose) == 16, "bad occurrence identity or reference")
            left = file == foot and number(pose[9]) < 0
            x = (-span if left else span) if file == foot else 0
            target = [1, 0, 0, 0, 1, 0, 0, 0, 1, x / 1000, 0, heights[file] / 1000, 1, 0, 0, 0]
            need(all(abs(number(v) - t) < 1e-6 for v, t in zip(pose, target)), "bed or assembly pose")
            fixed = left if direct else (file == bed or nested)
            need(m["grounded"] is fixed and type(m["status"]) is int and
                 (m["status"] == 3 or (file == ram and m["status"] == 2)),
                 "wrong fixed flag or constraint status in " + ("Bed" if direct else "Press"))
            if nested:
                ref = by_id.get(m["id"])
                need(ref and all(ref[k] == m[k] for k in ("file", "occurrence", "config", "path")) and
                     all(abs(u - v) < 1e-7 for u, v in zip(ref["pose"], pose)), "bed to press identity")
    need(sum(m["grounded"] for m in local) == 1, "only the negative-X foot may be fixed in Bed")


def assess_output(out, data, source):
    """The host receipt binds output bytes and native observations, never an engineering release."""
    lab = out / "lab"
    design = validate(decode((out / "reviewed-copy/bridge.json").read_bytes()))
    output = OUTPUT if design["schema"] == 1 else OUTPUT | {"PressDry.SLDASM", "M6x25.SLDPRT"}
    model = scan(lab / "models", output)
    record = data["bridge"]
    need(record["input"] == source == inventory(out / "reviewed-copy") and
         data["sha256"] == model == record["relocated"] == scan(lab / "relocated", output),
         "bridge source or output changed")
    previous = scan(lab / "prior", PRIOR)
    need(record["previous"] == previous and all(previous[k] != model[k] for k in PRIOR),
         "missing part, drawing or PDF revision")
    trace = [decode(line) for line in (lab / "events.jsonl").read_bytes().splitlines()]
    records = [e["details"] for e in trace if e["stage"] == "bridge"]
    findings = [e["details"] for e in trace if e["stage"] == "bridge_finding"]
    need(json.dumps(records, sort_keys=True) == json.dumps(record["records"], sort_keys=True) and
         record["issues"] == findings, "bridge observations or findings")
    if design["schema"] == 2:
        need(data["operation"] == "bridge-issue" and data["engineering_release"] is False and
             data["manual_drag_verified"] is False and record["revision"] == design["revision"],
             "unexpected bolted issue identity")
        return bolted["components"](design, records, trace, model)
    need(not findings, "bridge observations or findings")
    drags = [r["data"] for r in records if r["kind"] == "drag"]
    need([(r["phase"], r["sign"]) for r in drags] ==
         [(phase, sign) for phase in ("saved", "relocated") for sign in (-1, 1)]
         and all(r["begun"] is r["ended"] is True and r["source"] == "drag_api" and
                 len(r["samples"]) == 18 for r in drags) and
         [s for r in drags for s in r["samples"]] ==
         [e["details"] for e in trace if e["stage"] == "bridge_sample"], "incomplete bridge drag series")
    for phase in ("saved", "relocated"):
        group = [r for r in records if r["data"].get("phase") == phase]
        counts = Counter(r["kind"] for r in group)
        need(counts["assembly"] == 1 and counts["interference"] == 3 and
             {r["data"]["file"] for r in group if r["kind"] in ("part", "sheet")} ==
             {k for k in OUTPUT if k.endswith((".SLDPRT", ".SLDDRW"))},
             "missing bridge readback " + phase)
        check_bed(next(r["data"] for r in group if r["kind"] == "assembly"), trace, design)


def check_output(out, data, source):
    # A controlled run can only receive a receipt after every scope and
    # the exit prefix have been checked. Partial reviews are diagnostic only.
    report = assess_output(out, data, source)
    if report is not None:
        need(not data["bridge"]["issues"], "bridge observations or findings")
        bolted["require_clean"](report)
        bolted["exit_prefix"](out / "lab")


CAPTURE_NAMES = (
    "before.json", "after.json", "execute.json", "reviewed-index.json", "reviewed-copy/bridge.json",
    "lab/owner.json", "lab/ready.json", "lab/modules-startup.json", "lab/modules-pre_shutdown.json",
    "lab/modules-pre_close.json", "lab/events.jsonl", "lab/results.json", "lab/worker.json",
    "lab/supervisor.json", "lab/bridge-exit.json")
PARTIAL_NAMES = ("bridge-timeout.json", "lab/bridge-incomplete.json", "lab/abort.go")


def capture_inventory(out):
    # Never follow an evidence path into a foreign directory. Preserve the
    # hashes that can be computed even if a worker died before its last write.
    files, missing, unreadable = {}, [], []
    ordinary(out, True)
    for key in CAPTURE_NAMES + PARTIAL_NAMES:
        path = out / key
        if not path.exists():
            if key in CAPTURE_NAMES:
                missing.append(key)
            continue
        try:
            ordinary(path.parent, True)
            ordinary(path)
            files[key] = digest(path)
        except (ValueError, OSError):
            unreadable.append(key)
    return dict(files=files, missing=missing, unreadable=unreadable)


def capture(out, error):
    inventory = capture_inventory(out)
    if error is None:
        need(not inventory["missing"] and not inventory["unreadable"] and
             not set(PARTIAL_NAMES).intersection(inventory["files"]), "missing or partial bridge evidence")
    record = dict(schema=1, status="FAIL" if error is not None else "UNVERIFIED",
                  error=None if error is None else dict(kind=type(error).__name__, message=str(error)),
                  engineering_release=False, **inventory)
    with (out / "bridge-capture.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("index", type=Path)
    args = parser.parse_args()
    src, index = args.folder.absolute(), args.index.absolute()
    need(not index.resolve().is_relative_to(src.resolve()), "store manifest outside source")
    raw = encoded(inventory(src))
    with index.open("xb") as stream:
        stream.write(raw)
    print(digest(index))


if __name__ == "__main__":
    main()
