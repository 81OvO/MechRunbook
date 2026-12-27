"""Independent geometry and receipt checks for a four-fastener bridge. No CAD calls."""
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import runpy
from xml.etree import ElementTree

audit = runpy.run_path(str(Path(__file__).resolve().parents[1] / "retrofit/change_set.py"))
need, ordinary, decode = (audit[k] for k in ("need", "ordinary", "decode"))
num, original = (audit["base"][k] for k in ("fnum", "original"))
BED, PRESS, DRY = "Bed.SLDASM", "Press.SLDASM", "PressDry.SLDASM"
PLATE, FOOT, GUIDE, RING, RAM, BOLT = (
    n + ".SLDPRT" for n in ("Bridge", "Foot", "Guide", "Ring", "Ram", "M6x25"))
SHEET, DRAWING = "Bridge.SLDDRW", "Press.SLDDRW"
STAGES = ("saved", "saved-empty", "relocated", "relocated-empty")
QUANTITY = {PLATE: 1, FOOT: 2, GUIDE: 1, RING: 1, RAM: 1, BOLT: 4}


def near(x, y, tol=.001):
    return abs(num(x) - y) <= tol


def vector(x, y, tol=.001):
    return type(x) is list and len(x) == len(y) and all(near(a, b, tol) for a, b in zip(x, y))


def same(a, b):
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def validate_joint(d):
    t0, t1 = sorted((d["initial_mm"], d["gauge_mm"]))
    h, y = d["foot_height_mm"], d["bolt_y_mm"]
    upper, lower = d["home_mm"], d["home_mm"] - d["stroke_mm"]
    need(upper > h + t1 + d["ring_height_mm"] and h + t1 < lower < h + t0 + d["ring_height_mm"],
         "empty range must pass first contact while avoiding the plate in both issues")
    need(17.5 <= t0 and t1 <= 23.5 and h >= 23, "M6 engagement or pilot floor")
    need(d["foot_width_mm"] >= 15 and d["post_depth_mm"] / 2 + 6.5 <= y <= d["width_mm"] / 2 - 7.5,
         "bolt under post or insufficient counterbore edge stock")


def intent(d, t):
    """Derive nominal moments and the full axial inventory from the submitted dimensions."""
    x = (d["length_mm"] - d["foot_width_mm"]) / 2
    y = d["bolt_y_mm"]
    l, w, f, h = (d[k + "_mm"] for k in ("length", "width", "foot_width", "foot_height"))
    home, ram, dia = (d[k + "_mm"] for k in ("home", "ram_height", "ram_od"))
    ri, ro, rh = (d[k + "_mm"] for k in ("ring_id", "ring_od", "ring_height"))
    cap, post, length = (d[k + "_mm"] for k in ("cap", "post_depth", "sleeve_length"))
    rise, sleeve, core = home + ram - h - t, d["sleeve_od_mm"], dia + d["sleeve_clearance_mm"]
    xy = [(sx*x, sy*y) for sx in (-1, 1) for sy in (-1, 1)]
    holes = [[0, 0, d["hole_mm"], 0, t]]
    for a, b in xy:
        holes.extend([[a, b, 6.6, 0, t - 6.5], [a, b, 11, t - 6.5, t]])
    pilots = [[0, a, dia, z, end] for a in (-y, y) for dia, z, end in ((5, h-20, h-16), (6, h-16, h))]
    parts = {}

    def part(name, dims, features, axes, stock, signs):
        # Each term is a signed volume and its z coordinate. Symmetry fixes x and y.
        terms = stock + [(sign * math.pi * radius**2 / 4 * (high-low), (high+low)/2)
                         for sign, (_, _, radius, low, high) in zip(signs, axes, strict=True)]
        volume = sum(v for v, z in terms)
        parts[name] = dict(volume_mm3=volume, centroid_mm=[0, 0, sum(v*z for v, z in terms)/volume],
                           mass_kg=volume*7850e-9, spans_mm=dims, axial_mm=axes,
                           features=["MR_" + n for n in features.split()], quantity=QUANTITY[name])

    part(PLATE, [l, w, t], "Plate Bore Clearance Counterbore", holes, [(l*w*t, t/2)], [-1]*9)
    part(FOOT, [f, w, h], "Foot Pilot M6Envelope", pilots, [(f*w*h, h/2)], [-1]*4)
    part(BOLT, [10, 10, 31], "Head Shank", [[0, 0, 10, 0, 6], [0, 0, 6, -25, 0]], [], [1, 1])
    part(GUIDE, [l, w, cap+rise], "Cap Posts Sleeve",
         [[0, 0, sleeve, -length, 0], [0, 0, core, -length, 0]],
         [(l*w*cap, cap/2), (2*f*post*rise, -rise/2)], [1, -1])
    part(RING, [ro, ro, rh], "Ring", [[0, 0, ro, 0, rh], [0, 0, ri, 0, rh]], [], [1, -1])
    part(RAM, [dia, dia, ram], "Ram", [[0, 0, dia, 0, ram]], [], [1])
    return dict(gauge_mm=t, home_mm=home, first_contact_mm=h+t+rh, loaded_stroke_mm=home-h-t-rh,
                empty_lower_mm=home-d["stroke_mm"], empty_stroke_mm=d["stroke_mm"],
                minimum_guide_overlap_mm=length-d["stroke_mm"], thread_engagement_mm=31.5-t,
                head_recess_mm=.5, bolt_axes_mm=xy, bolt_seat_mm=h+t-6.5, parts=parts,
                assembled_mass_kg=sum(p["mass_kg"]*p["quantity"] for p in parts.values()))


