"""Prepare an alternating schedule of reviewable copy requests. Never submits them."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from mechrunbook.artifacts import decode, _read
from mechrunbook.sw.validation import fields, local, new_output, require


def prepare(request, out, count):
    require(1 <= count <= 32, "choose 1..32 pairs")
    original = _read(local(request), 1 << 20)
    doc = decode(original)
    fields(doc, "op", "body")
    body = doc["body"]
    require(doc["op"] in ("inspect", "edit", "batch") and type(body) is dict and
            {"out", "source", "files"} <= body.keys(), "expected a copy request")
    require(Path(body["source"]).is_absolute(), "use an absolute assembly path")
    source, target = local(body["source"]), new_output(out)
    require(not target.is_relative_to(source.parent), "place the trials outside the source directory")
    files = {}
    plan = {"input_sha256": sha256(original).hexdigest(), "trials": []}
    for i in range(count):
        for mode in (("external", "addin") if i % 2 else ("addin", "external")):
            name = f"{i+1:02}-{mode}"
            body["out"] = str(target / name)
            data = (json.dumps(doc, allow_nan=False, ensure_ascii=False, indent=2) + "\n").encode()
            require(len(data) <= 1 << 20, "expanded request exceeds size limit")
            files[name + ".json"] = data
            plan["trials"].append(dict(pair=i+1, mode=mode, request=name+".json",
                                       reply=name+".reply.json", sha256=sha256(data).hexdigest()))
    target.mkdir(parents=True)
    for name, data in files.items():
        with (target / name).open("xb") as f:
            f.write(data)
    with (target / "plan.json").open("x", encoding="utf-8") as f:
        json.dump(plan, f, indent=2)
    return plan


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request")
    parser.add_argument("--out", required=True)
    parser.add_argument("--pairs", default=2, type=int)
    args = parser.parse_args()
    print(json.dumps(prepare(args.request, args.out, args.pairs)))
