"""Content-addressed inputs for a supervised rotary assembly issue or copy check."""
from pathlib import Path
import argparse
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
try:
    from mechrunbook.rotary import plan
    from mechrunbook.rotary.evidence import raw_trace, records
finally:
    sys.path.pop(0)
common = runpy.run_path(str(HERE.parent/"retrofit/change_set.py"))
need, digest, ordinary, scan = (common[k] for k in ("need","digest","ordinary","scan"))
MODES = ISSUE, REOPEN = ("rotary-issue", "rotary-reopen")
OUTPUT = {"Anchor.SLDPRT","LeverB.SLDPRT","Pivot.SLDASM"}
INPUTS = {ISSUE: {"rotary.json"}, REOPEN: OUTPUT | {"rotary.json"}}


def encoded(mode, files):
    need(mode in MODES and set(files) == INPUTS[mode], "wrong rotary input inventory")
    return (json.dumps(dict(schema="MR-rotary-1",operation=mode,files=files),
                       sort_keys=True,separators=(",",":"))+"\n").encode("ascii")


def inventory(mode, src):
    files = scan(src,INPUTS[mode])
    spec = src/"rotary.json"
    need(spec.stat().st_size <= 8192, "rotary parameter file too large")
    plan(common["decode"](spec.read_bytes()))
    need(files == scan(src,INPUTS[mode]), "rotary inputs changed during validation")
    return files


def approval(a):
    need(a.axis in MODES and a.controlled_local and a.change_set and a.manifest and a.expect_sha256
         and not a.intake and not a.source and not a.drawings_from and a.lead_mm is None,
         "supply only a supervised pinned rotary project")
    src, index, out = [p.absolute() for p in (a.change_set,a.manifest,a.out)]
    ordinary(index)
    need(index.stat().st_size <= 8192 and digest(index) == a.expect_sha256 and out.resolve() == out
         and not out.exists() and not out.is_relative_to(src) and not src.is_relative_to(out),
         "unexpected manifest or output location")
    files = inventory(a.axis,src)
    need(index.read_bytes() == encoded(a.axis,files), "rotary project changed")
    return ["--axis",a.axis,"--source",str(out/"reviewed-copy")],files


def checks(a,out,files):
    return common["compare_copies"](a,out,files,INPUTS[a.axis])


def isolate(a,out,files):
    common["isolate"](a,out,files,validator=checks)


def check_output(out, mode, data, source):
    lab = out/"lab"
    outputs = scan(lab/"models",OUTPUT)
    record = data["rotary"]
    need(record["input"] == source and data["sha256"] == outputs == record["relocated"] ==
         scan(lab/"relocated",OUTPUT), "rotary input or relocated bytes changed")
    if mode == ISSUE:
        prior = scan(lab/"prior",{"Anchor.SLDPRT","LeverA.SLDPRT","Pivot.SLDASM"})
        need(prior == record["previous"] and prior["Anchor.SLDPRT"] == outputs["Anchor.SLDPRT"]
             and prior["Pivot.SLDASM"] != outputs["Pivot.SLDASM"], "missing or stale replacement history")
    else:
        need(mode == REOPEN and not record["previous"] and
             all(source[k] == v for k,v in outputs.items()), "read-only check changed bytes")


def check_function(out, mode, data):
    """Recompute the measured branch before issuing a strict host receipt."""
    design = common["decode"]((out/"reviewed-copy/rotary.json").read_bytes())
    trace = [common["decode"](line) for line in (out/"lab/events.jsonl").read_bytes().splitlines()]
    measured = data["rotary"]["records"]
    raw_trace(measured,trace)
    return records(design,plan(design),measured,mode==ISSUE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=MODES)
    parser.add_argument("folder",type=Path)
    parser.add_argument("index",type=Path)
    args = parser.parse_args()
    src,index = args.folder.absolute(),args.index.absolute()
    need(not index.resolve().is_relative_to(src.resolve()), "store index outside source")
    raw = encoded(args.operation,inventory(args.operation,src))
    with index.open("xb") as stream:
        stream.write(raw)
    print(digest(index))


if __name__ == "__main__":
    main()