def check_part(row, d, p, identities):
    name = row["file"]
    expect = p["parts"][name]
    need(row["material"] == "Steel" and row["revision"] == d["revision"] and
         near(row["density_kg_m3"], 7850, .01) and near(row["volume_mm3"], expect["volume_mm3"], .02) and
         all(vector(row[k], expect[k]) for k in ("centroid_mm", "spans_mm")), "stock, volume or bounds " + name)
    observed = list(row["axial_mm"])
    for target in expect["axial_mm"]:
        hits = [axis for axis in observed if vector(axis, target)]
        need(len(hits) == 1, "missing, duplicate or wrong cylinder " + name)
        observed.remove(hits[0])
    need(not observed, "unexpected cylinder " + name)
    features, sketches = row["features"], row["sketches"]
    need([f["name"] for f in features] == expect["features"] and
         len({f["id"] for f in features if type(f["id"]) is int and f["id"] > 0}) == len(features) and
         [s["name"] for s in sketches] == [f + "_Profile" for f in expect["features"]] and
         all(s["status"] == 3 and s["dangling"] == s["over_defined"] == 0 for s in sketches),
         "feature identity or unresolved sketch " + name)
    identity = [features, row["dimension"]]
    need(same(identity, identities.setdefault(name, identity)), "replaced model feature " + name)
    eq = row["equations"]
    if name == PLATE:
        need(near(row["depth_mm"], p["gauge_mm"]) and "@MR_Plate" in row["dimension"] and
             len(eq) == 2 and eq[0]["global"] is True and eq[1]["global"] is False and
             "@MR_Plate" in eq[1]["expression"] and
             all(e["index"] == e["status"] == i and "MR_Gauge" in e["expression"] and
                 near(e["value"], p["gauge_mm"]) for i, e in enumerate(eq)), "unlinked gauge")
    else:
        need(eq == [] and row["dimension"] is row["depth_mm"] is None, "unexpected part equations")


def expected_members(d, p, dry):
    h, t, home = d["foot_height_mm"], p["gauge_mm"], p["home_mm"]
    x = (d["length_mm"] - d["foot_width_mm"]) / 2
    local = {"L": (FOOT, -x, 0, 0), "R": (FOOT, x, 0, 0),
             "plate": (PLATE, 0, 0, h), "guide": (GUIDE, 0, 0, home+d["ram_height_mm"])}
    for a, b in p["bolt_axes_mm"]:
        local[("L" if a < 0 else "R") + ("N" if b < 0 else "P")] = (BOLT, a, b, p["bolt_seat_mm"])
    top = {"root": (BED, 0, 0, 0), "ram": (RAM, 0, 0, home)}
    if not dry:
        top["ring"] = (RING, 0, 0, h+t)
    return local, top


def expected_mates(dry):
    bed = {}
    for group, role in (("Left", "L"), ("Right", "R"), ("Guide", "guide")):
        for end in ("Seat", "End", "Edge"):
            bed["MR_" + group + end] = (0, "plate", role)
    for pin in ("LN", "LP", "RN", "RP"):
        bed["MR_Bolt" + pin + "Axis"] = (1, "plate", pin)
        bed["MR_Bolt" + pin + "Seat"] = (0, "plate", pin)
    top = {"MR_Slide": (1, "guide", "ram"), "MR_Travel": (5, "plate", "ram")}
    if not dry:
        top.update(MR_RingAxis=(1, "plate", "ring"), MR_RingSeat=(0, "plate", "ring"))
    return bed, top


def pose(raw, x, y, z):
    return vector(raw, [1, 0, 0, 0, 1, 0, 0, 0, 1, x/1000, y/1000, z/1000, 1, 0, 0, 0], 1e-6)


