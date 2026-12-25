"""Worst-limit arithmetic and machining / inspection screens for turned parts."""
from math import radians, tan
import re

from .. import __version__
from ..solid.spec import require
from ..verification.inputs import fields, label, rational, rows
from .spec import ZERO, meridian, parse, quantity


def _minimum(actual, needed, unit="mm"):
    return dict(available=float(actual), required=float(needed), margin=float(actual-needed),
                unit=unit, passed=actual >= needed)


def _inspect(p, sizes, roles, caps, checks):
    plan = []

    def add(feature, control, low, high, method, resolution, unit="mm", datum=""):
        span = high-low
        checks[f"resolution.{control}.{feature}"] = _minimum(span, 10*resolution, unit)
        plan.append(dict(part=p["id"], revision=p["revision"], feature=feature, control=control,
                         datum=datum, unit=unit, minimum=float(low), maximum=float(high),
                         method=method, resolution=float(resolution), sample="each part, all indicated surfaces",
                         status="NOT_MEASURED"))

    def finish(feature, value):
        ra = rational(value)
        checks["finish." + feature] = _minimum(ra, caps["best_ra_um"], "um")
        add(feature, "Ra", 0, ra, "profilometer across lay", caps["resolution_ra_um"], "um")

    mm = caps["resolution_mm"]
    axis, face = p["datum_axis"], p["datum_face"]
    finish("face.left", p["left_ra_um"])
    right = {s["length"]: s["id"] for s in p["segments"]}
    last = p["segments"][-1]["length"]
    methods = {"id_mm": "bore gauge, two directions at three sections",
               "od": "micrometer, two directions at three sections",
               "length": "CMM, adjacent station planes",
               "chamfer": "optical profile, axial leg"}
    for key, role in roles.items():
        size = sizes[key]
        checks["width." + key] = _minimum(size.high-size.low, caps["min_width_mm"])
        ra = p["dimensions"][key]["ra_um"]
        if role == "chamfer":
            for surface in ("od", "id_mm") if "id_mm" in roles.values() else ("od",):
                for side in ("left", "right"):
                    feature = f"{surface}.{side}.chamfer"
                    angle = rational(p["angle_tol_deg"])
                    add(feature, key + ".axial", size.low, size.high, methods[role], mm)
                    add(feature, "angle", 45-angle, 45+angle, "optical profile to axis",
                        caps["resolution_deg"], "deg")
                    finish(feature, ra)
        else:
            add(key, role, size.low, size.high, methods[role], mm)
            if role == "length":
                finish("face.right" if key == last else "planes.after." + right[key], ra)
            else:
                finish(key, ra)

    def gdt(feature, control, datum, method):
        limit = rational(p[control + "_mm"])
        checks[f"geometric.{control}.{feature}"] = _minimum(limit, caps["min_gdt_mm"])
        add(feature, control, 0, limit, method, mm, datum=datum)

    other = "right" if face == "left" else "left"
    gdt("face." + face, "perpendicularity", "A=" + axis, "CMM, plane zone normal to axis A")
    gdt("face." + other, "parallelism", "B=" + face, "CMM, plane zone parallel to face B")
    for key, role in roles.items():
        if role in ("id_mm", "od") and key != axis:
            gdt(key, "runout", "A=" + axis, "full radial indicator sweep over length about A")
    return plan


