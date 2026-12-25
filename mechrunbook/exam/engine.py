"""Reconcile frozen commitments, all selected IDs and the full attempt history."""
import re

from .. import __version__, api
from ..blind.records import BINDINGS, identifier, instant, key, sha, text
from ..solid.spec import fields, require
from ..verification.inputs import rows


SOURCES = ("external_new", "public_history", "agent_proxy", "synthetic")
STATES = ("PASS", "FAIL", "UNVERIFIED")
HASHES = (*BINDINGS, "scripts_sha256")


def _integer(value, lo, hi):
    require(type(value) is int and lo <= value <= hi, f"expected integer in [{lo}, {hi}]")
    return value


def _identity(value):
    return key(identifier(value))


def _bindings(value):
    fields(value, {"version", *HASHES})
    require(re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", text(value["version"], 32)), "invalid version")
    for name in HASHES:
        sha(value[name])
    return value


def _names(row):
    names = [_identity(row["id"])]
    names.extend(_identity(alias) for alias in rows(row["aliases"], "aliases", 0, 32))
    return names


def _freeze(frozen):
    fields(frozen, {"at", "runner", "bindings", "prior", "size", "rubric", "pass_points"})
    _bindings(frozen["bindings"])
    _integer(frozen["size"], 1, 64)
    _identity(frozen["runner"])
    instant(frozen["at"])
    rubric = frozen["rubric"]
    require(type(rubric) is dict and 1 <= len(rubric) <= 32, "expected a bounded rubric")
    require(len({_identity(k) for k in rubric}) == len(rubric), "duplicate criteria")
    maximum = sum(_integer(v, 1, 10000) for v in rubric.values())
    _integer(frozen["pass_points"], 1, maximum)
    names, briefs = set(), set()
    for row in rows(frozen["prior"], "prior", 0, 10000):
        fields(row, {"id", "aliases", "brief_sha256"})
        names.update(_names(row))
        briefs.add(sha(row["brief_sha256"]))
    return maximum, names, briefs


def _draw(frozen, draw, prior, history, issues):
    fields(draw, {"at", "by", "selected"})
    selected = rows(draw["selected"], "selected", 0, 64)
    if len(selected) != frozen["size"]:
        issues.append("DRAW_SIZE")
    before, after = instant(frozen["at"]), instant(draw["at"])
    if before >= after:
        issues.append("FREEZE_ORDER")
    if _identity(draw["by"]) == _identity(frozen["runner"]):
        issues.append("RUNNER_DREW")
    names, briefs, sources = set(), set(), set()
    for row in selected:
        flags = {"human", "unfamiliar", "real", "difficult"}
        fields(row, {"id", "aliases", "source", "author", "created_at", "obtained_at",
                     "brief_sha256", *flags}, {"source_sha256"})
        origin, author = row["source"], _identity(row["author"])
        require(origin in SOURCES and all(type(row[k]) is bool for k in flags), "invalid source")
        created, obtained = instant(row["created_at"]), instant(row["obtained_at"])
        if not (before < obtained <= after and created <= obtained and
                ((created <= before) == (origin == "public_history"))):
            issues.append("SOURCE_ORDER")
        if origin == "external_new" and (author == _identity(frozen["runner"]) or
                                         not all(row[k] for k in flags)):
            issues.append("INELIGIBLE_EXTERNAL")
        if origin == "agent_proxy" and row["human"]:
            issues.append("PROXY_HUMAN")
        labels, brief = _names(row), sha(row["brief_sha256"])
        if set(labels) & prior or brief in history:
            issues.append("SEEN_BEFORE")
        if len(labels) != len(set(labels)) or names.intersection(labels) or brief in briefs:
            issues.append("DUPLICATE_SAMPLE")
        names.update(labels)
        briefs.add(brief)
        if "source_sha256" not in row:
            issues.append("SOURCE_EVIDENCE")
        elif sha(row["source_sha256"]) in sources:
            issues.append("REUSED_SOURCE_RECORD")
        else:
            sources.add(row["source_sha256"])
    if briefs & sources:
        issues.append("REUSED_SOURCE_RECORD")
    return selected, briefs | sources


def _attempt(row, i, sample, frozen, previous, closed, seen):
    fields(row, {"n", "started_at", "reviewed_at", "reviewer", "bindings", "brief_sha256",
                 "points", "review", "physical"}, {"evidence"})
    issues = []
    if _integer(row["n"], 1, 32) != i:
        issues.append("ATTEMPT_SEQUENCE")
    started, reviewed = instant(row["started_at"]), instant(row["reviewed_at"])
    if not previous < started <= reviewed <= closed:
        issues.append("ATTEMPT_ORDER")
    if _identity(row["reviewer"]) == _identity(frozen["runner"]):
        issues.append("SELF_REVIEW")
    used = _bindings(row["bindings"])
    for k, value in frozen["bindings"].items():
        if used[k] != value:
            issues.append("CHANGED_" + k.split("_")[0].upper())
    if sha(row["brief_sha256"]) != sample["brief_sha256"]:
        issues.append("BRIEF_CHANGED")
    marks, rubric = row["points"], frozen["rubric"]
    fields(marks, set(rubric))
    total = sum(_integer(marks[k], 0, limit) for k, limit in rubric.items())
    review, physical = row["review"], row["physical"]
    require(review in STATES and physical in STATES, "invalid assessment")
    evidence = row.get("evidence", {})
    expected = {"log", "submission", "assessment"}
    fields(evidence, set(), expected | {"physical"})
    if physical != "UNVERIFIED":
        expected.add("physical")
    if expected - evidence.keys():
        issues.append("MISSING_EVIDENCE")
    for value in evidence.values():
        if sha(value) in seen:
            issues.append("REUSED_EVIDENCE")
        seen.add(value)
    passed = review == "PASS" and total >= frozen["pass_points"]
    return dict(n=row["n"], reported_points=total, marks=dict(marks), review=review, physical=physical,
                threshold_met=passed, issues=sorted(set(issues)), attempt_sha256=api.digest(row))


def audit(request, *, expect_freeze_sha256=None, expect_draw_sha256=None, expect_sha256=None):
    """Audit declared metadata only. Even an independently retained pin cannot prove provenance."""
    fields(request, {"schema", "freeze", "freeze_sha256", "draw", "draw_sha256",
                     "records", "close", "ledger_sha256"})
    _integer(request["schema"], 1, 1)
    frozen, draw, records, close = (request[k] for k in ("freeze", "draw", "records", "close"))
    maximum, prior, history = _freeze(frozen)
    issues = []
    selected, seen = _draw(frozen, draw, prior, history, issues)
    fields(close, {"at", "bindings"})
    closed = instant(close["at"])
    if closed <= instant(draw["at"]):
        issues.append("CLOSE_ORDER")
    if _bindings(close["bindings"]) != frozen["bindings"]:
        issues.append("CHANGED_AT_CLOSE")
    fp = api.digest(frozen)
    dp = api.digest(dict(freeze_sha256=fp, draw=draw))
    lp = api.digest(dict(schema=1, draw_sha256=dp, records=records, close=close))
    for k, pin in (("freeze", fp), ("draw", dp), ("ledger", lp)):
        if sha(request[k+"_sha256"]) != pin:
            issues.append(k.upper()+"_PIN")
    for expected, pin, issue in ((expect_freeze_sha256, fp, "INDEPENDENT_FREEZE_PIN"),
                                 (expect_draw_sha256, dp, "INDEPENDENT_DRAW_PIN"),
                                 (expect_sha256, lp, "INDEPENDENT_PIN")):
        if expected is not None and sha(expected) != pin:
            issues.append(issue)
    require(type(records) is dict and len(records) <= 64, "expected records by selected ID")
    for name in records:
        identifier(name)
    extra = sorted(records.keys() - {row["id"] for row in selected})
    if extra:
        issues.append("EXTRA_RECORD")
    cases = []
    for sample in selected:
        name, previous, attempts = sample["id"], instant(draw["at"]), []
        for i, row in enumerate(rows(records.get(name, []), "attempts", 0, 32), 1):
            entry = _attempt(row, i, sample, frozen, previous, closed, seen)
            previous = instant(row["reviewed_at"])
            attempts.append(entry)
            if entry["issues"]:
                issues.append("ATTEMPT_RULES")
        cases.append(dict(id=name, source=sample["source"], attempts=attempts))
    for case in cases:
        attempts = case["attempts"]
        first = attempts[0] if attempts else {}
        passed = not issues and first.get("threshold_met", False)
        case.update(unanswered=not attempts, points=0 if issues else first.get("reported_points", 0),
                    first_pass=passed, recovered=bool(attempts and not issues and not passed and
                                                    attempts[-1]["threshold_met"]),
                    physical=first.get("physical", "UNVERIFIED"),
                    reported_success=passed and first["physical"] == "PASS")
    cohorts = {source:_count([c for c in cases if c["source"] == source], maximum) for source in SOURCES}
    return dict(schema=1, version=__version__, frozen_version=frozen["bindings"]["version"],
                status="FAIL" if issues else "UNVERIFIED", rule_status="FAIL" if issues else "PASS",
                freeze_sha256=fp, draw_sha256=dp, ledger_sha256=lp, input_sha256=api.digest(request),
                pins_supplied=dict(freeze=expect_freeze_sha256 is not None,
                                   draw=expect_draw_sha256 is not None, ledger=expect_sha256 is not None),
                issues=sorted(set(issues)), extra=extra, planned=frozen["size"],
                planned_possible=frozen["size"]*maximum,
                cases=cases, totals=_count(cases, maximum), cohorts=cohorts,
                reported_external_successes=cohorts["external_new"]["reported_successes"],
                confirmed_external_successes=None, files_checked=False, native_status="NOT_RUN",
                engineering_release=False, safety_release=False,
                unchecked=["authorship", "independence", "novelty", "difficulty", "timestamps",
                           "history_completeness", "actual_tools", "evidence_contents", "physical_results"])


def _count(cases, maximum):
    attempts = [entry for case in cases for entry in case["attempts"]]
    return dict(selected=len(cases), unanswered=sum(c["unanswered"] for c in cases),
                points=sum(c["points"] for c in cases), possible=maximum*len(cases),
                attempts=len(attempts), failed_attempts=sum(a["review"] == "FAIL" or
                    a["physical"] == "FAIL" or bool(a["issues"]) or
                    (a["review"] == "PASS" and not a["threshold_met"]) for a in attempts),
                first_passes=sum(c["first_pass"] for c in cases), recovered=sum(c["recovered"] for c in cases),
                physical={s:sum(c["physical"] == s for c in cases) for s in STATES},
                reported_successes=sum(c["reported_success"] for c in cases))
