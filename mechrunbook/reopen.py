"""Audit portable CAD packages and archived host records without opening CAD."""
import hashlib
import math
from pathlib import Path, PureWindowsPath
import re

from .sweep import require, fields, name, seq, vec, dot, cross, count, scalar


def _leaf(s):
    name(s)
    p = PureWindowsPath(s)
    require(p.name == s and not p.is_reserved() and s not in (".", "..")
            and not re.search(r'[<>:"/\\|?*\x00-\x1f]|[. ]$', s), "expected plain peer filename")
    return s


def _root(s):
    require(type(s) is str, "expected absolute directory")
    p = PureWindowsPath(s)
    require(p.is_absolute() and re.fullmatch("[a-zA-Z]:", p.drive) and ".." not in p.parts,
            "expected a local drive and absolute directory")
    for item in p.parts[1:]:
        _leaf(item)
    return p


def _manifest(files):
    require(type(files) is dict and len(files) <= 5000, "expected filename to SHA-256 mapping")
    for k, v in files.items():
        _leaf(k)
        require(type(v) is str and re.fullmatch("[0-9a-f]{64}", v), "expected lowercase SHA-256")
    require(len({k.casefold() for k in files}) == len(files), "duplicate or ambiguous filenames")
    return files


def inventory(directory, files):
    """Read only the explicitly listed regular files under a caller-selected folder."""
    root = Path(directory).resolve(strict=True)
    require(root.is_dir(), "expected package directory")
    result = {}
    for k in _manifest(files):
        path = root / k
        if not path.exists():
            continue
        require(not path.is_symlink() and not path.is_junction() and path.is_file()
                and path.resolve().parent == root, "invalid package member")
        with path.open("rb") as stream:
            result[k] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def _body_table(rows):
    require(type(rows) is dict and len(rows) <= 50000, "invalid body inventory")
    for k, x in rows.items():
        name(k)
        fields(x, "center_mm volume_mm3 faces")
        vec(x["center_mm"])
        require(scalar(x["volume_mm3"], 1e16) > 0, "invalid volume")
        count(x["faces"], 1, 10**8)
    return rows


def _poses(poses):
    require(type(poses) is dict, "expected pose map")
    for key, pose in poses.items():
        _leaf(key)
        x = vec(pose, 12)
        u, v, w = x[0:3], x[3:6], x[6:9]
        require(max(abs(math.hypot(*a)-1) for a in (u, v, w)) < 1e-7
                and abs(dot(u, v)) < 1e-7 and math.dist(cross(u, v), w) < 1e-7,
                "expected right-handed rigid rotation")
    return poses


def _fixed(table):
    require(type(table) is dict and all(type(v) is bool for v in table.values()), "expected fixed flags")
    for k in table:
        _leaf(k)
    return table


def _host(row):
    if row is None:
        return "UNVERIFIED"
    fields(row, "exit worker events closed")
    for x in [row["exit"], row["worker"], *seq(row["events"], 0, 10000)]:
        count(x, -2**31, 2**32-1)
    require(type(row["closed"]) is bool, "invalid close record")
    if row["exit"] or row["worker"] not in (0, 3) or row["events"] or not row["closed"]:
        return "ERROR"
    return "UNVERIFIED" if row["worker"] == 3 else "PASS"


def _roll(values):
    return max(values, key=("PASS", "UNVERIFIED", "FAIL", "ERROR").index, default="UNVERIFIED")