def _walls(p, sizes, caps, checks):
    segments = p["segments"]
    c = sizes[p["chamfer"]]
    # C is an axial leg. At the largest specified angle the radial cut can exceed C.
    radial = float(c.high)*tan(radians(45+p["angle_tol_deg"]))
    previous = None
    for i, s in enumerate(segments):
        name = s["id"]
        outer = sizes[s["od"]].low / 2
        inner = sizes[s["id_mm"]].high / 2 if s["id_mm"] else 0
        checks["wall."+name] = _minimum(outer-inner, caps["min_wall_mm"])
        if previous:
            overlap = min(previous[0], outer) - max(previous[1], inner)
            checks["joint."+name] = _minimum(overlap, caps["min_wall_mm"])
            for role in ("id_mm", "od"):
                if s[role] != segments[i-1][role]:
                    a, b = sorted([sizes[s[role]], sizes[segments[i-1][role]]])
                    checks[f"shoulder.{role}.{name}"] = _minimum((b.low-a.high)/2, caps["min_land_mm"])
        previous = outer, inner
        nends = int(i == 0) + int(i == len(segments)-1)
        if nends:
            flat = float(outer-inner) - radial*(2 if inner else 1)
            checks["end_land."+name] = _minimum(flat, float(caps["min_land_mm"]))
            clear = sizes[s["length"]].low - nends*c.high
            checks["end_station."+name] = _minimum(clear, caps["min_land_mm"])


def _access(p, sizes, roles, caps, checks):
    segments = p["segments"]
    lengths = [sizes[s["length"]] for s in segments]
    c = sizes[p["chamfer"]]
    for key, role in roles.items():
        if role not in ("od", "id_mm"):
            continue
        indices = [i for i, s in enumerate(segments) if s[role] == key]
        first, last = indices[0], indices[-1]
        land = sum(lengths[first:last+1], ZERO).low
        land -= c.high * (int(first == 0) + int(last+1 == len(segments)))
        checks["land."+key] = _minimum(land, caps["min_land_mm"])
        left = [sizes[s[role]] for s in segments[:first]]
        right = [sizes[s[role]] for s in segments[last+1:]]
        for kind in ("tool", "probe"):
            reach = caps[kind + "_reach_mm"]
            envelope = caps[kind + "_diameter_mm"] + 2*caps["radial_margin_mm"]
            if role == "od":
                # A radial approach. If flanked by higher lands, fit the whole envelope
                # in the slot. Otherwise overhang is possible on the open side.
                high = [max((d.high for d in side), default=0) for side in (left, right)]
                recess = max(0, min(high)-sizes[key].low)/2
                checks[f"{kind}.{key}.radial_reach"] = _minimum(reach, recess)
                if recess:
                    checks[f"{kind}.{key}.groove"] = _minimum(land, envelope)
                continue
            paths = {}
            for side, before, through in (("left", left, lengths[:last+1]),
                                          ("right", right, lengths[first:])):
                passage = min([sizes[key].low] + [d.low for d in before])
                # A straight, non-expanding cutter or gauge must contact the largest
                # target bore through every earlier shoulder, even at its lower limit.
                blocked = any(d.low < sizes[key].high for d in before)
                depth = sum(through, ZERO).high
                paths[side] = dict(passage=_minimum(passage, envelope), reach=_minimum(reach, depth),
                                   blocked_by_smaller_bore=blocked,
                                   passed=not blocked and passage >= envelope and reach >= depth)
            checks[f"{kind}.{key}.bore"] = dict(paths=paths, passed=any(s["passed"] for s in paths.values()))


def _limits(band, row):
    lo, hi = [quantity(row[k], k, -1e6, 1e6) for k in ("min_mm", "max_mm")]
    require(lo <= hi, "reversed acceptance window")
    return dict(**band.report(), required_min_mm=float(lo), required_max_mm=float(hi),
                nominal_ok=lo <= band.nominal <= hi, lower_margin_mm=float(band.low-lo),
                upper_margin_mm=float(hi-band.high), passed=lo <= band.low and band.high <= hi)


