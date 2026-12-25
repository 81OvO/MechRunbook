"""Rebuild and replay actual design bundles for the baseline and candidate repairs."""
import json
from pathlib import Path
import re

from .. import __version__, artifacts
from ..agent.cli import _digest, _regular, _write
from ..design.engine import _produce
from ..machine.graph import digest, encode
from ..solid.spec import require
from .inputs import normalize
from .search import analyze, revised
from .trace import recheck


def _pin(value, expected, label):
    require(type(expected) is str and re.fullmatch("[a-fA-F0-9]{64}", expected)
            and value == expected.lower(), label+" differs from independent pin")


def _build(spec, changes):
    graph = revised(spec["calculation"], changes)
    request = dict(schema=1, calculation=graph, assembly=spec["assembly"], sheets=spec["sheets"])
    # Same in-memory generator as design.run. Keep rejected bundles too.
    return _produce(request)


def _impact(before, after, initial, repaired):
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    old = json.loads(before["assembly/result.json"])
    new = json.loads(after["assembly/result.json"])
    parts = {}
    for name in sorted(initial["sheets"]):
        parts[name] = dict(before=initial["sheets"][name], after=repaired["sheets"][name],
                           solid_changed=f"parts/{name}/model.step" in changed,
                           drawing_changed=f"drawings/{name}/drawing.svg" in changed,
                           bom_before=old["parts"][name], bom_after=new["parts"][name])
    return dict(changed=changed, unchanged=sorted(before.keys() - set(changed)), parts=parts,
                bom_changed="assembly/bom.csv" in changed, motion_changed=old["motion"] != new["motion"],
                assembly_changed="assembly/assembly.step" in changed,
                delta_mass_kg=new["mass_kg"]-old["mass_kg"])


def _compose(spec, expected_search):
    require("assembly" in spec, "rebuild requires assembly and sheets")
    search = analyze(spec)
    _pin(search["search_sha256"], expected_search, "search")
    files = {"input.json": encode(spec), "search.json": encode(search)}

    def add(folder, bundle):
        files.update({folder+"/"+k: v for k,v in bundle.items()})

    before, original = _build(spec, {})
    require(before["requirements_sha256"] == search["requirements_sha256"]
            and original["calculation/results.json"] == encode(search["baseline"]),
            "baseline design calculation differs from diagnosis")
    add("before", original)
    rows = {r["id"]:r for r in search["trials"]}
    attempts, selected, changes, after, impact, audit = [], None, {}, None, None, None
    for key in search["order"][:4]:
        trial = rows[key]
        try:
            rebuilt, bundle = _build(spec, trial["changes"])
        except (ValueError, ArithmeticError) as exc:
            attempts.append(dict(id=key, status="ERROR", error=str(exc)))
            continue
        graph = json.loads(bundle["calculation/results.json"])
        require(rebuilt["requirements_sha256"] == before["requirements_sha256"]
                and digest(graph) == trial["result_sha256"] and graph["status"] == "PASS",
                "reconstructed design calculation or requirements changed")
        passed = rebuilt["status"] == "PASS"
        folder = "after" if passed else "rejected/"+key
        attempts.append(dict(id=key, status=rebuilt["status"], issues=rebuilt["issues"],
                             folder=folder, manifest_sha256=rebuilt["manifest_sha256"]))
        add(folder, bundle)
        if passed:
            selected, changes, after = key, trial["changes"], rebuilt
            impact = _impact(original, bundle, before, after)
            audit = recheck(search["baseline"], graph, changes)
            break
    if before["status"] == "PASS":
        status, stop = "PASS", "BASELINE_PASSED"
    elif after:
        status, stop = "UNVERIFIED", "MODEL_REPAIRED"
    elif search["baseline"]["status"] == "PASS":
        status, stop = "FAIL", "ASSEMBLY_ONLY_FAILURE"
    elif not search["order"]:
        status, stop = "FAIL", "NO_MODEL_REPAIR"
    else:
        stop = "REBUILD_LIMIT" if len(search["order"]) > len(attempts) else "NO_LINKED_REPAIR"
        status = "FAIL"
    result = dict(schema=1, version=__version__, mode=search["mode"], status=status, stop=stop,
                  search_sha256=search["search_sha256"], requirements_sha256=search["requirements_sha256"],
                  model_sha256=search["model_sha256"], before=before, after=after, trials=attempts,
                  model_choice=search["selected"], selected=selected, changes=changes, impact=impact,
                  revalidation=audit, remaining=len(search["order"])-len(attempts), engineering_release=False,
                  native_status="NOT_RUN", continuous_check=False, physical_cause_confirmed=False)
    files["result.json"] = encode(result)
    files["manifest.json"] = encode(dict(schema=1, version=__version__, generator="diagnose.v1",
                                         files={k:_digest(v) for k,v in files.items()}))
    return dict(result, manifest_sha256=_digest(files["manifest.json"])), files


def rebuild(request, *, expect_sha256, out):
    """Pin the search and write to a fresh directory, then reconstruct from disk."""
    root = Path(out)
    if root.exists() or root.is_symlink() or root.is_junction():
        raise FileExistsError("choose a new directory")
    result, files = _compose(normalize(request), expect_sha256)
    _write(root, files)
    del files
    return verify(root, expect_sha256=result["manifest_sha256"])


def verify(folder, *, expect_sha256):
    """Check every file, including failed attempts, against one independently pinned manifest."""
    root = Path(folder)
    _regular(root, True)
    for k in ("input.json", "manifest.json", "result.json"):
        _regular(root/k)
    manifest = artifacts._read(root/"manifest.json", 4*1024*1024)
    _pin(_digest(manifest), expect_sha256, "manifest")
    info = artifacts.decode(manifest)
    require(type(info) is dict and type(info.get("files")) is dict, "invalid manifest")
    # Check the frozen inputs before any replay. Ignore untrusted path names.
    records = {}
    for name in ("input.json", "result.json"):
        data = artifacts._read(root/name, 4*1024*1024 if name == "input.json" else 64*1024*1024)
        _pin(_digest(data), info["files"].get(name), name)
        records[name] = artifacts.decode(data)
    result, files = _compose(normalize(records["input.json"]), records["result.json"]["search_sha256"])
    _pin(result["manifest_sha256"], expect_sha256, "reconstructed manifest")
    entries = {}
    for name in files:
        child = Path(name)
        while child != Path("."):
            entries.setdefault(child.parent, set()).add(child.name)
            child = child.parent
    for folder, names in sorted(entries.items(), key=lambda item: len(item[0].parts)):
        path = root/folder
        _regular(path, True)
        require({p.name for p in path.iterdir()} == names, "unexpected entries under "+str(folder))
    for name, blob in files.items():
        path = root/name
        _regular(path)
        require(path.stat().st_size == len(blob) and path.read_bytes() == blob, "replay mismatch: "+name)
    return dict(result, verified=True)