def members(row, trace, d, p, folder, identities):
    phase = row["phase"]
    dry = phase.endswith("-empty")
    local, root = expected_members(d, p, dry)
    scope = [e["details"] for e in trace if e["stage"] == "bridge_local_scope" and e["details"]["phase"] == phase]
    need(len(scope) == 1 and scope[0]["count"] == 8 and scope[0]["read_only"] is True and
         original(scope[0]["path"]) == original(row["local_path"]) == folder/BED and
         original(row["path"]) == folder/(DRY if dry else PRESS) and row["read_only"] is True and
         scope[0]["pending"] == row["pending"] == 0, "wrong document scope or pending rebuild")
    result = []
    for direct, field, stage in ((True, "local_components", "bridge_local_member"),
                                 (False, "components", "bridge_member")):
        data = row[field]
        raw = [e["details"]["component"] for e in trace if e["stage"] == stage and e["details"]["phase"] == phase]
        expected = local if direct else {**root, **local}
        need(len(data) == len(expected) == len({m["id"] for m in data}) and same(raw, data),
             "missing occurrences or inconsistent trace")
        actual = {}
        for role, (file, x, y, z) in expected.items():
            hits = [m for m in data if m["file"] == file and pose(m["pose"], x, y, z)]
            need(len(hits) == 1, "wrong or duplicate pose " + role)
            m = actual[role] = hits[0]
            nested = not direct and role in local
            parent = actual["root"]["id"] if nested else None
            need(type(m["id"]) is str and m["id"] and type(m["occurrence"]) is int and m["occurrence"] > 0 and
                 type(m["config"]) is str and m["config"] and m["parent"] == parent and
                 m["grounded"] is ((role == "L") if direct else (nested or role == "root")) and
                 m["status"] in ((2, 3) if role == "ram" else (3,)) and m["suppression"] in (2, 3) and
                 m["hidden"] is m["suppressed"] is m["virtual_part"] is False and
                 m["revision"] == d["revision"] and original(m["path"]) == original(m["model"]) == folder/file,
                 "wrong constraint, identity or component path " + role)
            if nested:
                base = result[0][role]
                need(m["id"] == parent + "/" + base["id"] and
                     all(m[k] == base[k] for k in ("occurrence", "config", "file")) and
                     vector(m["pose"], base["pose"], 1e-7), "wrong cross-level mapping")
            key = (BED if direct else DRY if dry else PRESS, role)
            ident = [m["id"], m["occurrence"], m["config"]]
            need(ident == identities.setdefault(key, ident), "occurrence changed on reopen")
        active = local if direct else root
        need(len({actual[k]["occurrence"] for k in active}) == len(active), "duplicate direct occurrence")
        result.append(actual)
    return result


def links(rows, file, roles, expected, identities):
    need(len(rows) == len(expected) == len({m["id"] for m in rows}) and
         set(m["name"] for m in rows) == set(expected), "mate inventory " + file)
    pairs = {}
    for m in rows:
        kind, a, b = expected[m["name"]]
        need(m["assembly"] == file and m["type"] == kind and m["locked"] is (kind == 1) and
             type(m["id"]) is int and m["id"] > 0 and m["entity_types"] == [2, 2] and
             sorted(zip(m["refs"], m["files"], strict=True)) ==
             sorted((roles[r]["id"], roles[r]["file"]) for r in (a, b)), "mate owner or type " + m["name"])
        key = (file, m["name"])
        need(same(identities.setdefault(key, m), m), "changed mate ID or endpoint on rebuild")
        for role in (a, b):
            pairs[m["name"], roles[role]["id"]] = (m["id"], roles[role])
    return pairs


def references(row, roles, mates, folder, model, identities, anchors):
    doc = row["file"]
    need(original(row["path"]) == folder/doc and row["doc"] == model[doc] and row["pending"] == 0,
         "rebuild file or state changed")
    pairs = links(row["links"], doc, roles, mates, identities)
    for face in row["faces"]:
        key = (face["mate"], face["instance"])
        need(key in pairs, "duplicate or unknown reference")
        feature, owner = pairs.pop(key)
        need(face["id"] == feature and face["occurrence"] == owner["occurrence"] and
             face["configuration"] == owner["config"] and face["part"] == owner["file"] and
             original(face["path"]) == folder/owner["file"] and
             face["matches"] is face["maps"] is face["same"] is True and type(face["status"]) is int and
             face["status"] == 0, "unresolved, remapped or stale reference")
        anchor = (doc, *key)
        need(face["first"] is (anchor not in anchors) and re.fullmatch("[a-f0-9]{64}", face["anchor"]) and
             anchors.setdefault(anchor, face["anchor"]) == face["anchor"], "persistent reference changed")
    need(not pairs, "missing mate endpoint")


