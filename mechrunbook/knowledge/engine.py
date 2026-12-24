"""Resolve the explicit candidate set chosen by the designer."""
from hashlib import sha256
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _convert, _regular, _write
from ..machine.bundle import _files as machine_files, normalize
from ..machine.expressions import keys, paths
from ..machine.graph import ID as INPUT_ID, digest, encode, plan

from .library import (ID, KINDS, MAX_JSON, Library, citation, convert, day,
                      eligibility, fields, label, parse, strings)


def _prepare(request):
    if type(request) is not dict:
        raise ValueError("expected a knowledge request")
    if "machine" in request:
        if type(request["machine"]) is not dict or request["machine"].get("mode") != request.get("mode"):
            raise ValueError("machine mode mismatch")
        request = dict(request, machine=normalize(request["machine"]))
    request = _convert(request)
    if type(request.get("schema")) is not int or request["schema"] != 1 or request.get("mode") not in ("course", "engineering"):
        raise ValueError("expected schema 1 and explicit mode")
    day(request.get("as_of"))
    if len(encode(request)) > MAX_JSON:
        raise ValueError("request exceeds 8 MiB")
    return request


def _info(req, lib):
    return dict(schema=1, version=__version__, mode=req["mode"], as_of=req["as_of"],
                catalog_sha256=lib.catalog_digest, engineering_release=False, online_checked=False,
                applicability="caller_review", native_status="NOT_RUN")


def search(request, library):
    """Report matching local records with availability and integrity diagnostics."""
    req = _prepare(request)
    fields(req, ("schema", "mode", "as_of", "scope", "text"), ("kind",))
    scope = strings(req["scope"], "scope", minimum=0)
    if type(req["text"]) is not str or len(req["text"]) > 512 or ("kind" in req and req["kind"] not in KINDS):
        raise ValueError("invalid text or kind")
    lib = Library(library, req["mode"])
    records = []
    for name, c in sorted(lib.cards.items()):
        haystack = " ".join([name, c["title"], c["source"], c["kind"], c["edition"], *c["scope"], *c["facts"]])
        if not all(t in haystack.casefold() for t in req["text"].casefold().split()):
            continue
        if not set(scope) <= set(c["scope"]) or req.get("kind", c["kind"]) != c["kind"]:
            continue
        issues = eligibility(c, req["as_of"], scope)+lib.inspect(c)
        records.append(dict(id=name, title=c["title"], kind=c["kind"], edition=c["edition"], source=c["source"],
                            facts=sorted(c["facts"]), scope=c["scope"], eligible=not issues, issues=issues))
    ok = any(r["eligible"] for r in records)
    return dict(_info(req, lib), status="PASS" if ok else "FAIL", matches=records,
                issues=[] if ok else ["NO_ELIGIBLE_MATCH"])


def _resolve(req, library):
    bindings = req["bindings"]
    if type(bindings) is not dict or not 1 <= len(bindings) <= 256:
        raise ValueError("expected 1..256 bindings")
    if len({k.casefold() for k in bindings}) != len(bindings):
        raise ValueError("duplicate binding")
    lib = Library(library, req["mode"])
    values, cites, issues = {}, {}, []
    for name, b in bindings.items():
        label(name, "binding", INPUT_ID)
        fields(b, ("fact", "scope", "unit", "cards", "edition", "reason"), ("kind", "quote"))
        scope = strings(b["scope"], "scope")
        candidates = strings(b["cards"], "cards", ID)
        for key in ("fact", "unit", "edition", "reason"):
            label(b[key], key)
        if ("kind" in b and b["kind"] not in KINDS) or type(b.get("quote", False)) is not bool:
            raise ValueError("invalid kind or quote")
        found, refs = [], []
        for ident in candidates:
            c = lib.cards.get(ident)
            if c is None:
                issues.append(dict(binding=name, id=ident, code="CARD_MISSING"))
                continue
            errors = eligibility(c, req["as_of"], scope, b.get("kind"), b["edition"])+lib.inspect(c)
            if c["kind"] == "experience":
                errors.append("USE_EXPERIENCE_REPLAY")
            fact = c["facts"].get(b["fact"])
            if fact is None:
                errors.append("FACT_MISSING")
            if not errors:
                try:
                    value = convert(fact["value"], fact["unit"], b["unit"])
                    if b.get("quote") and (c["kind"] != "offer" or b["unit"] != c["currency"]):
                        raise ValueError("quote requires currency")
                except ValueError:
                    errors.append("UNIT_MISMATCH")
                else:
                    refs.append(citation(c, b["fact"]))
                    found.append(value)
            issues.extend(dict(binding=name, id=ident, code=code) for code in errors)
        if len(found) != len(candidates):
            continue
        if any(x != found[0] for x in found[1:]):
            issues.append(dict(binding=name, code="CONFLICT", ids=candidates, observed=found))
            continue
        value = found[0]
        if b.get("quote"):
            if len(candidates) != 1:
                raise ValueError("use a single offer for each quote")
            value = dict(amount=value, currency=b["unit"], source=candidates[0])
        values[name] = value
        cites[name] = dict(reason=b["reason"], target_unit=b["unit"], scope=scope, records=refs)
    return dict(_info(req, lib), status="FAIL" if issues else "PASS", values=values, citations=cites, issues=issues)