def _interfaces(request, features):
    fits, chains, names = {}, {}, set()

    def unique(row):
        key = label(row["id"], "interface")
        require(re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,63}", key)
                and key.lower() not in names, "duplicate or invalid interface id")
        names.add(key.lower())
        return key

    def size(ref, role):
        require(type(ref) is str and ref in features and features[ref][0] == role,
                f"expected {role} dimension reference, got {ref!r}")
        return features[ref][1]

    for row in rows(request["fits"], "fits", 0, 128):
        fields(row, "fit", "id", "shaft", "hole", "min_mm", "max_mm")
        key = unique(row)
        shaft, hole = size(row["shaft"], "od"), size(row["hole"], "id_mm")
        require(row["shaft"].split(".")[0] != row["hole"].split(".")[0], "fit needs two parts")
        require(shaft.nominal == hole.nominal, "fit requires same basic diameter")
        gap = hole + shaft.signed(-1)
        fit_type = "clearance" if gap.low >= 0 else "interference" if gap.high <= 0 else "transition"
        fits[key] = dict(_limits(gap, row), shaft=row["shaft"], hole=row["hole"], fit_type=fit_type,
                         basis="diametral size only")
    for row in rows(request["chains"], "chains", 0, 128):
        fields(row, "chain", "id", "terms", "min_mm", "max_mm")
        key = unique(row)
        total, terms = ZERO, {}
        for term in rows(row["terms"], "terms", 2, 64):
            fields(term, "term", "ref", "sign")
            ref, sign = term["ref"], term["sign"]
            band = size(ref, "length")
            require(ref not in terms and type(sign) is int and sign in (-1, 1),
                    "chain needs distinct lengths and integer signs +1 or -1")
            add = band.signed(sign)
            terms[ref] = dict(add.report(), sign=sign)
            total += add
        chains[key] = dict(_limits(total, row), terms=terms)
    return fits, chains


def review(request):
    """Analyse a JSON specification without requiring the optional geometry kernel."""
    fields(request, "turning", "schema", "parts", "fits", "chains")
    require(type(request["schema"]) is int and request["schema"] == 1, "expected turning schema 1")
    reports, features, failed, plan = {}, {}, [], []
    for index, p in enumerate(rows(request["parts"], "parts", 1, 16)):
        try:
            sizes, roles, caps = parse(p)
            pid = p["id"]
            require(pid.lower() not in {n.lower() for n in reports}, "duplicate part id")
            profile, tags = meridian(p, sizes)
        except ValueError as exc:
            name = p.get("id") if type(p) is dict else None
            raise ValueError(f"parts[{index}] {name!r}: {exc}") from exc
        checks = {}
        _walls(p, sizes, caps, checks)
        _access(p, sizes, roles, caps, checks)
        plan.extend(_inspect(p, sizes, roles, caps, checks))
        dimensions = {}
        for key, role in roles.items():
            features[pid+"."+key] = role, sizes[key]
            dimensions[key] = dict(sizes[key].report(), role=role, ra_um=p["dimensions"][key]["ra_um"])
        failed.extend(pid+"."+k for k, c in checks.items() if not c["passed"])
        reports[pid] = dict(dimensions=dimensions, profile=profile, edge_features=tags,
                            overall_length=sum((sizes[s["length"]] for s in p["segments"]), ZERO).report(),
                            checks=checks, basis=p["basis"], material=p["material"], condition=p["condition"],
                            process=p["process"], datum_axis=p["datum_axis"], datum_face=p["datum_face"],
                            revision=p["revision"], title=p["title"])
    fits, chains = _interfaces(request, features)
    failed.extend("fits."+key for key, row in fits.items() if not row["passed"])
    failed.extend("chains."+key for key, row in chains.items() if not row["passed"])
    return dict(schema=1, version=__version__, engineering_release=False, native_status="NOT_RUN",
                units="mm", angle_unit="deg", screening_status="FAIL" if failed else "PASS", failed=failed,
                parts=reports, fits=fits, chains=chains, inspection=plan, inspection_status="NOT_MEASURED",
                pending=["process and gauge capability evidence", "datum realization and measurement uncertainty",
                         "tool holder and fixture simulation", "form, thermal and load effects on fit",
                         "physical inspection and shop review"])