def motion(row, top, p, d, expected, identities):
    sign, phase, frames = row["sign"], row["phase"], row["samples"]
    dry = phase.endswith("-empty")
    links(row["links"], DRY if dry else PRESS, top, expected, identities)
    need(type(sign) is int and sign in (-1, 1) and row["begun"] is row["ended"] is True and
         row["source"] == "drag_api" and
         [f["step"] for f in frames] == ["initial"] + ["held"]*15 + ["released", "rebuilt"], "drag sequence")
    home = p["home_mm"]
    lower = p["empty_lower_mm" if dry else "first_contact_mm"]
    a, b = (home, lower) if sign < 0 else (lower, home)
    for i, s in enumerate(frames):
        z = a + (b-a)*min(12, i)/12
        push = (0, .2, 1, 3)[max(0, min(i-12, 3))]
        delta = (b-a)/12 if 1 <= i <= 12 else sign*push if 13 <= i <= 15 else 0
        response = (i <= 12) if 1 <= i <= 15 else None
        need(s["phase"] == phase and s["sign"] == sign and s["reply"] is response and
             s["ram_id"] == top["ram"]["occurrence"] and s["bed_id"] == top["root"]["occurrence"] and
             s["ram_fixed"] is False and s["bed_fixed"] is True and near(s["delta_mm"], delta) and
             near(s["command_mm"], z+sign*push) and pose(s["pose"], 0, 0, z) and pose(s["ground"], 0, 0, 0) and
             pose(s["cap"], 0, 0, home+d["ram_height_mm"]) and
             (s["seat"] is None if dry else pose(s["seat"], 0, 0, d["foot_height_mm"]+p["gauge_mm"])) and
             near(s["gap_mm"], z-lower) and near(s["upper_gap_mm"], home-z), "drag, stop or release drift")


def attached_edge(symbol, a, b):
    # Straight-edge endpoints are local to the part and expressed in metres.
    data = symbol.get("attachment")
    need(type(data) is dict and data.get("dangling") is False and
         type(data.get("attachments")) is int and data["attachments"] == 1 and
         type(data.get("edges")) is list and len(data["edges"]) == 1 and
         any(vector(data["edges"][0], line, 1e-6) for line in (a+b, b+a)),
         "wrong, missing or dangling attachment edge")
    position = data["position"]
    need(type(position) is list and len(position) == 3 and all(math.isfinite(num(x)) for x in position),
         "invalid annotation position")


def check_marks(row, d, p, views):
    dims = row["dimensions"]
    thick = [m for m in dims if m["type"] == 2]
    need(len(thick) == 1 and near(thick[0]["mm"], p["gauge_mm"]) and near(thick[0]["lower_mm"], -.05) and
         near(thick[0]["upper_mm"], .05), "thickness tolerance")
    x, y = (num(v) for v in thick[0]["position"][:2])
    side = views[thick[0]["view"]]
    need(side["orientation"] == 3 and .235 < x < .265 and .115 < y < .14 and
         x + .018 <= side["box"][0] + .00594, "thickness text too close to witness lines")
    need(len(row["datums"]) == len(row["gtols"]) == len(row["finishes"]) == 1, "incomplete datum or finish")
    datum, g, finish = (row[k][0] for k in ("datums", "gtols", "finishes"))
    need(datum["label"] == "A" and any("平面度 0.03 mm" in n for n in row["notes"]) and
         (finish["maximum"] or finish["value"]) == "Ra 1.6" and
         all(k["attached"] is True and k["view"] == side["name"] for k in (datum, g, finish)),
         "datum, flatness or roughness")
    left, half, t = -d["length_mm"]/2000, d["width_mm"]/2000, p["gauge_mm"]/1000
    for symbol, z in ((datum, 0), (g, t), (finish, t)):
        attached_edge(symbol, [left, half, z], [left, -half, z])
    attached_edge(thick[0], [left, -half, t], [left, -half, 0])
    need(thick[0]["position"] == thick[0]["attachment"]["position"], "inconsistent witness text position")
    if g["format"] == 2:
        try:
            frame = ElementTree.fromstring(g["xml"])
        except ElementTree.ParseError as err:
            raise ValueError("malformed tolerance frame") from err
        need(frame.findtext(".//ToleranceSymbol") == "IGTOL-PARA" and
             frame.findtext(".//PrimaryToleranceValue") == "0.04" and
             frame.findtext(".//DatumLetter") == "A", "parallelism frame")
    else:
        need(g["format"] == 1 and g["symbols"][0] == "<IGTOL-PARA>" and
             g["values"] == ["0.04", "", "A", "", ""], "parallelism frame")
    need(any("Ø6.6" in n and "Ø11 深 6.5" in n for n in row["notes"]) and
         any("两中心面对称" in n for n in row["notes"]), "pocket or location missing")
    target = [(d["length_mm"], 2, 1), (d["width_mm"], 2, 1), (d["hole_mm"], 6, 1),
              (11, 6, 1), (6.6, 6, 1), (d["length_mm"]-d["foot_width_mm"], 2, 2),
              (2*d["bolt_y_mm"], 2, 2)]
    for m in dims:
        if m is thick[0]:
            continue
        item = next((t for t in target if near(m["mm"], t[0]) and (m["dimension_type"], m["attachments"]) == t[1:]), None)
        need(item is not None and m["type"] == 0 and views[m["view"]]["orientation"] == 1,
             "wrong hole, pitch or outline dimension")
        target.remove(item)
    need(not target and thick[0]["attachments"] == 1, "missing plate dimensions")


