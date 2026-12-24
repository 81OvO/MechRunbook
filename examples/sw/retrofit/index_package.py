"""Describe a reviewed input folder. This utility never approves its own manifest."""
import argparse
import math
from pathlib import Path
import runpy

ch = runpy.run_path(str(Path(__file__).with_name("change_set.py")))


def index(mode, lead, folder, target):
    ch["need"](math.isfinite(lead) and .5 <= lead <= 20 and mode in ch["MODES"]
               and not target.resolve().is_relative_to(folder.resolve()), "invalid lead, mode or destination")
    data = ch["scan"](folder.absolute(), ch["INPUTS"][mode])
    with target.open("xb") as stream:
        stream.write(ch["encoded"](mode, float(lead), data))
    return ch["digest"](target)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=ch["MODES"])
    p.add_argument("lead", type=float)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    print(index(args.mode, args.lead, args.folder, args.output))
