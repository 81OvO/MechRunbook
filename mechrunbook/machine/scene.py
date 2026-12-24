"""Sampled 3-D assembly simulation. No CAD host or project code runs here."""
import itertools
import math
import re
from hashlib import sha256
import json

from .geometry import EPS, body, locate, quick_bound, separation


def _digest(spec):
    return sha256(json.dumps(spec, sort_keys=True, allow_nan=False,
                             separators=(",", ":")).encode("ascii")).hexdigest()


def _require(condition, message):
    if not condition:
        raise ValueError("scene: " + message)


def _fields(value, required, optional=()):
    _require(isinstance(value, dict) and set(required) <= value.keys()
             and value.keys() <= set(required) | set(optional),
             f"expected fields {required}, optional {optional}")


def _number(value, name, low=-1e7):
    _require(type(value) in (int, float) and low <= value <= 1e7,
             f"{name} must be a finite number in [{low}, 1e7]")
    return value


def _vector(value, length, name, low=-1e7):
    _require(isinstance(value, list) and len(value) == length,
             f"expected {length} values for {name}")
    for x in value:
        _number(x, name, low)


def _id(key):
    _require(isinstance(key, str) and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", key),
             "invalid ID")
    return key


def _mass(key, part):
    _require(isinstance(part, dict), f"invalid part {key}")
    common = ("shape", "material")
    quantity = ("mass_kg",) if "mass_kg" in part else ("density_kg_m3",)
    if part.get("shape") == "box":
        _fields(part, common + ("size_mm",) + quantity)
        _vector(part["size_mm"], 3, key + ".size_mm", 1e-6)
        volume = math.prod(part["size_mm"])
    else:
        _fields(part, common + ("radius_mm", "height_mm") + quantity)
        _require(part["shape"] == "cylinder", f"invalid shape for {key}")
        r = _number(part["radius_mm"], key + ".radius_mm", 1e-6)
        h = _number(part["height_mm"], key + ".height_mm", 1e-6)
        volume = math.pi * r**2 * h
    mat = part["material"]
    _require(isinstance(mat, str) and 1 <= len(mat) <= 80
             and mat.isprintable() and mat[0].isalnum(), f"invalid material for {key}")
    value = _number(part[quantity[0]], key + "." + quantity[0], 1e-12)
    return value if "mass_kg" in part else volume * 1e-9 * value


def _prepare(spec):
    _fields(spec, ("parts", "nodes", "frames"), ("clearance_mm", "exclude"))
    _number(spec.get("clearance_mm", 0), "clearance_mm", 0)
    parts = spec["parts"]
    _require(isinstance(parts, dict) and 1 <= len(parts) <= 96, "expected 1..96 parts")
    unit = {_id(k): _mass(k, p) for k, p in sorted(parts.items(), key=lambda kv: str(kv[0]))}
    nodes = spec["nodes"]
    _require(isinstance(nodes, list) and 1 <= len(nodes) <= 192, "expected 1..192 nodes")
    raw, ordered, joints, bodies = {}, {}, {}, {}
    for n in nodes:
        _fields(n, ("id",), ("parent", "part", "xyz_mm", "rpy_deg", "joint"))
        name = _id(n["id"])
        _require(name not in raw, f"duplicate node {name}")
        raw[name] = n
        if "part" in n:
            _require(_id(n["part"]) in unit, f"unknown part for {name}")
            bodies[name] = n["part"]
        if "parent" in n:
            _id(n["parent"])
        for field in ("xyz_mm", "rpy_deg"):
            if field in n:
                _vector(n[field], 3, name + "." + field)
        if "joint" in n:
            j = n["joint"]
            _fields(j, ("kind", "axis", "limits"))
            _require(j["kind"] in ("linear", "rotary") and j["axis"] in ("x", "y", "z"),
                     f"invalid joint {name}")
            _vector(j["limits"], 2, name + ".limits")
            _require(j["limits"][0] < j["limits"][1], "limits must increase")
            joints[name] = j
    _require(len(bodies) <= 96 and set(bodies.values()) == set(unit),
             "at most 96 bodies, use every part")
    while raw:
        ready = sorted(k for k, n in raw.items() if "parent" not in n or n["parent"] in ordered)
        _require(ready, "unknown parent or node cycle")
        for key in ready:
            ordered[key] = raw.pop(key)
    frames = spec["frames"]
    _require(isinstance(frames, list) and 1 <= len(frames) <= 512, "expected 1..512 frames")
    previous = None
    for f in frames:
        _fields(f, ("t_s", "q"))
        t = _number(f["t_s"], "t_s", 0)
        _require(previous is None or t - previous >= 1e-12, "frame times must increase")
        previous = t
        _require(isinstance(f["q"], dict) and f["q"].keys() == joints.keys(),
                 "every frame must supply exactly all joint coordinates")
        for key, value in f["q"].items():
            _number(value, key)
    excluded = set()
    _require(isinstance(spec.get("exclude", []), list), "exclude must be a list")
    for e in spec.get("exclude", []):
        _fields(e, ("pair", "reason"))
        pair, reason = e["pair"], e["reason"]
        _require(isinstance(pair, list) and len(pair) == 2 and pair[0] != pair[1]
                 and all(_id(k) in bodies for k in pair), "exclude two distinct bodies")
        _require(isinstance(reason, str) and reason.strip() and len(reason) <= 240
                 and reason.isprintable(), "exclusion requires a reason")
        k = tuple(sorted(pair))
        _require(k not in excluded, "duplicate exclusion")
        excluded.add(k)
    pairs = [p for p in itertools.combinations(sorted(bodies), 2) if p not in excluded]
    return ordered, bodies, joints, unit, pairs