def review(data, *, package=None):
    """Check records against a separately retained specification and optional local files."""
    fields(data, "revision kind entry files bodies poses fixed purpose relocation center_mm relative_volume runs")
    revision = name(data["revision"])
    entry = _leaf(data["entry"])
    files = _manifest(data["files"])
    require(entry in files and type(data["relocation"]) is bool, "missing entry or relocation flag")
    peers = files.keys()-{entry}
    native = data["kind"] == "assembly"
    require(data["kind"] in ("assembly", "part", "AP203", "AP214"), "unknown document kind")
    require(entry.lower().endswith((".sldasm",) if native else (".sldprt",) if data["kind"] == "part"
                                  else (".step", ".stp")), "kind/extension mismatch")
    require((native and peers and all(k.lower().endswith(".sldprt") for k in peers))
            or (not native and not peers), "expected a flat assembly or standalone geometry")
    expected = _body_table(data["bodies"])
    fixed = _fixed(data["fixed"])
    poses = _poses(data["poses"])
    require(expected and fixed.keys() == peers and (not poses or poses.keys() == peers),
            "missing expected bodies or component specification")
    purpose = data["purpose"]
    require(purpose in ("geometry", "motion", "limited"), "invalid purpose")
    center = scalar(data["center_mm"])
    volume = scalar(data["relative_volume"], 1.)
    require(center >= 0 and 0 <= volume < 1, "invalid tolerances")
    disk = inventory(package, files) if package is not None else None
    rows, roots, ids = [], set(), set()
    for run in seq(data["runs"], 0, 1000):
        fields(run, "id revision directory files opens rebuilds references bodies poses fixed host")
        token = name(run["id"])
        require(token not in ids, "duplicate session")
        ids.add(token)
        root = _root(run["directory"])
        failed, pending = [], []
        if revision != run["revision"]:
            failed.append("wrong_revision")
        if files != _manifest(run["files"]):
            failed.append("missing_or_changed_files")
        refs = []
        for s in seq(run["references"], 0, 5000):
            require(type(s) is str, "invalid reference")
            p = PureWindowsPath(s)
            if p.parent != root or ".." in p.parts or not p.name:
                failed.append("nonlocal_reference")
            refs.append(p.name)
        if len(refs) != len(peers) or set(refs) != peers:
            failed.append("broken_dependencies")
        warnings = []
        for opened in seq(run["opens"], 0, 5000):
            fields(opened, "file error warning")
            if opened["file"] != entry or count(opened["error"], 0, 2**32-1):
                failed.append("open_error")
            warning = opened["warning"]
            if warning is None:
                pending.append("unrecorded_warning")
            else:
                count(warning, 0, 2**32-1)
            warnings.append(warning)
        if not warnings:
            pending.append("no_open")
        if any(x not in (None, 0, 32) for x in warnings):
            pending.append("unresolved_warning")
        rebuilt = seq(run["rebuilds"], 0, 100000)
        for b in rebuilt:
            fields(b, "ok pending")
            if b["ok"] is not True or count(b["pending"], 0, 10**8):
                failed.append("rebuild_failure")
        if native or data["kind"] == "part" or any(w and w & 32 for w in warnings):
            if len(rebuilt) < max(1, len(warnings)):
                pending.append("missing_rebuild")
        bodies = _body_table(run["bodies"])
        centers, volumes = [0.], [0.]
        if expected.keys() != bodies.keys():
            failed.append("body_set")
        for k in sorted(expected.keys() & bodies.keys()):
            x, y = expected[k], bodies[k]
            centers.append(math.dist(x["center_mm"], y["center_mm"]))
            volumes.append(abs(y["volume_mm3"]/x["volume_mm3"]-1))
            if x["faces"] != y["faces"] or centers[-1] > center or volumes[-1] > volume:
                failed.append("body:"+k)
        measured = _poses(run["poses"])
        if measured.keys() != poses.keys():
            failed.append("pose_set")
        for k in sorted(poses.keys() & measured.keys()):
            if (math.dist(measured[k][:9], poses[k][:9]) > 1e-7 or
                    math.dist(measured[k][9:], poses[k][9:]) > center):
                failed.append("pose:"+k)
        actual = _fixed(run["fixed"])
        if fixed != actual:
            failed.append("fixation_mismatch")
        if not failed and not pending:
            roots.add(root)
        opened_status = "FAIL" if failed else "UNVERIFIED" if pending else "PASS"
        movement = "UNVERIFIED"
        if not native or not actual or all(actual.values()):
            movement = "FAIL"
        rows.append(dict(id=token, open_status=opened_status, host_status=_host(run["host"]),
                         motion_status=movement, opens=len(warnings), warning_codes=warnings,
                         rebuilds=len(rebuilt), body_count=len(bodies), face_count=sum(b["faces"] for b in bodies.values()),
                         max_center_mm=max(centers) if len(centers)>1 else None,
                         max_relative_volume=max(volumes) if len(volumes)>1 else None,
                         failed=sorted(set(failed)), unresolved=pending))
    open_status = _roll([x["open_status"] for x in rows])
    host = _roll([x["host_status"] for x in rows])
    motion = _roll([x["motion_status"] for x in rows])
    if not rows and (not native or all(fixed.values())):
        motion = "FAIL"
    relocation = "PASS" if len(roots) >= 2 else "UNVERIFIED"
    package_status = "NOT_RUN" if disk is None else "PASS" if disk == files else "FAIL"
    criteria = [open_status]
    if data["relocation"]:
        criteria.append(relocation)
    if purpose != "geometry":
        criteria.append(motion)
    if disk is not None:
        criteria.append(package_status)
    functional = _roll(criteria)
    return dict(status=_roll([functional,host]), revision=revision, kind=data["kind"],
                open_status=open_status, verified_directories=len(roots), relocation_status=relocation,
                package_status=package_status, package_mismatches=[] if disk is None else
                sorted(k for k in files if disk.get(k) != files[k]), motion_status=motion,
                orientation_checked=bool(poses) and open_status=="PASS", host_status=host,
                functional_status=functional, sessions=rows, manual_drag_verified=False,
                other_machine_verified=False, permanent_limits_verified=False,
                engineering_release=False, safety_release=False)
