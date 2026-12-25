"""Review a baseline and independent, revision-bound module substitutions."""
from ..api import digest
from ..solid.spec import require
from . import inputs, interfaces, performance, service


def _variant(spec, replacement, fail):
    modules = spec["modules"].copy()
    name = replacement["module"]
    old = modules[name]
    new = old | replacement["patch"]
    if old["revision"] != replacement["base_revision"]:
        fail("STALE_BASE", name)
    if old["revision"] == new["revision"]:
        fail("UNCHANGED_REVISION", name)
    for key in ("hazards", "remove_after"):
        lost = sorted(set(old[key])-set(new[key]))
        if lost:
            fail("REMOVED_DEPENDENCY", name, field=key, missing=lost)
    # Preserve the binding of shared supplies across drop-in substitutions.
    for key in sorted(old["ports"].keys() & new["ports"].keys()):
        if old["ports"][key]["pool"] != new["ports"][key]["pool"]:
            fail("POOL_REASSIGNMENT", name+"."+key)
    modules[name] = new
    return modules


def _scenario(spec, replacement=None):
    issues = []

    def fail(code, key, **detail):
        issues.append(dict(code=code, id=key, **detail))

    modules = spec["modules"] if replacement is None else _variant(spec, replacement, fail)
    data = {}
    for section in (interfaces, performance, service):
        data.update(section.inspect(spec, modules, fail))
    return dict(status="FAIL" if issues else "PASS", issues=issues, modules_sha256=digest(modules),
                revisions={k:v["revision"] for k,v in modules.items()}, **data)


def review(request, *, expect_sha256=None):
    """Compute all cases from data only. The optional pin covers the inputs and the full review."""
    spec = inputs.validate(request)
    primary = _scenario(spec)
    alternatives = {}
    seen = set()
    for key, replacement in spec["replacements"].items():
        revision = replacement["module"], replacement["patch"]["revision"]
        require(revision not in seen, "repeated replacement revision for the same module")
        seen.add(revision)
        alternatives[key] = _scenario(spec, replacement)
    failures = [key for key, value in alternatives.items() if value["issues"]]
    failed = bool(primary["issues"] or failures)
    result = dict(schema=1, status="FAIL" if failed else "UNVERIFIED",
                  screening_status="FAIL" if failed else "PASS",
                  inputs=spec, input_sha256=digest(spec), baseline=primary, replacements=alternatives,
                  failed_replacements=failures, native_status="NOT_RUN", engineering_release=False,
                  unchecked=["physical_interfaces", "moving_operation_clearance", "isolation_execution",
                             "source_authenticity", "simultaneous_substitutions", "field_throughput"])
    result["review_sha256"] = digest(result)
    if expect_sha256 is not None:
        require(type(expect_sha256) is str and result["review_sha256"] == expect_sha256.lower(),
                "system review differs from independent pin")
    return result
