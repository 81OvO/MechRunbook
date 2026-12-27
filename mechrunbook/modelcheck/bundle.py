"""Pin imported sources, rebuild, publish and verify a self-contained geometry audit."""
from functools import wraps
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from ..solid.spec import require
from .spec import (LENGTH, LIMITS, MAX_INPUT, MAX_OUTPUT, MAX_SOURCES, MAX_STEP, VOLUME, check_pin, validate)


def header(op):
    return dict(tool="modelcheck " + op, schema=1, version=__version__, native_status="NOT_RUN",
                engineering_release=False, manufacturing_release=False, safety_release=False,
                units=dict(length="mm", volume="mm3", density="kg/m3", mass="kg"),
                material_status="DECLARED_ONLY", physical_identity_status="UNVERIFIED")


def tools():
    return dict(header("tools"), status="OK", api="mechrunbook.modelcheck",
                guide="examples/modelcheck/README.md",
                commands=["measure FILE [--expect-sha256 HEX]", "build INPUT --out NEW",
                          "verify DIR --expect-sha256 HEX"],
                example="examples/modelcheck/fixture.json", counterexample="examples/modelcheck/swap.json",
                scope="STEP solids, assigned stock, selected static interfaces and revision changes",
                budget_limits=LIMITS, step_bytes=MAX_STEP, input_bytes=MAX_INPUT)


def read(path):
    return artifacts.decode(artifacts._read(path, MAX_INPUT))


def _geometry():
    try:
        from . import geometry
    except (ImportError, OSError) as exc:
        raise RuntimeError("modelcheck requires cadquery-ocp-novtk 8 for geometry") from exc
    return geometry


def _resolve(base, name):
    _regular(base, True)
    path = base
    for piece in name.split("/")[:-1]:
        path = path/piece
        _regular(path, True)
    path = path/name.split("/")[-1]
    _regular(path)
    return path


def _sources(request, root, stored):
    files, total = {}, 0
    refs = list(request["parts"].values()) + [r["assembly"] for r in request["revisions"]]
    seen = {}
    for ref in refs:
        if "step" not in ref:
            continue
        sha = check_pin(ref["sha256"])
        name = "source-" + sha + ".step"
        key = name if stored else ref["step"]
        if key in seen:
            require(seen[key] == sha, "conflicting STEP digests")
            continue
        path = _resolve(root, key)
        total += path.stat().st_size
        require(total <= MAX_SOURCES, "STEP sources exceed byte budget")
        data = artifacts._read(path, MAX_STEP)
        require(_digest(data) == sha, "wrong STEP pin for " + ref["step"])
        seen[key], files[name] = sha, data
    return files


def _source(files, ref):
    return files["source-" + check_pin(ref["sha256"]) + ".step"]