def resolve(request, library):
    req = _prepare(request)
    fields(req, ("schema", "mode", "as_of", "bindings"))
    return _resolve(req, library)


def _offers(graph, bindings, citations, jobs):
    expected = {}
    for k, cite in citations.items():
        card = cite["records"][0]
        if card["kind"] != "offer" or cite["target_unit"] != card["currency"]:
            continue
        name = card["id"]
        ref = "$inputs."+k
        if name in expected or len(cite["records"]) != 1:
            raise ValueError("bind one offer per candidate")
        expected[name] = ref if bindings[k].get("quote") else dict(amount=ref, currency=card["currency"], source=name)
        count = sum(1 for args in jobs.values() for p in paths(args) if keys(p)[:2] == ["inputs", k])
        if count != 1:
            raise ValueError("each monetary binding must be used exactly once")
    for n in graph["nodes"].values():
        if n["op"] != "select":
            continue
        if type(n["args"]) is not dict or type(n["args"].get("candidates")) is not list:
            raise ValueError("explicit select candidates required for offer inspection")
        for row in n["args"]["candidates"]:
            if (type(row) is not dict or type(row.get("id")) is not str or row["id"] not in expected
                    or row.get("quote") != expected.pop(row["id"])):
                raise ValueError("use one unmodified source-backed quote per matching candidate")
    if expected:
        raise ValueError("unmatched monetary binding")


def _bind(req, result):
    graph = req["machine"]
    plan(graph)
    bindings = req["bindings"]
    if bindings.keys() & graph["inputs"].keys():
        raise ValueError("binding would overwrite machine input")
    jobs = {**{f"node.{k}": n["args"] for k, n in graph["nodes"].items()},
            **{f"check.{k}": c["actual"] for k, c in graph["checks"].items()}}
    uses = {k: [] for k in bindings}
    for name, args in jobs.items():
        for path in paths(args):
            parts = keys(path)
            if len(parts) >= 2 and parts[0] == "inputs" and parts[1] in bindings and name not in uses[parts[1]]:
                uses[parts[1]].append(name)
    for k, consumers in uses.items():
        if not consumers:
            raise ValueError("unused binding "+k)
        cite = result["citations"][k]
        cite["used_by"] = consumers
    if req["mode"] == "engineering":
        _offers(graph, bindings, result["citations"], jobs)
    return normalize(dict(graph, inputs={**graph["inputs"], **result["values"]}))


def _bundle(req, library):
    fields(req, ("schema", "mode", "as_of", "bindings", "machine"))
    files = {"request.json": encode(req)}
    result = _resolve(req, library)
    if result["status"] == "PASS":
        graph = _bind(req, result)
        solved, parts = machine_files(graph, [], None)
        files.update({"machine/"+k: v for k, v in parts.items()})
        result.update(status=solved["status"], machine=solved)
        if solved["status"] != "PASS":
            result["issues"].append(dict(code="MACHINE_FAILED", detail=solved["issues"]))
    files["result.json"] = encode(result)
    manifest = dict(schema=1, version=__version__, generator="knowledge.v1", status=result["status"],
                    files={k: sha256(v).hexdigest() for k, v in files.items()})
    files["manifest.json"] = encode(manifest)
    result["manifest_sha256"] = digest(manifest)
    return result, files


def run(request, library, *, out=None):
    """Resolve, bind and compute without overwriting input data or a previous delivery."""
    result, files = _bundle(_prepare(request), library)
    if out is not None:
        _write(Path(out), files)
    return result


def verify(folder, library, *, expect_sha256=None):
    """Reopen the source library and independently reproduce every output byte."""
    root = Path(folder)
    _regular(root, True)
    _regular(root/"request.json")
    req = _prepare(parse(artifacts._read(root/"request.json", MAX_JSON)))
    result, files = _bundle(req, library)
    if expect_sha256 is not None and result["manifest_sha256"] != expect_sha256.lower():
        raise ValueError("manifest differs from pin")
    dirs = {p.as_posix() for k in files for p in Path(k).parents}
    for name in sorted(dirs):
        path = root/name
        _regular(path, True)
        expected = {Path(k).name for k in dirs.union(files) if k != "." and Path(k).parent == Path(name)}
        if {p.name for p in path.iterdir()} != expected:
            raise ValueError("unexpected file set in "+name)
    for name, data in files.items():
        path = root/name
        _regular(path)
        if path.stat().st_size != len(data) or path.read_bytes() != data:
            raise ValueError("recomputed output differs: "+name)
    return dict(result, verified=True)
