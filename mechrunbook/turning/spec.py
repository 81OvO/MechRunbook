"""Fixed precision limits and a closed, feature-linked meridian definition."""
from fractions import Fraction
import re
from typing import NamedTuple

from ..solid.spec import require
from ..verification.inputs import fields, number, rational, rows


class Band(NamedTuple):
    nominal: Fraction
    low: Fraction
    high: Fraction

    def signed(self, sign):
        return self if sign == 1 else Band(-self.nominal, -self.high, -self.low)

    def __add__(self, other):
        return Band(self.nominal + other.nominal, self.low + other.low, self.high + other.high)

    def report(self):
        return dict(nominal_mm=float(self.nominal), min_mm=float(self.low), max_mm=float(self.high))


ZERO = Band(Fraction(), Fraction(), Fraction())
CAPS = ("min_wall_mm", "min_land_mm", "min_width_mm", "best_ra_um", "min_gdt_mm",
        "tool_diameter_mm", "tool_reach_mm", "probe_diameter_mm", "probe_reach_mm",
        "radial_margin_mm", "resolution_mm", "resolution_deg", "resolution_ra_um")


def quantity(x, key, lo=.001, hi=5000, scale=1000):
    q = rational(number(x, key, lo, hi))
    require((q * scale).denominator == 1, f"{key} must be a multiple of {1/scale}")
    return q


def _name(key, value, pattern=r"[A-Za-z][A-Za-z0-9_]{0,5}"):
    require(type(value) is str and re.fullmatch(pattern, value), f"invalid {key} identifier")
    return value


def _dimensions(data):
    require(type(data) is dict and 3 <= len(data) <= 13, "expected 3 to 13 dimensions")
    sizes = {}
    for key, row in data.items():
        _name("dimension", key)
        fields(row, key, "nominal_mm", "lower_mm", "upper_mm", "ra_um")
        n = quantity(row["nominal_mm"], key + ".nominal_mm")
        lo, hi = [quantity(row[k], key + "." + k, -20, 20) for k in ("lower_mm", "upper_mm")]
        require(0 < n + lo < n + hi, f"{key} requires positive size and tolerance width")
        quantity(row["ra_um"], key + ".ra_um", .001, 100)
        sizes[key] = Band(n, n + lo, n + hi)
    require(len({s.lower() for s in sizes}) == len(sizes), "ambiguous dimension case")
    return sizes


def _roles(p, sizes):
    roles, names = {}, set()
    segments = rows(p["segments"], "segments", 1, 4)

    def bind(key, role):
        require(type(key) is str and key in sizes, f"{role} references a missing dimension {key!r}")
        require(key not in roles, f"{key} must name a single contiguous feature")
        roles[key] = role

    bind(p["chamfer"], "chamfer")
    for i, s in enumerate(segments):
        fields(s, "segment", "id", "length", "od", "id_mm")
        name = _name("segment", s["id"]).lower()
        require(name not in names, "duplicate segment")
        names.add(name)
        bind(s["length"], "length")
        require((s["id_mm"] is None) == (segments[0]["id_mm"] is None),
                "bore must be continuous through the part")
        changed = False
        for role in ("od", "id_mm"):
            key = s[role]
            if key is None and role == "id_mm":
                continue
            if i and key == segments[i-1][role]:
                continue
            bind(key, role)
            if i:
                require(sizes[key].nominal != sizes[segments[i-1][role]].nominal,
                        f"{key} does not create a shoulder, use the same reference for a continuous cylinder")
            changed = True
        require(changed, f"{s['id']} has no physical boundary")
    require(roles.keys() == sizes.keys(), "unused dimension")
    return roles


def parse(p):
    fields(p, "part", "id", "revision", "title", "material", "condition", "process",
           "dimensions", "segments", "chamfer", "angle_tol_deg", "left_ra_um", "datum_axis",
           "datum_face", "perpendicularity_mm", "parallelism_mm", "runout_mm", "basis", "capability")
    pid = _name("part", p["id"], r"[A-Za-z][A-Za-z0-9_-]{0,11}")
    require(not re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", pid, re.I), "reserved file name")
    _name("revision", p["revision"], r"[A-Za-z0-9]{1,4}")
    for key, limit in (("title", 28), ("material", 20), ("condition", 32), ("process", 48), ("basis", 512)):
        line = p[key]
        require(type(line) is str and line.isprintable() and line.strip() and len(line) <= limit
                and (key == "basis" or line.isascii()), f"invalid {pid}.{key} text")
    sizes = _dimensions(p["dimensions"])
    roles = _roles(p, sizes)
    cylinders = [k for k, role in roles.items() if role in ("od", "id_mm")]
    require(p["datum_axis"] in cylinders, "datum_axis must reference a cylinder")
    require(p["datum_face"] in ("left", "right"), "datum_face must select an end plane")
    for key in ("perpendicularity_mm", "parallelism_mm", "runout_mm"):
        if key == "runout_mm" and len(cylinders) == 1:
            require(p[key] is None, "no runout target other than datum A, use null")
        else:
            quantity(p[key], key, .001, 10)
    quantity(p["angle_tol_deg"], "angle_tol_deg", .001, 15)
    quantity(p["left_ra_um"], "left_ra_um", .001, 100)
    fields(p["capability"], "capability", *CAPS)
    caps = {k: quantity(p["capability"][k], k, 0 if k == "radial_margin_mm" else .000001,
                        50000, 1000000) for k in CAPS}
    return sizes, roles, caps


def meridian(p, sizes):
    """Return the exact nominal section as x,r points plus feature IDs in edge order."""
    segments, c = p["segments"], sizes[p["chamfer"]].nominal
    x = [Fraction()]
    last = None
    for i, s in enumerate(segments):
        x.append(x[-1] + sizes[s["length"]].nominal)
        ro = sizes[s["od"]].nominal / 2
        ri = sizes[s["id_mm"]].nominal / 2 if s["id_mm"] else Fraction()
        ends = int(i == 0) + int(i == len(segments)-1)
        require(x[-1] - x[-2] > ends*c, "nominal chamfer reaches an adjacent station")
        require(ro > ri and (not ends or ro-ri > c*(2 if ri else 1)),
                "nominal diameter or chamfer consumes the wall")
        if last:
            require(min(ro, last[0]) > max(ri, last[1]), "nominal shoulders disconnect the solid")
        last = ro, ri

    def contour(role, sign):
        r = sizes[segments[0][role]].nominal / 2
        points, ids = [(0, r + sign*c), (c, r)], [f"{role}.left.chamfer"]
        for i, s in enumerate(segments):
            if i and s[role] != segments[i-1][role]:
                r = sizes[s[role]].nominal / 2
                points.extend([(x[i], points[-1][1]), (x[i], r)])
                ids.extend([segments[i-1][role], role + ".after." + segments[i-1]["length"]])
        points.extend([(x[-1]-c, r), (x[-1], r + sign*c)])
        ids.extend([segments[-1][role], f"{role}.right.chamfer"])
        return points, ids

    profile, tags = contour("od", -1)
    if segments[0]["id_mm"]:
        inner, itags = contour("id_mm", 1)
    else:
        inner, itags = [(0, 0), (x[-1], 0)], [None]
    profile.extend(reversed(inner))
    tags.extend(["face.right", *reversed(itags), "face.left"])
    return [[float(x), float(r)] for x, r in profile], tags