def _kernel_errors(fn):
    # Several Python bindings expose native errors as direct Exception subclasses.
    @wraps(fn)
    def call(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            if type(exc).__module__.startswith("OCP."):
                raise ValueError("OCCT could not process this geometry: " + type(exc).__name__) from exc
            raise
    return call


@_kernel_errors
def measure(path, *, expect_sha256=None):
    """Return actual world-frame solids and analytic surfaces without interpreting a BOM."""
    src = Path(path)
    _regular(src)
    require(src.suffix.lower() in (".stp", ".step"), "expected STEP or STP")
    data = artifacts._read(src, MAX_STEP)
    sha = _digest(data)
    if expect_sha256 is not None:
        require(check_pin(expect_sha256) == sha, "wrong STEP pin")
    g = _geometry()
    budget = g.Budget({})
    result = dict(header("measure"), input_sha256=sha, ocp=g.k.OCP.__version__, work=budget.used)
    try:
        bodies = g.read_step(data, budget)
        return dict(result, status="OK", body_count=len(bodies), bodies=[m for _, m in bodies],
                    volume_mm3=sum(m["volume_mm3"] for _, m in bodies))
    except g.Pending as exc:
        return dict(result, status="UNVERIFIED", pending=[str(exc)])


def _parts(request, files, budget, g):
    from ..solid import shape
    parts = {}
    for key, p in sorted(request["parts"].items()):
        if "solid" in p:
            parts[key] = g.inspect([shape(p["solid"])], budget)
        else:
            parts[key] = g.read_step(_source(files, p), budget)
    return parts


def _status(row):
    return "FAIL" if row["failures"] else "UNVERIFIED" if row["pending"] else "OK"


def _audit(request, files):
    g = _geometry()
    from . import interfaces, matching, revisions
    budget = g.Budget(request.get("budget", {}))
    result = dict(header("build"), input_sha256=_digest(files["input.json"]), ocp=g.k.OCP.__version__,
                  budget=budget.limits, work=budget.used,
                  scope="Declared occupancy and stock, selected checks and adjacent edits in STEP solids",
                  limits=dict(length_mm=LENGTH, volume_mm3=VOLUME),
                  revisions=[], failures=[], pending=[])
    previous = prior_assignment = None
    try:
        parts = _parts(request, files, budget, g)
    except g.Pending as exc:
        result["pending"].append(str(exc))
        parts = None
    for sequence, r in enumerate(request["revisions"], 1):
        key = f"r{sequence:03}"
        row = dict(id=r["id"], evidence=key+".json", failures=[], pending=[], checks=[],
                   interference=dict(complete=False), changes=[])
        assigned = None
        observed = []
        try:
            if parts is None:
                raise g.Pending("PARTS_NOT_MEASURED")
            assy = r["assembly"]
            if "compose" in assy:
                row["source"] = "COMPOSED"
                data = g.export([s for _, s in matching.placed(assy["compose"], parts)])
            else:
                row["source"] = "IMPORTED"
                data = _source(files, assy)
            row["step_sha256"] = _digest(data)
            require(sum(map(len, files.values()))+len(data) <= MAX_OUTPUT, "bundle byte budget exceeded")
            files[key+".step"] = data
            observed = g.read_step(data, budget)
            expected = matching.placed(r["instances"], parts)
            assigned = matching.match(expected, observed, budget, row)
            if assigned is not None:
                matching.ledger(r, assigned, request["materials"], row)
                for spec in r.get("checks", []):
                    try:
                        check = interfaces.run(spec, assigned, budget)
                    except g.Pending as exc:
                        check = dict(status="UNVERIFIED", pending=[str(exc)])
                    row["checks"].append(dict(spec, **check))
                    row["pending"].extend(check.get("pending", []))
                    if check["status"] != "OK":
                        field = "pending" if check["status"] == "UNVERIFIED" else "failures"
                        row[field].append("INTERFACE:" + spec["id"])
                if previous:
                    if prior_assignment is None:
                        row["pending"].append("PREVIOUS_UNRESOLVED")
                    else:
                        revisions.compare(previous, r, prior_assignment, assigned, budget, row)
        except g.Pending as exc:
            row["pending"].append(str(exc))
        if observed and r.get("interference", "all") == "all":
            try:
                matching.interference(observed, budget, row)
            except g.Pending as exc:
                row["pending"].append(str(exc))
        row["pending"] = list(dict.fromkeys(row["pending"]))
        row["status"] = _status(row)
        files[key+".json"] = _json(dict(row, bodies=[m for _, m in observed]))
        result["revisions"].append(row)
        for name in ("pending", "failures"):
            result[name].extend(r["id"] + "/" + issue for issue in row[name])
        previous, prior_assignment = r, assigned
    return dict(result, status=_status(result))


@_kernel_errors
def _render(request, base, stored=False):
    validate(request)
    encoded = _json(request)
    require(len(encoded) <= MAX_INPUT, "canonical input too large")
    sources = _sources(request, base, stored)
    files = {"input.json": encoded, **sources}
    result = _audit(request, files)
    files["result.json"] = _json(result)
    table = ["revision,id,part,material,density_kg_m3,solids,volume_mm3,mass_kg,cx_mm,cy_mm,cz_mm"]
    for r in result["revisions"]:
        for p in r.get("instances", []):
            values = [r["id"], p["id"], p["part"], p["material"], p["density_kg_m3"],
                      len(p["body_numbers"]), p["volume_mm3"], p["mass_kg"], *p["center_mm"]]
            table.append(",".join(map(str, values)))
    files["instances.csv"] = ("\n".join(table)+"\n").encode("ascii")
    files["manifest.json"] = _json(dict(schema=1, generator="modelcheck.v1", version=__version__,
                                        files={k: _digest(v) for k, v in files.items()}))
    require(sum(map(len, files.values())) <= MAX_OUTPUT, "bundle byte budget exceeded")
    result["manifest_sha256"] = _digest(files["manifest.json"])
    return result, files


def build(request, *, out=None, base_dir="."):
    """Read each source under base_dir. If requested, publish a fresh, portable bundle."""
    if out is not None:
        dest = Path(out)
        require(not (dest.exists() or dest.is_symlink() or dest.is_junction()), "choose a new directory")
    result, files = _render(request, Path(base_dir))
    if out is not None:
        _write(dest, files)
    return result


def verify(folder, *, expect_sha256):
    """Recreate the complete inventory, including every imported source, from the trusted pin."""
    root = Path(folder)
    _regular(root, True)
    for filename in ("manifest.json", "input.json"):
        _regular(root/filename)
    raw = artifacts._read(root/"manifest.json", 1024**2)
    require(_digest(raw) == check_pin(expect_sha256), "wrong modelcheck manifest pin")
    data = artifacts._read(root/"input.json", MAX_INPUT)
    manifest = artifacts.decode(raw)
    require(manifest["version"] == __version__ and manifest["generator"] == "modelcheck.v1" and
            manifest["files"]["input.json"] == _digest(data), "changed input, generator or version")
    result, files = _render(artifacts.decode(data), root, stored=True)
    require({p.name for p in root.iterdir()} == files.keys(), "unexpected inventory")
    for name, content in files.items():
        path = root/name
        _regular(path)
        require(path.stat().st_size == len(content) and path.read_bytes() == content, "changed " + name)
    return dict(result, tool="modelcheck verify", verified=True)
