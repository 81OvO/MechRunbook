"""Nominal plate layout. Validate input precision before any geometric operation."""
from decimal import Decimal
import re


def fields(obj, name, *keys):
    if type(obj) is not dict or set(obj) != set(keys):
        raise ValueError(f"{name}: expected exactly {', '.join(keys)}")


def number(value, name, low, high, quantum="0.001"):
    """Return exact fixed-point values even for JSON read as binary floats by callers."""
    if type(value) not in (int, float, Decimal):
        raise ValueError(f"{name} requires a number")
    value = Decimal(str(value))
    if not value.is_finite() or not low <= value <= high:
        raise ValueError(f"{name} out of range [{low}, {high}]")
    if value != value.quantize(Decimal(quantum)):
        raise ValueError(f"{name} must be a multiple of {quantum}")
    return value


def scalar(value):
    return int(value) if value == int(value) else float(value)


def normalize(spec):
    """Check a closed schema and canonicalize integral dimensions and signed zeros."""
    fields(spec, "request", "schema", "drawing", "revision", "material", "length_mm",
           "width_mm", "thickness_mm", "lower_mm", "upper_mm", "ra_um", "ribs")
    if type(spec["schema"]) is not int or spec["schema"] != 1:
        raise ValueError("schema must be integer 1")
    for name, pattern in (("drawing", r"[A-Z][A-Z0-9-]{0,11}"), ("revision", r"[A-Z0-9]{1,3}"),
                          ("material", r"[A-Z][A-Z0-9.-]{0,11}")):
        if type(spec[name]) is not str or not re.fullmatch(pattern, spec[name]):
            raise ValueError(f"{name} must match {pattern}")
    out = dict(spec)
    for name, low, high in (("length_mm", 30, 3000), ("width_mm", 5, 1000),
                            ("thickness_mm", 1, 200), ("lower_mm", -5, 0),
                            ("upper_mm", 0, 5), ("ra_um", Decimal("0.05"), 50)):
        out[name] = scalar(number(spec[name], name, low, high))
    if out["lower_mm"] == out["upper_mm"]:
        raise ValueError("length tolerance must have a positive span")
    ribs = spec["ribs"]
    if ribs is not None:
        fields(ribs, "ribs", "offset_mm", "thickness_mm", "height_mm", "leg_mm")
        out["ribs"] = {}
        for name, low, high in (("offset_mm", 1, 1500), ("thickness_mm", 2, 100),
                                ("height_mm", 5, 500), ("leg_mm", 1, 20)):
            out["ribs"][name] = scalar(number(ribs[name], "ribs."+name, low, high))
    return out


def _layout(spec, length_min):
    """Lay out the weld toes at the shortest allowed length, then place nominal parts."""
    ribs = spec["ribs"]
    offset, t, h, leg = (Decimal(str(ribs[k])) for k in ("offset_mm", "thickness_mm", "height_mm", "leg_mm"))
    if leg > min(t, h, Decimal(str(spec["thickness_mm"]))):
        raise ValueError("weld leg exceeds plate thickness, rib thickness or rib height")
    footprint = t/2 + leg
    if offset <= footprint:
        raise ValueError("a weld toe would reach a base end")
    if 2*(offset+footprint) >= length_min:
        raise ValueError("ribs or weld toes would touch or overlap at minimum length")
    length = Decimal(str(spec["length_mm"]))
    return [(center-t/2, center+t/2) for center in (offset, length-offset)]


def build(request: dict) -> dict:
    """Derive finished-part BOM, instance locations, weld runs and inspection limits."""
    spec = normalize(request)
    family, rev, ribs = spec["drawing"], spec["revision"], spec["ribs"]
    length, width, thick = (spec[k] for k in ("length_mm", "width_mm", "thickness_mm"))
    low, high = (Decimal(str(length))+Decimal(str(spec[k])) for k in ("lower_mm", "upper_mm"))
    base = family+"-01"
    assembly = family+"-00" if ribs else None
    parts = [(base, "BASE", length, thick)]
    instances = [dict(id="B1", item=1, part=base, x_mm=0, y_mm=0, z_mm=0)]
    welds = []
    if ribs:
        rib = family+"-02"
        parts.append((rib, "RIB", ribs["thickness_mm"], ribs["height_mm"]))
        for i, edges in enumerate(_layout(spec, low), 1):
            key = f"R{i}"
            instances.append(dict(id=key, item=2, part=rib, x_mm=scalar(edges[0]), y_mm=0, z_mm=thick))
            for side, x in zip(("-X", "+X"), edges, strict=True):
                welds.append(dict(id=f"W{len(welds)+1}", rib=key, side=side, x_mm=scalar(x),
                                  z_mm=thick, leg_mm=ribs["leg_mm"], length_mm=width))
    bom = [dict(item=i, part=part, revision=rev, name=name, material=spec["material"],
                qty=sum(row["part"] == part for row in instances), x_mm=x, y_mm=width, z_mm=z)
           for i, (part, name, x, z) in enumerate(parts, 1)]
    inspection = [
        dict(id="L", part=base, revision=rev, feature="B1 ends along X", unit="mm", nominal=length,
             minimum=scalar(low), maximum=scalar(high)),
        dict(id="Ra", part=base, revision=rev, feature="B1 underside Z=0", unit="um", nominal=None,
             minimum=None, maximum=spec["ra_um"]),
    ]
    return dict(schema=1, status="OK", purpose="DESIGN_REVIEW_ONLY",
                drawing=family, revision=rev, assembly=assembly,
                length_min_mm=scalar(low), length_max_mm=scalar(high),
                bom=bom, instances=instances, inspection=inspection, welds=welds,
                weld_total_mm=scalar(Decimal(str(width))*len(welds)),
                weld_type="CONTINUOUS_EQUAL_LEG_FILLET" if welds else None,
                sheets={"base.svg": base, **({"rib.svg":rib, "assembly.svg":assembly} if ribs else {})})
