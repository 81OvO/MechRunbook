"""Search geometry, elbow signs and independent drives from a path request."""
from itertools import product

from . import gears
from .inputs import validate
from .path import Stop, trace


def _candidate(spec, key, geometry):
    row = dict(id=key, geometry=geometry, failed=[], unresolved=[])
    try:
        row.update(trace(spec, geometry))
    except Stop as e:
        row.update(status=e.status, location=e.where)
        row["failed" if e.status == "FAIL" else "unresolved"].append(e.reason)
        return row
    gears.design(spec, row)
    return row


def fivebar(request):
    """Return a reproducible numerical screen. A selected design is a study reference."""
    spec = validate(request)
    keys = ("base_mm", "crank_mm", "rod_mm", "elbows")
    grid = product(*(spec["geometry"][k] for k in keys))
    candidates = [_candidate(spec, f"G{j:03d}", dict(zip(keys, values)))
                  for j,values in enumerate(grid, 1)]
    course = spec["mode"] == "course"
    rank = ["distinct_trains", "total_teeth", "id"] if course else ["-min_sine_bound", "id"]
    passed = [row for row in candidates if row["status"] == "PASS"]
    for row in passed:
        row["min_sine_bound"] = min(row["bounds"]["min_sines"])
    if course:
        passed.sort(key=lambda c:tuple(c[k] for k in rank))
    else:
        passed.sort(key=lambda c:(-c["min_sine_bound"], c["id"]))
    matches = [row["id"] for row in passed]
    pending = any(c["status"] == "UNVERIFIED" for c in candidates)
    screening = "PASS" if passed else ("UNVERIFIED" if pending else "FAIL")
    status = screening
    if passed and (not course or spec["basis"] == "assumed"):
        status = "UNVERIFIED"
    return dict(schema=1, model=spec["model"], mode=spec["mode"], inputs=spec,
                mobility=dict(links_with_ground=5, revolute_pairs=5, independent_inputs=2,
                              added_pinions=2, added_revolute_pairs=2, gear_constraints=2),
                dof=3*(5-1)-2*5, driven_dof=3*(7-1)-2*7-2,
                candidates=candidates, technical_matches=matches, rank=rank,
                selected=matches[0] if matches else None, screening_status=screening, status=status,
                engineering_release=False, unchecked=["collision", "dynamic_loads", "strength",
                                                      "manufacture", "safety", "hardware"])
