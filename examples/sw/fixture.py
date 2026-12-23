"""Create synthetic text fixtures for OFFLINE tests only. These are NOT CAD files."""

import argparse
from hashlib import sha256
import json
from pathlib import Path


def create(out):
    folder = out / "model"
    out.mkdir(parents=True, exist_ok=False)
    folder.mkdir()
    entry = "LinearGuide.SLDASM"
    files = []
    for name in (entry, "Rail.SLDPRT", "Carriage.SLDPRT"):
        data = ("Offline fixture only. Not a SolidWorks model. " + name + "\n").encode("ascii")
        with (folder / name).open("xb") as f:
            f.write(data)
        files.append(dict(name=name, sha256=sha256(data).hexdigest()))
    for op in ("inspect", "drive", "rebuild", "interference"):
        request = dict(schema=1, source_dir="model", assembly=dict(entry=entry, files=files))
        if op in ("drive", "interference"):
            request["driver"] = dict(name="Travel_mm", unit="mm", values=[0, 8, 16, 0])
        with (out / (op + ".json")).open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(request, stream, indent=2)
            stream.write("\n")
    print(json.dumps(dict(directory=str(out), fixture="synthetic_text", native_compatible=False)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="new local directory")
    create(parser.parse_args().out)