def _motion(joint, key, frames):
    q = [f["q"][key] for f in frames]
    dt = [b["t_s"] - a["t_s"] for a, b in zip(frames, frames[1:])]
    moves = [abs(b - a) for a, b in zip(q, q[1:])]
    return dict(unit="mm" if joint["kind"] == "linear" else "deg",
                min=min(q), max=max(q), travel=max(q)-min(q), path=sum(moves),
                peak_segment_speed=max((x/t for x, t in zip(moves, dt)), default=0))


def simulate(spec):
    """Resolve a machine at each frame and screen all non-excluded pairs."""
    nodes, bodies, joints, unit, pairs = _prepare(spec)
    masses = {k: unit[p] for k, p in bodies.items()}
    total = math.fsum(masses.values())
    subtree = {k: masses.get(k, 0.) for k in nodes}
    for k in reversed(nodes):
        if "parent" in nodes[k]:
            subtree[nodes[k]["parent"]] += subtree[k]
    frames = spec["frames"]
    gap = spec.get("clearance_mm", 0)
    records, issues = [], []
    issue_count = contacts = 0
    worst = None

    def fault(**info):
        nonlocal issue_count
        issue_count += 1
        if len(issues) < 128:
            issues.append(dict(frame=index, t_s=f["t_s"], **info))

    for index, f in enumerate(frames):
        for k, j in joints.items():
            lo, hi = j["limits"]
            if not lo <= f["q"][k] <= hi:
                fault(reason="joint_limit", node=k, actual=f["q"][k], limits=[lo, hi])
        points, axes = locate(nodes, f["q"])
        _require(all(abs(x) <= 1e7 for p in points.values() for x in p),
                 "world coordinate outside supported range")
        solids = {k: body(spec["parts"][p], points[k], axes[k]) for k, p in bodies.items()}
        bounds = {k: b.bounds() for k, b in solids.items()}
        low = [min(a[i] for a, _ in bounds.values()) for i in range(3)]
        high = [max(b[i] for _, b in bounds.values()) for i in range(3)]
        nearest = None
        for a, b in pairs:
            if nearest is not None and quick_bound(bounds[a], bounds[b]) > max(
                    EPS, gap, nearest["gap_bound_mm"]):
                continue
            left, right = solids[a], solids[b]
            value = separation(left, right)
            if nearest is None or value < nearest["gap_bound_mm"]:
                nearest = dict(pair=[a, b], gap_bound_mm=value)
            if value == 0:
                contacts += 1
            if value < gap:
                reason = ("box_overlap" if value < 0 and not (left.cylinder or right.cylinder)
                          else "separation_not_proven")
                fault(reason=reason, pair=[a, b], gap_bound_mm=value, required_mm=gap)
        if nearest and (worst is None or nearest["gap_bound_mm"] < worst["gap_bound_mm"]):
            worst = dict(frame=index, **nearest)
        centroid = [math.fsum(masses[k]*points[k][i] for k in bodies)/total for i in range(3)]
        records.append(dict(t_s=f["t_s"], q=dict(f["q"]), nearest=nearest,
                            bounds_mm=[low, high], size_mm=[b-a for a, b in zip(low, high)],
                            xyz_mm={k: list(p) for k, p in points.items()},
                            basis={k: [list(v) for v in r] for k, r in axes.items()},
                            center_of_mass_mm=centroid))
    return dict(status="FAIL" if issue_count else "PASS", mass_kg=total, unit_kg=unit,
                subtree_kg=subtree, frames=records, checked_pairs=len(pairs)*len(frames),
                excluded=spec.get("exclude", []), clearance_mm=gap, contact_candidates=contacts,
                worst=worst, joints={k: _motion(j, k, frames) for k, j in joints.items()},
                issues=issues, issue_count=issue_count, scope="sampled_rigid_bodies",
                tolerance_mm=EPS, scene_sha256=_digest(spec))


def render(spec, simulation):
    """Emit portable files for the first pose. Use the graph verifier for replay."""
    from .geometry_export import export
    _require(isinstance(simulation, dict) and simulation.get("scene_sha256") == _digest(spec)
             and simulation.get("status") in ("PASS", "FAIL")
             and (simulation["status"] == "PASS") == (simulation.get("issue_count") == 0),
             "supply the simulation for this scene")
    return export(spec, simulation)
