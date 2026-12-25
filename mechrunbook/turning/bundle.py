"""Build and pin review-only deliveries, retaining even failed design screens."""
import csv
from io import StringIO
from pathlib import Path

from .. import __version__, artifacts
from ..agent.cli import _digest, _json, _read, _regular, _write
from ..solid.spec import require
from .check_sheet import check
from .review import review


def _inspection(plan):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(plan[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(plan)
    return stream.getvalue().encode("ascii")


def _package(request, saved=None):
    result = review(request)
    source = _json(request)
    require(len(source) <= 1048576, "canonical input exceeds 1 MiB")
    try:
        from .geometry import construct
    except (ImportError, OSError) as exc:
        raise RuntimeError("turning needs cadquery-ocp-novtk 8, see examples/turning/README.md") from exc
    from .sheet import profile_dxf, sheet
    files = {"input.json": source, "inspection.csv": _inspection(result["inspection"])}
    for part in request["parts"]:
        pid = part["id"]
        detail = result["parts"][pid]
        name = pid + ".step"
        prior = saved/name if saved is not None else None
        if prior is not None:
            _regular(prior)
        try:
            files[name], detail["geometry"] = construct(detail, prior)
        except Exception as exc:
            raise ValueError(f"{pid} STEP construction or readback: {exc}") from exc
        svg = sheet(part, detail["profile"], result["screening_status"])
        dxf = profile_dxf(part, detail["profile"])
        detail["drawing_checks"] = check(part, detail, svg, dxf)
        files[pid+".svg"] = svg.encode("utf-8")
        files[pid+".dxf"] = dxf.encode("ascii")
    files["result.json"] = _json(result)
    files["manifest.json"] = _json(dict(schema=1, generator="turning.v1", version=__version__,
                                        files={k:_digest(v) for k, v in files.items()}))
    return result, files


def _summary(result, root, files, verified):
    screen = result["screening_status"]
    status = "VERIFIED" if verified else "BUILT"
    return dict(schema=1, version=__version__, status=status if screen == "PASS" else "FAIL",
                screening_status=screen, verified=verified, engineering_release=False,
                native_status="NOT_RUN", failed=result["failed"], parts=len(result["parts"]),
                directory=str(root), artifact=str(root/"result.json"),
                manifest_sha256=_digest(files["manifest.json"]))


def build(request, out):
    """Create a fresh review bundle after STEP feature checks."""
    root = Path(out)
    if root.exists() or root.is_symlink() or root.is_junction():
        raise FileExistsError(f"choose a new directory: {root}")
    result, files = _package(request)
    _write(root, files)
    return _summary(result, root, files, False)


def verify(out, *, expect_sha256):
    """Check the caller's retained manifest pin and rebuild every file."""
    root = Path(out)
    _regular(root, True)
    for name in ("input.json", "manifest.json"):
        _regular(root/name)
    require(type(expect_sha256) is str and
            _digest(artifacts._read(root/"manifest.json", 16384)) == expect_sha256.lower(),
            "manifest differs from pinned SHA-256")
    result, files = _package(_read(root/"input.json"), root)
    require({p.name for p in root.iterdir()} == files.keys(), "unexpected file set")
    for name, data in files.items():
        path = root/name
        _regular(path)
        require(path.stat().st_size == len(data) and path.read_bytes() == data,
                "recomputed output differs: " + name)
    return _summary(result, root, files, True)