def check_bill(row, d, p, views, roles, folder):
    bill = row["rows"]
    keyed = {m["number"]: m for m in bill}
    need(len(keyed) == len(bill) == len(row["balloons"]) == 6 and
         all(type(i) is str and i for i in keyed) and
         {m["part"] + ".SLDPRT": m["count"] for m in bill} == QUANTITY and
         {a["number"] for a in row["balloons"]} == set(keyed), "BOM or balloon inventory")
    for item in row["balloons"]:
        m = keyed[item["number"]]
        file = m["part"] + ".SLDPRT"
        targets = [r["id"] for r in roles.values() if r["file"] == file]
        columns = dict(zip(m["columns"], m["cells"], strict=True))
        need(sorted(m["instances"]) == sorted(targets) and len(m["paths"]) == len(targets) and
             all(original(s) == folder/file for s in m["paths"]) and m["property"] == "MR_Stock" and
             columns[202] == m["number"] and columns[201] == m["part"] and columns[203] == str(QUANTITY[file]) and
             columns.get(0, columns.get(204)) == "Steel", "BOM links or evaluated cells")
        v = views.get(item["view"])
        section = "B" if file == RAM else "C" if file == BOLT else None
        need(v is not None and ((v["orientation"] == 3 and not v["cut"]) if not section else
             (v["orientation"] == -1 and v["cut"]["label"] == section)), "wrong or missing balloon view")
        # SOLIDWORKS prefixes a section's drawing occurrence with the single
        # Press-1 root. A side-view occurrence comes directly from the BOM.
        authorized = ["Press-1/" + t for t in targets] if section else targets
        need(original(item["target"]) == folder/file and item["instance"] in authorized and
             item["linked"] is True and item["dangling"] is False and
             item["text"] == item["number"] and item["attachments"] == 1 and
             item["table"] and item["table"] == row["balloons"][0]["table"], "balloon association")
        need(len(item["leaders"]) == 1 and len(item["position"]) == 3 and
             all(math.isfinite(num(x)) for x in item["position"]), "missing balloon position or leader")
        points = item["leaders"][0]
        x0, y0, x1, y1 = v["box"]
        need(type(points) is list and len(points) >= 6 and len(points) % 3 == 0 and
             all(math.isfinite(num(x)) for x in points) and
             x0 <= points[-3] <= x1 and y0 <= points[-2] <= y1 and
             math.dist(item["position"][:2], points[:2]) < .008 and
             math.dist(points[:2], points[-3:-1]) > .001, "leader detached from its view or note")
        if file == BOLT:
            member = next(r for r in roles.values() if "Press-1/" + r["id"] == item["instance"])
            need(near(1000*member["pose"][9], (d["length_mm"]-d["foot_width_mm"])/2) and
                 near(points[-2], (y0+y1)/2 + .35*member["pose"][10], .0018),
                 "fastener balloon targets a different bolt or cut")
        if file == RAM:
            z = p["home_mm"] + (d["ram_height_mm"]-d["sleeve_length_mm"])/2
            target = .207 + .0005*(z-(p["home_mm"]+d["ram_height_mm"]+d["cap_mm"])/2)
            need(v["cut"] and v["cut"]["label"] == "B" and len(item["leaders"]) == 1 and
                 near(item["position"][0], target, .0015) and near(item["position"][1], .087, .002),
                 "ram balloon must sit below its own exposed face")
            margin = min(.002, (d["ram_height_mm"] - d["sleeve_length_mm"])/4000 - .0002)
            need(all(near(x, target, margin) for x in points[::3])
                 and points[-2] > .107 and points[1] < .098 and
                 .123 - .00025*d["ram_od_mm"] <= num(points[-2]) <= .123 + .00025*d["ram_od_mm"],
                 "ram leader crosses a section boundary or has no measured tip")
    need(any("M6×25" in n for n in row["notes"]) and any("M6 深 16" in n and "Ø5 深 20" in n for n in row["notes"]),
         "missing thread envelope or pilot")
    need(any(re.fullmatch(r"额定行程\s+[\d.]+\s+mm", n) and near(float(n.split()[1]), p["loaded_stroke_mm"])
             for n in row["notes"]), "drawing uses wrong travel")
    need(vector(sorted(num(x["mm"]) for x in row["dimensions"]), sorted([d["length_mm"], p["gauge_mm"]])) and
         all(x["attachments"] == 1 for x in row["dimensions"]), "assembly dimensions")


