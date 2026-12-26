"""Normalize, execute and reproduce self-contained machine deliveries."""
from hashlib import sha256
import json
from pathlib import Path
import re

from .. import __version__, artifacts
from ..agent.cli import _convert, _regular, _write
from ..optimize.cli import _Integer, _Real
from .expressions import keys, paths, resolve
from .graph import digest, encode, evaluate


LIMIT = 4194304
PRICING = re.compile(r"(?:^|_)(?:prices?|quotes?|costs?|fen|currency|pricing)(?:_|$)", re.I)


def _strip(value, path=()):
    if type(value) is dict:
        out = {}
        for k, v in value.items():
            if PRICING.search(k):
                # Only recognized optional containers may be dropped. Structural
                # fields, limit names and part IDs must survive or be rejected.
                payload = (path[:1] == ("inputs",) or (path[:1] == ("nodes",) and path[2:3] == ("args",)))
                item = payload and type(value.get("id")) is str
                catalog = item and {"capacity", "complexity"} <= value.keys()
                axis = item and any(name in value for name in ("shaft_mm", "root_mm", "bore_mm", "eta_drive"))
                if ((k in ("prices", "quotes") and path in ((), ("inputs",)))
                        or (k == "prices" and payload and value.get("mode") == "course" and "schema" in value)
                        or (k == "cost_points" and axis)
                        or (k in ("quote", "price") and catalog)):
                    continue
                raise ValueError("financial fields outside optional price containers in course mode")
            out[k] = _strip(v, (*path, k))
        return out
    if type(value) is list:
        return [_strip(v, (*path, i)) for i, v in enumerate(value)]
    return value


def normalize(data):
    if type(data) is dict and data.get("mode") == "course":
        data = _strip(data)
        for key in ("nodes", "checks"):
            if any(PRICING.search(k) for p in paths(data.get(key)) for k in keys(p)):
                raise ValueError("financial reference in course mode")
    value = _convert(data)
    raw = encode(value)
    if len(raw) > LIMIT:
        raise ValueError("canonical graph exceeds 4 MiB")
    return json.loads(raw)


def read(path):
    raw = artifacts._read(path, LIMIT)
    request = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=artifacts._pairs,
                         parse_float=_Real, parse_int=_Integer, parse_constant=artifacts._float)
    return normalize(request)


def _files(spec, history, prior):
    result = evaluate(spec, prior)
    files = {"input.json": encode(spec), "results.json": encode(result), "history.json": encode(history)}
    if len(history) > 32 or len(files["history.json"]) > 16*1024*1024:
        raise ValueError("at most 32 previous input sets totaling 16 MiB")
    env = dict(result["nodes"], inputs=spec["inputs"], requirements=spec["requirements"])
    review_bytes = 0
    for name, row in result.get("reviews", {}).items():
        if "request_sha256" in row:
            data = encode(resolve(spec["nodes"][name]["args"], env))
            review_bytes += len(data)
            if review_bytes > 64*1024*1024 or sha256(data).hexdigest() != row["request_sha256"]:
                raise ValueError("expanded reviews exceed 64 MiB or changed during evaluation")
            files["reviews/request_"+name+".json"] = data
    for name, node in spec["nodes"].items():
        if node["op"] == "scene" and result["nodes"][name]["status"] in ("PASS", "FAIL"):
            from .scene import render
            scene = resolve(node["args"], env)
            for path, data in render(scene, result["nodes"][name]).items():
                if not re.fullmatch(r"[a-zA-Z0-9_-]+\.[a-zA-Z0-9]+", path):
                    raise ValueError("invalid scene output name")
                files["scene/"+path] = data
    manifest = dict(schema=1, version=__version__, generator="machine.v1", status=result["status"],
                    files={name: sha256(data).hexdigest() for name, data in files.items()})
    files["manifest.json"] = encode(manifest)
    result["manifest_sha256"] = digest(manifest)
    return result, files


def _replay(root, expected):
    _regular(root, True)
    for name in ("input.json", "history.json"):
        _regular(root/name)
    spec = read(root/"input.json")
    history = artifacts.decode(artifacts._read(root/"history.json", 16*1024*1024))
    if type(history) is not list or len(history) > 32:
        raise ValueError("invalid revision history")
    prior = None
    for inputs in history:
        old = normalize(dict(spec, inputs=inputs))
        if encode(old["inputs"]) != encode(inputs):
            raise ValueError("unexpected fields in revision history")
        prior = old, evaluate(old, prior)
    result, files = _files(spec, history, prior)
    if expected is not None and expected.lower() != result["manifest_sha256"]:
        raise ValueError("manifest digest differs from independent pin")
    dirs = {".", *(Path(k).parent.as_posix() for k in files)}
    for folder in sorted(dirs):
        path = root/folder
        _regular(path, True)
        expected_names = {Path(k).name for k in dirs.union(files) if k != "." and Path(k).parent == Path(folder)}
        if {p.name for p in path.iterdir()} != expected_names:
            raise ValueError("unexpected file set in "+folder)
    for name, data in files.items():
        path = root/name
        _regular(path)
        if path.stat().st_size != len(data) or path.read_bytes() != data:
            raise ValueError("recomputed output differs: "+name)
    return spec, result, history


def run(spec, *, previous=None, out=None, expect_sha256=None):
    """Run a graph, optionally revising only the inputs of a verified earlier directory."""
    spec = normalize(spec)
    history, prior = [], None
    if previous is not None:
        old, result, history = _replay(Path(previous), expect_sha256)
        if encode(dict(old, inputs=spec["inputs"])) != encode(spec):
            raise ValueError("only inputs can change in a revision")
        prior = old, result
        history.append(old["inputs"])
    elif expect_sha256 is not None:
        raise ValueError("a digest pin requires a previous directory")
    result, files = _files(spec, history, prior)
    if out is not None:
        _write(Path(out), files)
    return result


def verify(folder, *, expect_sha256=None):
    """Recompute every revision, check the entire file set and optionally pin its digest."""
    return dict(_replay(Path(folder), expect_sha256)[1], verified=True)
