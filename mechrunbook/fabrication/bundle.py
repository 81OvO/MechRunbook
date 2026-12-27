"""Write only fresh directories and replay from pinned request and package bytes."""
from pathlib import Path

from .. import __version__, api, artifacts
from ..agent.cli import _digest, _json, _regular, _write
from ..solid.spec import require


def base(operation):
    return dict(tool="fabrication "+operation, schema=1, version=__version__, unit="mm",
                angle_unit="deg", native_status="NOT_RUN", engineering_release=False,
                manufacturing_release=False, safety_release=False)


def read(path):
    try:
        return artifacts.read_request(path)
    except RecursionError as exc:
        raise ValueError("excessive nesting") from exc


def render(request):
    from .design import resolve
    from ..solid.bundle import _kernel
    source = _json(request)
    require(len(source) <= 1048576, "canonical input exceeds 1 MiB")
    model = resolve(request)
    k = _kernel()
    from .geometry import exchange
    report = dict(base("build"), type=model["type"], revision=model["revision"],
                  input_sha256=api.digest(request), ocp=k.OCP.__version__, issues=[])
    files = {"input.json": source}
    if model["type"] == "sheet":
        from .sheet import fabricate
    else:
        from .frame import fabricate
    try:
        bodies, plan = fabricate(k, model, report, files)
        report["geometry"] = exchange(k, bodies, files)
    except Exception as exc:
        # OCP exception types do not all derive from Standard_Failure.
        if type(exc).__module__.startswith("OCP."):
            raise ValueError("OCCT fabrication failed: "+str(exc)) from exc
        raise
    if model["type"] == "sheet":
        expected = sorted(b["inside_radius_mm"]+t for b in model["bends"] for t in (0, model["thickness_mm"]))
        actual = sorted(r for body in report["geometry"]["readback"].values() for r in body["cylinder_radii_mm"])
        require(len(actual) == len(expected) and all(abs(a-b) <= 1e-5 for a, b in zip(actual, expected)),
                "STEP bend radii mismatch")
    report["status"] = "FAIL" if report["issues"] else "SCREENED"
    report["native_plan"] = "BLOCKED" if report["issues"] else "PREPARED"
    files["native.json"] = _json(dict(schema=1, unit="mm", input_sha256=report["input_sha256"],
                                      status=report["native_plan"], parts=plan))
    files["result.json"] = _json(report)
    files["manifest.json"] = _json(dict(schema=1, generator="fabrication.v1", version=__version__,
                                        files={name: _digest(data) for name, data in files.items()}))
    report["manifest_sha256"] = _digest(files["manifest.json"])
    return report, files


def build(request, *, out=None):
    """Compute a complete in-memory package and optionally write it to a new directory."""
    if out is not None:
        root = Path(out)
        require(not (root.exists() or root.is_symlink() or root.is_junction()), "fresh directory required")
    report, files = render(request)
    if out is not None:
        _write(root, files)
    return report


def verify(folder, *, expect_sha256):
    """Recompute and byte-compare all files. A reproducible FAIL stays FAIL."""
    root = Path(folder)
    _regular(root, True)
    for name in ("manifest.json", "input.json"):
        _regular(root/name)
    raw = artifacts._read(root/"manifest.json", 65536)
    require(type(expect_sha256) is str and _digest(raw) == expect_sha256.lower(),
            "wrong fabrication manifest pin")
    try:
        doc = artifacts.decode(raw)
    except RecursionError as exc:
        raise ValueError("excessive manifest nesting") from exc
    require(type(doc) is dict and doc.get("generator") == "fabrication.v1" and
            doc.get("version") == __version__ and type(doc.get("files")) is dict and
            doc["files"].get("input.json") == _digest(artifacts._read(root/"input.json", 1048576)),
            "stale request or generator")
    report, files = render(read(root/"input.json"))
    require({entry.name for entry in root.iterdir()} == files.keys(), "unexpected inventory")
    for name, content in files.items():
        target = root/name
        _regular(target)
        require(target.stat().st_size == len(content) and target.read_bytes() == content,
                "rebuilt content differs for "+name)
    return dict(report, tool="fabrication verify", verified=True)
