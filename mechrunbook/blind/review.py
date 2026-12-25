"""Audit a committed draw against all submitted results and recomputed screening graphs."""
from .. import api
from ..machine.bundle import normalize
from ..machine.expressions import keys
from ..machine.graph import evaluate
from ..solid.spec import fields, require
from ..verification.inputs import rows
from .records import BINDINGS, CATEGORIES, identifier, instant, key, pin, relative, sha, text


def _attempt(graph):
    result = evaluate(graph)
    return dict(status=result["status"], checks=result["checks"], issues=result["issues"],
                inputs_sha256=api.digest(graph["inputs"]))


def _calculation(row, sample, issues):
    graph = normalize(row["calculation"])
    require(api.digest(row["calculation"]) == api.digest(graph), "provide the normalized calculation graph")
    final = _attempt(graph)
    if not graph["requirements"]:
        issues.append("EMPTY_REQUIREMENTS")
    if not any(keys(ref)[0] != "requirements" for check in final["checks"].values()
               for ref in check["references"]):
        issues.append("NO_DESIGN_REFERENCE")
    if final["status"] != "PASS":
        issues.append("FINAL_CALCULATION")
    req = api.digest(graph["requirements"])
    if "requirements_sha256" in sample and sample["requirements_sha256"] != req:
        issues.append("REQUIREMENTS_CHANGED")
    for name, limit in sample.get("criteria", {}).items():
        check = final["checks"].get(name, {})
        if any(check.get(k) != v for k,v in limit.items()):
            issues.append("CRITERION_CHANGED")

    history = []
    for entry in rows(row["history"], "history", 0, 32):
        fields(entry, {"inputs", "status"})
        require(entry["status"] in ("FAIL", "PASS") and type(entry["inputs"]) is dict,
                "expected complete prior inputs and a calculated status")
        prior = normalize(dict(graph, inputs=entry["inputs"]))
        require(api.digest(prior["inputs"]) == api.digest(entry["inputs"]),
                "supply normalized prior inputs")
        result = _attempt(prior)
        if result["status"] != entry["status"]:
            issues.append("HISTORY_MISMATCH")
        history.append(dict(result, reported=entry["status"]))
    return dict(calculation_sha256=api.digest(graph), requirements_sha256=req,
                requirements_pinned="requirements_sha256" in sample,
                criteria_pinned=sorted(sample.get("criteria", {})), final=final, history=history)


def _case(header, sample, row, designers, duplicate):
    fields(row, {"brief_sha256", "principle", "designer", "reviewer", "started_at", "reviewed_at",
                 *BINDINGS, "calculation", "history", "design_dir", "manifest_sha256",
                 "evidence", "audit", "limitations"})
    issues = []
    if key(row["reviewer"]) in designers or key(header["draw"]["by"]) in designers:
        issues.append("ROLE_OVERLAP")
    started, reviewed = instant(row["started_at"]), instant(row["reviewed_at"])
    if not instant(header["draw"]["at"]) < started <= reviewed:
        issues.append("REVIEW_ORDER")
    for name in BINDINGS:
        if sha(row[name]) != header["freeze"][name]:
            issues.append("CHANGED_"+name.split("_")[0].upper())
    if sha(row["brief_sha256"]) != sample["brief_sha256"]:
        issues.append("BRIEF_CHANGED")
    relative(row["design_dir"])
    sha(row["manifest_sha256"])
    if duplicate:
        issues.append("REUSED_DESIGN")
    evidence = row["evidence"]
    fields(evidence, set(), set(CATEGORIES))
    for item in evidence.values():
        fields(item, {"path", "sha256"})
        relative(item["path"])
        sha(item["sha256"])
    missing = sorted(set(CATEGORIES)-evidence.keys())
    if missing:
        issues.append("MISSING_EVIDENCE")
    if "brief" in evidence and evidence["brief"]["sha256"] != sample["brief_sha256"]:
        issues.append("BRIEF_EVIDENCE")
    require(row["audit"] in ("PASS", "FAIL", "UNVERIFIED"), "unknown independent assessment")
    if row["audit"] != "PASS":
        issues.append("INDEPENDENT_REVIEW")
    for note in rows(row["limitations"], "limitations", 0, 128):
        text(note, 2048)
    calculated = _calculation(row, sample, issues)
    return dict(status="FAIL" if issues else "PASS", issues=sorted(set(issues)), missing=missing,
                principle=row["principle"], audit=row["audit"], limitations=list(row["limitations"]),
                designer=row["designer"], reviewer=row["reviewer"], started_at=row["started_at"],
                reviewed_at=row["reviewed_at"], brief_sha256=row["brief_sha256"],
                used={name:row[name] for name in BINDINGS},
                design_manifest_sha256=row["manifest_sha256"], **calculated)


def review(request, *, expect_sha256=None):
    """Check metadata and replay all graphs. No file evidence is authenticated here."""
    fields(request, {"schema", "freeze", "draw", "results"})
    header = {k:v for k,v in request.items() if k != "results"}
    draw = pin(header)
    if expect_sha256 is not None:
        require(draw["draw_sha256"] == sha(expect_sha256), "draw differs from independent pin")
    results = request["results"]
    require(type(results) is dict and len(results) <= 32, "expected results by sample ID")
    for name in results:
        identifier(name)
        require(type(results[name]) is dict and "designer" in results[name], "invalid case record")
    samples = {item["id"]: item for item in header["draw"]["samples"]}
    missing = sorted(samples.keys()-results.keys())
    extra = sorted(results.keys()-samples.keys())
    issues = list(draw["issues"])
    if missing or extra:
        issues.append("SAMPLE_SET")
    designers = {key(row["designer"]) for row in results.values()}
    principles, cases, folders, hashes = set(), {}, set(), set()
    for name, sample in samples.items():
        if name not in results:
            continue
        row = results[name]
        require({"principle", "design_dir", "manifest_sha256"} <= row.keys(), "incomplete case record")
        principles.add(key(row["principle"]))
        folder, manifest = relative(row["design_dir"]).casefold(), sha(row["manifest_sha256"])
        duplicate = folder in folders or manifest in hashes
        cases[name] = _case(header, sample, row, designers, duplicate)
        folders.add(folder)
        hashes.add(manifest)
    if len(principles) < 3:
        issues.append("PRINCIPLE_COUNT")
    failed = [k for k, v in cases.items() if v["issues"]]
    bad = bool(issues or failed)
    result = dict(schema=1, status="FAIL" if bad else "UNVERIFIED", screening_status="FAIL" if bad else "PASS",
                  draw_sha256=draw["draw_sha256"], input_sha256=api.digest(request),
                  freeze=dict(header["freeze"]), drawn_at=header["draw"]["at"], drawn_by=header["draw"]["by"],
                  draw_pinned=expect_sha256 is not None, issues=issues, missing=missing, extra=extra,
                  sample_count=draw["count"], principle_count=len(principles), failed_cases=failed,
                  cases=cases, files_checked=False, engineering_release=False, native_status="NOT_RUN",
                  unchecked=["draw_authenticity", "historical_coverage", "semantic_novelty", "role_identity",
                             "physical_principle_distinction", "evidence_content", "field_performance"])
    return dict(result, review_sha256=api.digest(result))
