"""Offline, millimetre-based carrier geometry and reference drawing generator."""

import argparse
import csv
from dataclasses import asdict, dataclass, fields
from decimal import Decimal
import io
import json
import math
from pathlib import Path
import sys

from drawing import make_dxf, make_svg


@dataclass(frozen=True)
class Dimensions:
    width: float
    height: float
    thickness: float
    chamfer: float
    pad_diameter: float
    pad_rise: float
    bore_diameter: float
    bearing_pitch: float
    mount_diameter: float
    mount_pitch_x: float
    mount_pitch_y: float
    relief_diameter: float
    relief_pitch: float
    min_web: float


@dataclass(frozen=True)
class Hole:
    id: str
    x_mm: float
    y_mm: float
    diameter_mm: float
    depth_mm: float


def unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"Duplicate field {name}")
        result[name] = value
    return result


def load(path):
    with path.open("rb") as stream:
        raw = stream.read(16_385)
    if len(raw) > 16_384:
        raise ValueError("Input exceeds 16 KiB")
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                      parse_float=Decimal, parse_int=Decimal)
    required = {f.name for f in fields(Dimensions)}
    if not isinstance(data, dict) or set(data) != required:
        raise ValueError("Expected exactly these dimensions in mm: " + ", ".join(sorted(required)))
    for name, value in data.items():
        if (not isinstance(value, Decimal) or not value.is_finite()
                or not Decimal(".001") <= value <= 10000 or value != value.quantize(Decimal(".001"))):
            raise ValueError(f"{name} must be a number from 0.001 to 10000 mm, up to three decimals")
    return Dimensions(**{key: float(value) for key, value in data.items()})


def geometry(d):
    a, b, c = d.width/2, d.height/2, d.chamfer
    if c >= min(a, b):
        raise ValueError("The four chamfers must leave a straight edge on every side")
    outline = [(-a+c, -b), (a-c, -b), (a, -b+c), (a, b-c),
               (a-c, b), (-a+c, b), (-a, b-c), (-a, -b+c)]
    sx, mx, my, ry = (n/2 for n in (d.bearing_pitch, d.mount_pitch_x,
                                   d.mount_pitch_y, d.relief_pitch))
    holes = [
        Hole("B1", -sx, 0, d.bore_diameter, d.thickness+d.pad_rise),
        Hole("B2", sx, 0, d.bore_diameter, d.thickness+d.pad_rise),
        Hole("M1", -mx, my, d.mount_diameter, d.thickness),
        Hole("M2", mx, my, d.mount_diameter, d.thickness),
        Hole("M3", -mx, -my, d.mount_diameter, d.thickness),
        Hole("M4", mx, -my, d.mount_diameter, d.thickness),
        Hole("R1", 0, ry, d.relief_diameter, d.thickness),
        Hole("R2", 0, -ry, d.relief_diameter, d.thickness),
    ]

    # The footprint of an axial bore includes the complete annular pad.
    gaps = {"pad wall": (d.pad_diameter-d.bore_diameter)/2}
    # Decimal input is a multiple of 0.001 mm. Twice the micrometre
    # count (0.0005 mm units) also represents centres and radii exactly.
    def ticks(mm):
        return round(mm*2000)

    def check(name, accepted):
        if not accepted:
            raise ValueError(f"{name} clearance {gaps[name]:.9g} mm is below {d.min_web:g} mm")

    check("pad wall", ticks(gaps["pad wall"]) >= ticks(d.min_web))
    seen = []
    for hole in holes:
        x, y = hole.x_mm, hole.y_mm
        radius = (d.pad_diameter if hole.id.startswith("B") else hole.diameter_mm)/2
        # Signed distances to the supporting lines of the convex octagon.
        gaps[hole.id+" side"] = min(a-abs(x), b-abs(y)) - radius
        gaps[hole.id+" chamfer"] = (a+b-c-abs(x)-abs(y))/math.sqrt(2) - radius
        check(hole.id+" side", ticks(gaps[hole.id+" side"]) >= ticks(d.min_web))
        edge = ticks(a+b-c-abs(x)-abs(y))
        check(hole.id+" chamfer", edge >= 0 and edge**2 >= 2*ticks(radius+d.min_web)**2)
        for other, r in seen:
            gap = math.hypot(x-other.x_mm, y-other.y_mm) - radius - r
            key = other.id+" to "+hole.id
            gaps[key] = gap
            check(key, ticks(x-other.x_mm)**2 + ticks(y-other.y_mm)**2 >= ticks(radius+r+d.min_web)**2)
        seen.append((hole, radius))
    critical = min(gaps, key=gaps.get)

    blank = (d.width*d.height - 2*c*c) * d.thickness
    pads = 2 * math.pi * (d.pad_diameter/2)**2 * d.pad_rise
    removed = math.fsum(math.pi*(hole.diameter_mm/2)**2*hole.depth_mm for hole in holes)
    summary = dict(units="mm", parameters=asdict(d), outline_xy_mm=outline,
                   through_holes=[asdict(hole) for hole in holes],
                   limiting_clearance=critical, minimum_clearance_mm=gaps[critical],
                   base_mm3=blank, pads_mm3=pads, removed_mm3=removed,
                   theoretical_volume_mm3=blank+pads-removed,
                   projection="third_angle", material=None, tolerances=None,
                   engineering_release=False, solidworks_run=False)
    return outline, holes, summary


def generate(source, destination):
    d = load(source)
    outline, holes, summary = geometry(d)
    csv_text = io.StringIO(newline="")
    writer = csv.DictWriter(csv_text, fieldnames=[f.name for f in fields(Hole)])
    writer.writeheader()
    for hole in holes:
        row = asdict(hole)
        writer.writerow({k: round(v, 4) if isinstance(v, float) else v for k,v in row.items()})
    files = {"carrier.svg": make_svg(d, outline, holes, summary),
             "carrier.dxf": make_dxf(d, outline, holes),
             "holes.csv": csv_text.getvalue(),
             "summary.json": json.dumps(summary, allow_nan=False, indent=2) + "\n"}
    # Finish all validation and rendering before reserving a new directory.
    destination.mkdir()
    for name, text in files.items():
        with (destination/name).open("x", encoding="utf-8", newline="") as stream:
            stream.write(text)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path, help="new directory inside an existing folder")
    args = parser.parse_args()
    try:
        result = generate(args.source, args.destination)
    except (OSError, ValueError, ArithmeticError, RecursionError) as error:
        print(f"Rejected: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "REFERENCE_ONLY",
                      "through_holes": len(result["through_holes"]),
                      "theoretical_volume_mm3": result["theoretical_volume_mm3"],
                      "minimum_clearance_mm": result["minimum_clearance_mm"],
                      "solidworks_run": False}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
