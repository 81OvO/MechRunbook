"""Read bounded evidence and replay linked design packages under a caller-selected root."""
from hashlib import sha256
from math import dist
from pathlib import Path

from .. import api, artifacts, design
from ..agent.cli import _regular
from ..solid.spec import require
from .records import relative, sha
from .review import review


def _path(root, value, folder=False):
    path = root
    pieces = relative(value).split("/")
    for i, name in enumerate(pieces):
        path = path/name
        _regular(path, folder or i < len(pieces)-1)
    return path


def _hash(path):
    require(path.stat().st_size > 0, "empty evidence")
    checksum = sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024*1024):
            checksum.update(chunk)
    return checksum.hexdigest()


def _moved(first, other):
    # Use the assembly contact and basis tolerances to reject rounding noise.
    for name, (xyz, axes) in first.items():
        pos, basis = other[name]
        if dist(xyz, pos) > 1e-7 or any(dist(a, b) > 1e-10 for a,b in zip(axes, basis, strict=True)):
            return True
    return False


def _design(root, row, case):
    folder = _path(root, row["design_dir"], True)
    checked = design.verify(folder, expect_sha256=row["manifest_sha256"])
    graph = artifacts.decode(artifacts._read(folder/"calculation/input.json", 4194304))
    assy = artifacts.decode(artifacts._read(folder/"assembly/result.json", 64*1024*1024))
    frames = assy["motion"]["frames"]
    moving = bool(frames) and any(_moved(frames[0]["poses"], f["poses"]) for f in frames[1:])
    issues = case["issues"]
    if api.digest(graph) != case["calculation_sha256"]:
        issues.append("DESIGN_GRAPH_CHANGED")
    if checked["status"] != "PASS":
        issues.append("DESIGN_FAILED")
    if not moving or checked["dof"] < 1:
        issues.append("NO_MOTION")
    case["design"] = dict(status=checked["status"], dof=checked["dof"], samples=checked["samples"],
                          sampled_motion=moving, parts=checked["part_count"], instances=checked["instance_count"],
                          sheets=sorted(checked["sheets"]), verified=checked["verified"])


def verify(request, *, root, expect_sha256):
    """Recompute the record and check every submitted evidence file and design."""
    result = review(request, expect_sha256=sha(expect_sha256))
    base = Path(root)
    _regular(base, True)
    for name, case in result["cases"].items():
        row = request["results"][name]
        checked = {}
        for category, record in sorted(row["evidence"].items()):
            try:
                checked[category] = _hash(_path(base, record["path"])) == record["sha256"]
            except (OSError, ValueError):
                checked[category] = False
            if not checked[category]:
                case["issues"].append("EVIDENCE_"+category.upper())
        case["file_matches"] = checked
        try:
            _design(base, row, case)
        except (OSError, ValueError, TypeError, ArithmeticError, LookupError, RuntimeError) as exc:
            case["issues"].append("DESIGN_REPLAY")
            case["design_error"] = str(exc)
        case["status"] = "FAIL" if case["issues"] else "PASS"
    result["files_checked"] = True
    result["failed_cases"] = [k for k,v in result["cases"].items() if v["issues"]]
    if result["failed_cases"]:
        result.update(status="FAIL", screening_status="FAIL")
    return dict(result, verification_sha256=api.digest(result))