def sheet(row, d, p, folder, identities, roles):
    product = row["file"] == DRAWING
    model = PRESS if product else PLATE
    views = {v["name"]: v for v in row["views"]}
    expect = ([-1, -1, 1, 3, 7] if product else [-1, 1, 3, 7])
    need(row["first_angle"] is True and row["unit"] == 0 and
         row["state"] == ("A" if row["phase"] == "initial" else "B") and
         row["read_only"] is (row["phase"] != "edited") and
         "仅供设计评审，禁止据此加工。" in row["notes"] and any(n.split() == ["系列", d["revision"]] for n in row["notes"]) and
         len(views) == len(row["views"]) and sorted(v["orientation"] for v in views.values()) == expect and
         all(original(path).parent == folder for path in row["loaded"]), "drawing version or views")
    loaded = {folder/f for f in (list(QUANTITY) + [BED, PRESS, DRAWING] if product else [PLATE, SHEET])}
    need(len(row["loaded"]) == len(loaded) and {original(f) for f in row["loaded"]} == loaded,
         "missing or unexpected loaded drawing reference")
    labels = []
    boxes = []
    for v in views.values():
        cut = v["cut"]
        if v["orientation"] == -1:
            need(v["type"] == 2 and cut["hatches"] > 0 and cut["auto_hatch"] is True and cut["partial"] is False,
                 "section hatch or coverage")
            labels.append(cut["label"])
            need(cut["label"] in (("B", "C") if product else ("B",)), "unknown section")
            x = 0 if cut["label"] == "B" else (d["length_mm"]-d["foot_width_mm"])/2000
            h = (d["width_mm"]/2 + 8)/1000
            # GetLineInfo returns the four XYZ endpoints of the two end
            # marks, in the parent's model frame. Each mark is 6.35 mm on paper.
            inner = h - .00635/(.5 if product else 1)
            need(vector(cut["line"], [x, -h, 0, x, -inner, 0, x, h, 0, x, inner, 0], 1e-6),
                 "wrong or incomplete section line " + cut["label"])
        else:
            need(v["type"] == 7 and cut is None, "unexpected projected view or section")
        scale = .4 if v["orientation"] == 7 else .35 if cut and cut["label"] == "C" else .5 if product else 1
        x0, y0, x1, y1 = map(num, v["box"])
        need(original(v["reference"]) == original(v["model"]) == folder/model and v["visible"] is True and
             v["stale"] is False and near(v["scale"], scale) and .005 < x0 < x1 < .415 and .005 < y0 < y1 < .292 and
             all(x0 > x or u > x1 or y0 > y or z > y1 for u, z, x, y in boxes), "stale, foreign or overlapping view")
        boxes.append(v["box"])
    need(sorted(labels) == (["B", "C"] if product else ["B"]), "wrong section")
    identity = {v["name"]: (v["orientation"], v["cut"]["label"] if v["cut"] else None,
                            v["config"]) for v in views.values()}
    need(all(name and config for name, (_, _, config) in identity.items()) and
         identities.setdefault(("view", row["file"]), identity) == identity, "view identity changed")
    ids = {}
    for m in row["dimensions"]:
        need(m["overridden"] is m["dangling"] is False and m["name"] not in ids and m["view"] in views,
             "overridden, detached or repeated dimension")
        ids[m["name"]] = [m["view"], m["dimension_type"], m["type"], m["attachments"],
                          None if m["type"] == 2 else round(num(m["mm"]), 5)]
    need(ids == identities.setdefault(row["file"], ids), "dimension identity changed")
    if product:
        check_bill(row, d, p, views, roles, folder)
    else:
        check_marks(row, d, p, views)


