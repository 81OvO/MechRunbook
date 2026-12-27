"""Strict contracts and finite work limits for modelcheck."""
from math import dist, hypot, isfinite
import re

from ..solid.spec import fields, require, resolve

MAX_STEP = 48 * 1024**2
MAX_INPUT = 2 * 1024**2
MAX_SOURCES = 96 * 1024**2
MAX_OUTPUT = 192 * 1024**2
MAX_BODIES = 512
LIMITS = {"booleans": 4096, "candidates": 2048, "faces": 30000, "distances": 8192,
          "clearance_pairs": 262144}
IDENTITY = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
ZERO = [0, 0, 0]
LENGTH = 1e-5
VOLUME = 1e-6


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def sub(a, b):
    return [x-y for x, y in zip(a, b, strict=True)]


def cross(a, b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]


def scalar(v, low=-1e6, high=1e6):
    require(type(v) in (int, float) and low <= v <= high and isfinite(v), "scalar out of range")
    return v


def vector(v, n=3):
    require(type(v) is list and len(v) == n, f"expected vector of length {n}")
    return [scalar(x) for x in v]


def label(v):
    require(type(v) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", v), "invalid id")
    return v


def rows(seq, low, high):
    require(type(seq) is list and low <= len(seq) <= high, f"expected {low} to {high} entries")
    return seq


def unique(seq):
    keys = {}
    for r in seq:
        require(type(r) is dict and label(r.get("id")) not in keys, "duplicate or missing id")
        keys[r["id"]] = r
    return keys


def check_pin(v):
    require(type(v) is str and re.fullmatch(r"[0-9A-Fa-f]{64}", v), "expected SHA-256")
    return v.lower()


def reference(r):
    fields(r, {"step", "sha256"})
    check_pin(r["sha256"])
    path = r["step"]
    require(type(path) is str and len(path) <= 240 and path.lower().endswith((".stp", ".step")),
            "expected a relative .step or .stp path")
    for name in path.split("/"):
        require(name and not name.endswith((" ", ".")) and
                all(ord(c) >= 32 and c not in '<>:"\\|?*' for c in name) and
                not re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", name.split(".")[0]),
                "unsafe relative STEP name")


def placement(r, parts, materials=None):
    extra = {"xyz_mm", "rotation"}
    if materials is None:
        fields(r, {"part"}, extra)
    else:
        fields(r, {"id", "part", "material"}, extra | {"require_unique_pose"})
        require(label(r["material"]) in materials, "unknown material")
        require(type(r.get("require_unique_pose", False)) is bool, "expected require_unique_pose boolean")
    require(label(r["part"]) in parts, "unknown part")
    vector(r.get("xyz_mm", ZERO))
    rot = [vector(x) for x in rows(r.get("rotation", IDENTITY), 3, 3)]
    require(max(abs(dot(x, y) - int(i == j)) for i, x in enumerate(rot) for j, y in enumerate(rot)) <= 1e-10
            and dot(cross(rot[0], rot[1]), rot[2]) > 0, "expected proper orthonormal rotation")


def interval(v):
    low, high = vector(v, 2)
    require(0 <= low <= high, "expected nonnegative ordered interval")


def interface(r, ids):
    ref = {"id", "a", "type"}
    kind = r.get("type")
    if kind == "plane":
        fields(r, ref | {"point_mm", "normal"}, {"area_mm2"})
        vector(r["point_mm"])
        require(abs(hypot(*vector(r["normal"]))-1) <= 1e-10, "expected unit normal")
        if "area_mm2" in r:
            scalar(r["area_mm2"], 1e-8, 1e12)
    elif kind == "clearance":
        fields(r, ref | {"b", "range_mm"})
        interval(r["range_mm"])
    else:
        ref |= {"diameter_mm", "start_mm", "end_mm"}
        if kind == "cylinder":
            fields(r, ref | {"role"})
            require(r["role"] in ("bore", "shaft"), "expected bore or shaft")
        else:
            require(kind == "fit", "unknown interface")
            fields(r, ref | {"b", "radial_mm", "axis_tol_mm"})
            interval(r["radial_mm"])
            scalar(r["axis_tol_mm"], 0, 10)
        scalar(r["diameter_mm"], 1e-4)
        require(dist(vector(r["start_mm"]), vector(r["end_mm"])) >= 1e-4, "axis too short")
    require(label(r["a"]) in ids, "unknown instance")
    if "b" in r:
        require(label(r["b"]) in ids and r["a"] != r["b"], "expected distinct instances")


def revision(r, parts, materials, prev):
    fields(r, {"id", "instances", "assembly"}, {"changes", "checks", "mass_kg", "center_mm",
                                               "bom", "interference"})
    ids = unique(rows(r["instances"], 1, MAX_BODIES))
    used = set()
    for p in ids.values():
        placement(p, parts, materials)
        used.add(p["part"])
    assy = r["assembly"]
    require(type(assy) is dict, "expected assembly")
    if "compose" in assy:
        fields(assy, {"compose"})
        for p in rows(assy["compose"], 1, MAX_BODIES):
            placement(p, parts)
            used.add(p["part"])
    else:
        reference(assy)
    if "mass_kg" in r:
        scalar(r["mass_kg"], 1e-12, 1e12)
    if "center_mm" in r:
        vector(r["center_mm"])
    if "bom" in r:
        seen = set()
        for b in rows(r["bom"], 1, MAX_BODIES):
            fields(b, {"part", "material", "quantity"})
            key = label(b["part"]), label(b["material"])
            require(key[0] in parts and key[1] in materials and key not in seen, "invalid BOM row")
            seen.add(key)
            require(type(b["quantity"]) is int and 0 < b["quantity"] <= MAX_BODIES, "invalid quantity")
    require(r.get("interference", "all") in ("all", "listed"), "expected all or listed")
    for entry in unique(rows(r.get("checks", []), 0, 1024)).values():
        interface(entry, ids)
    for key, c in unique(rows(r.get("changes", []), 0, 2*MAX_BODIES)).items():
        fields(c, {"id", "kinds"}, {"regions_mm"})
        require(prev and (key in prev or key in ids), "invalid change reference")
        kinds = rows(c["kinds"], 1, 3)
        require(all(type(t) is str for t in kinds) and len(set(kinds)) == len(kinds)
                and (set(kinds) <= {"geometry", "material", "pose"} or
                     kinds in (["added"], ["removed"])), "invalid change kinds")
        if "regions_mm" in c:
            require("geometry" in kinds, "regions need geometry")
            for box in rows(c["regions_mm"], 1, 16):
                vector(box, 6)
                require(all(box[i+3] - box[i] >= 1e-4 for i in range(3)), "invalid local region")
    return set(ids), used


def validate(req):
    fields(req, {"schema", "materials", "parts", "revisions"}, {"budget"})
    require(type(req["schema"]) is int and req["schema"] == 1, "expected schema 1")
    budget = req.get("budget", {})
    fields(budget, set(), LIMITS)
    for key, n in budget.items():
        require(type(n) is int and 0 <= n <= LIMITS[key], "budget out of range")
    parts, materials = req["parts"], req["materials"]
    require(type(materials) is dict and 1 <= len(materials) <= 128, "expected materials in kg/m^3")
    for k, density in materials.items():
        label(k)
        scalar(density, 0.001, 1e5)
    require(type(parts) is dict and 1 <= len(parts) <= 512, "expected parts")
    features = 0
    for key, p in parts.items():
        label(key)
        require(type(p) is dict, "expected part")
        if "solid" in p:
            fields(p, {"solid"})
            features += len(resolve(p["solid"]))
            require(features <= 1024, "feature budget exceeded")
        else:
            reference(p)
    previous, used = set(), set()
    for r in unique(rows(req["revisions"], 1, 12)).values():
        previous, active = revision(r, parts, materials, previous)
        used |= active
    require(used == parts.keys(), "unused part definition")