def check_layout(row, d):
    """Local A3 template clearances in sheet metres, after native rebuild."""
    if row["file"] == DRAWING:
        # The template title block starts at (235, 61) mm. Keep an
        # additional 3 mm around that corner, including the section outline.
        for v in row["views"]:
            x0, y0, x1, y1 = map(num, v["box"])
            need(x1 <= .232 or y0 >= .064, "view intrudes into title block " + v["name"])
    else:
        datum = row["datums"][0]["attachment"]["position"]
        pitch = [m for m in row["dimensions"] if m["attachments"] == 2 and near(m["mm"], 2*d["bolt_y_mm"])]
        need(len(pitch) == 1, "bolt row pitch missing or ambiguous")
        x, y = map(num, pitch[0]["position"][:2])
        # Centre spacing includes the leader-side offset of the datum tag.
        need(.146 + d["length_mm"]/2000 + .004 <= x <= num(datum[0]) - .012 and
             .250 <= datum[0] <= .265 and .19 < num(datum[1]) < .22 and near(y, .197, .002),
             "bolt row pitch line conflicts with datum A or plate outline")


def components(d, records, trace, model):
    """Audit model, assembly, motion and drawings under one evidence binding."""
    need(type(records) is list and 0 < len(records) <= 500, "invalid observation count")
    p, prior = (intent(d, d[k]) for k in ("gauge_mm", "initial_mm"))
    identities, anchors, top_by_phase = {}, {}, {}
    report = {name: dict(status="CONSISTENT", issues=[], counts={})
              for name in ("model", "assembly", "motion", "drawings")}
    scopes = {"part": "model", "assembly": "assembly", "references": "assembly",
              "drag": "motion", "interference": "motion", "sheet": "drawings", "annotation_insert": "drawings"}
    need(all(r["kind"] in scopes for r in records), "unknown observation")
    pending = list(records)

    def fail(scope, reason):
        report[scope]["status"] = "FAIL"
        report[scope]["issues"].append(reason)

    def check(scope, name, fn):
        try:
            fn()
        except (ValueError, TypeError, KeyError, IndexError, OverflowError, AttributeError) as exc:
            fail(scope, name + " / " + str(exc))

    def get(kind, **criteria):
        rows = [x for x in pending if x["kind"] == kind and all(x["data"][k] == v for k, v in criteria.items())]
        need(len(rows) == 1, "missing or duplicate " + kind + " " + str(criteria))
        pending.remove(rows[0])
        return rows[0]["data"]

    def trace_data(key):
        return [e["details"] for e in trace if e["stage"] == key]

    need(same(records, trace_data("bridge")), "result and event stream differ")
    need(trace_data("rebuild") and all(r["ok"] is True and type(r["pending"]) is int and
         r["pending"] == 0 for r in trace_data("rebuild")), "failed or missing rebuild")
    counts = Counter(r["kind"] for r in records)
    report["model"]["counts"] = dict(parts=counts["part"])
    report["assembly"]["counts"] = dict(assemblies=counts["assembly"], snapshots=counts["references"],
                                       mate_faces=len(trace_data("bridge_face")))
    report["motion"]["counts"] = dict(drags=counts["drag"], frames=len(trace_data("bridge_sample")),
                                     static_checks=counts["interference"])
    report["drawings"]["counts"] = dict(sheets=counts["sheet"])
    # The two recorded roots may differ from this replay's location. Require
    # their sibling relationship before inspecting any individual revision.
    roots = {}
    for r in records:
        if r["kind"] not in ("assembly", "sheet", "part"):
            continue
        data = r["data"]
        name = "relocated" if data["phase"].startswith("relocated") else "saved"
        folder = original(data["path"]).parent
        need(folder.name == ("models" if name == "saved" else "relocated") and folder.parent.name == "lab" and
             folder == roots.setdefault(name, folder), "wrong relocation")
    need(set(roots) == {"saved", "relocated"} and roots["saved"].parent == roots["relocated"].parent,
         "unrelated or missing evidence roots")

    def assembly_scope():
        need(same([dict(phase=e["data"]["phase"], step=e["data"]["step"], file=e["data"]["file"], result=f)
                   for e in records if e["kind"] == "references" for f in e["data"]["faces"]], trace_data("bridge_face")),
             "face stream changed")
        for phase in STAGES:
            dry = phase.endswith("-empty")
            root = DRY if dry else PRESS
            a = get("assembly", phase=phase)
            folder = roots[phase.split("-")[0]]
            local, top = members(a, trace, d, p, folder, identities)
            top_by_phase[phase] = top
            bed_mates, top_mates = expected_mates(dry)
            need(len(a["links"]) == len(bed_mates)+len(top_mates), "unexpected mate count")
            for doc, roles, mates in ((BED, local, bed_mates), (root, top, top_mates)):
                links([m for m in a["links"] if m["assembly"] == doc], doc, roles, mates, identities)
                for step in (("open", "rebuilt") if doc == BED else ("open", "rebuilt", "lower", "upper")):
                    ref = get("references", file=doc, phase=phase, step=step)
                    references(ref, roles, mates, folder, model, identities, anchors)
            bound = a["bound"]
            seat = d["foot_height_mm"] + p["gauge_mm"]
            bottom = p["empty_lower_mm" if dry else "first_contact_mm"] - seat
            need(bound["advanced"] is True and near(bound["min_mm"], bottom) and
                 near(bound["max_mm"], p["home_mm"]-seat) and near(bound["distance_mm"], p["home_mm"]-seat),
                 "wrong limit travel")

    def motion_scope():
        need(same([f for e in records if e["kind"] == "drag" for f in e["data"]["samples"]],
                  trace_data("bridge_sample")), "motion stream changed")
        need([(e["data"]["phase"], e["data"]["sign"]) for e in records if e["kind"] == "drag"] ==
             [(phase, sign) for phase in STAGES for sign in (-1, 1)], "drag order")
        for phase in STAGES:
            top = top_by_phase[phase]
            top_mates = expected_mates(phase.endswith("-empty"))[1]
            for sign in (-1, 1):
                motion(get("drag", phase=phase, sign=sign), top, p, d, top_mates, identities)
            for stop in ("start", "lower", "upper"):
                r = get("interference", phase=phase, stop=stop)
                need(type(r["count"]) is type(r["returned"]) is int and r["count"] == r["returned"] == 0 and
                     r["coincidence"] is r["subassemblies"] is False, "interference at " + stop)

    def annotations():
        r = get("annotation_insert")
        need(all(r[k] is True for k in ("datum", "parallel", "finish")), "annotation insertion")

    def part_row(phase, file, issue, folder):
        r = get("part", phase=phase, file=file)
        need(original(r["path"]) == folder/file, "part path changed")
        check_part(r, d, issue, identities)

    def sheet_row(phase, file, issue, folder):
        r = get("sheet", phase=phase, file=file)
        need(original(r["path"]) == folder/file, "sheet path changed")
        check("drawings", phase + " " + file, lambda: check_layout(r, d))
        sheet(r, d, issue, folder, identities, top_by_phase.get(phase))

    check("assembly", "assembly references", assembly_scope)
    if report["assembly"]["status"] == "CONSISTENT" and any(
            scopes[r["kind"]] == "assembly" for r in pending):
        fail("assembly", "unexpected assembly observations")
    if report["assembly"]["status"] == "CONSISTENT":
        check("motion", "motion", motion_scope)
    else:
        report["motion"].update(status="UNVERIFIED", issues=["missing verified assembly identities"])
    check("drawings", "annotations", annotations)
    for phase in ("initial", "edited", "saved", "relocated"):
        full = phase in roots
        folder = roots[phase if full else "saved"]
        issue = prior if phase == "initial" else p
        for file in (list(QUANTITY) if full else [PLATE]):
            check("model", phase + " " + file, lambda: part_row(phase, file, issue, folder))
        for file in ([SHEET, DRAWING] if full else [SHEET]):
            check("drawings", phase + " " + file, lambda: sheet_row(phase, file, issue, folder))
    for scope in sorted({scopes[r["kind"]] for r in pending}):
        if report[scope]["status"] == "CONSISTENT":
            fail(scope, "unexpected bolted issue observations")
    return report


def require_clean(report):
    failures = [reason for item in report.values() if item["status"] != "CONSISTENT" for reason in item["issues"]]
    need(not failures, " | ".join(failures))


def review(d, records, trace, model):
    """Strict gate for synthetic tests and direct Python callers."""
    report = components(d, records, trace, model)
    require_clean(report)
    return report


def exit_prefix(lab):
    """Validate the exact append-only prefix sealed before worker shutdown."""
    ordinary(lab / "bridge-exit.json")
    event_path = lab / "events.jsonl"
    ordinary(event_path)
    raw = event_path.read_bytes()
    ack = decode((lab / "bridge-exit.json").read_bytes())
    size = ack["event_bytes"]
    need(type(size) is int and 0 < size < len(raw) and sha256(raw[:size]).hexdigest() == ack["event_sha256"] and
         raw[:size].endswith(b"\n") and decode(raw[:size].splitlines()[-1])["stage"] == "exit_observed" and
         [decode(line)["stage"] for line in raw[size:].splitlines()] == ["complete"], "exit prefix or suffix changed")
    need(not (lab / "bridge-incomplete.json").exists() and
         ack["engineering_release"] is ack["operation_error"] is False and
         ack["exited"] is ack["session_removed"] is ack["release_quiet"] is ack["close_posted"] is True and
         type(ack["exit_code"]) is type(ack["rcw_remaining"]) is int and
         ack["exit_code"] == ack["rcw_remaining"] == 0, "incomplete scope or host exit")
