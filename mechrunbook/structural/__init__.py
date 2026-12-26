"""Offline review of independent structural cases and revision-linked evidence."""

import hashlib
import json
import re
from math import dist, fsum, hypot, isclose

from .fatigue import deviator, directions, estimate
from .numerics import fields, mode_check, number, recover, require, vector


def _digest(value):
    try:
        data = json.dumps(value, sort_keys=True, allow_nan=False, ensure_ascii=False,
                          separators=(",", ":"))
        return hashlib.sha256(data.encode("utf-8")).hexdigest()
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("expected finite, acyclic JSON data") from exc


def binding(plan, previous=None):
    """Record these hashes when generating evidence. Keep each prior run unchanged."""
    require(type(plan) is dict, "plan must be an object")
    return {**{k: _digest(v) for k, v in plan.items()}, "previous": _digest(previous)}


def _label(s):
    require(type(s) is str and 0 < len(s) <= 256 and s.strip() == s and s.isprintable(),
            "invalid name or reference")


def _table(data, keys=None):
    require(type(data) is dict, "expected object")
    for k in data:
        _label(k)
    if keys is not None:
        require(set(data) <= set(keys), "unexpected evidence outside the plan")


def _size(value):
    require(type(value) is int and 1 <= value <= 10**12, "invalid count")
    return value


def _sequence(val, count):
    require(type(val) is list and len(val) == count, f"expected array of length {count}")


def _stamp(hash_value):
    require(type(hash_value) is str and re.fullmatch("[0-9a-f]{64}", hash_value),
            "expected lowercase SHA-256")


def _material(mat):
    fields(mat, "id E_MPa nu elastic_MPa ultimate_MPa sn", "material")
    _label(mat["id"])
    number(mat["E_MPa"], "E_MPa", 1e-6, 1e9)
    number(mat["nu"], "nu", -0.9999, 0.49999)
    number(mat["elastic_MPa"], "elastic limit", 1e-6)
    number(mat["ultimate_MPa"], "ultimate strength", mat["elastic_MPa"])
    rows = mat["sn"]
    if rows is None:
        return
    require(type(rows) is list and len(rows) >= 2, "expected at least two S-N rows")
    for i, row in enumerate(rows):
        n, a, b = vector(row, 3, "S-N")
        require(n >= 1 and min(a, b) >= 1e-9, "invalid S-N row")
        if i:
            p, x, y = rows[i-1]
            require(n > p and a < x and b < y and b/y < 1 and a/x < 1,
                    "S-N requires increasing life and decreasing amplitudes")


def _mass(plan):
    geometry = plan["geometry"]
    _table(geometry)
    for digest in geometry.values():
        _stamp(digest)
    loads = plan["loads"]
    fields(loads, "items payload_kg gravity_m_s2", "loads")
    gravity = vector(loads["gravity_m_s2"], 3, "gravity_m_s2")
    net = number(loads["payload_kg"], "payload_kg", 0)
    require(type(loads["items"]) is list and loads["items"], "missing mass ledger")
    roles = {"structure": [], "tool": [], "adapter": []}
    seen = set()
    for item in loads["items"]:
        _sequence(item, 3)
        part, role, kg = item
        _label(part)
        _label(role)
        require(part not in seen and role in roles, "duplicate physical part or unknown role")
        seen.add(part)
        roles[role].append(number(kg, "part kg", 1e-12))
    require(seen == set(geometry), "one mass per geometry instance required")
    mass = {k+"_kg": fsum(v) for k, v in roles.items()}
    total = fsum(mass.values())
    return dict(**mass, installed_kg=total, payload_kg=net, gross_if_loaded_kg=total+net,
                attached_if_loaded_kg=mass["adapter_kg"]+mass["tool_kg"]+net,
                terminal_if_loaded_kg=mass["tool_kg"]+net,
                terminal_if_loaded_weight_N=(mass["tool_kg"]+net)*hypot(*gravity))


def _schedule(case, mass, gravity):
    require(type(case) is dict, "invalid schedule")
    fields(case, "kind hours path" + (" reversal_decimals" if "reversal_decimals" in case else ""),
           "schedule")
    kind, rows = case["kind"], case["path"]
    digits = case.get("reversal_decimals")
    if digits is not None:
        require(kind == "cycle" and type(digits) is int and 6 <= digits <= 15,
                "specify 6-15 decimal places for cyclic stress reversals")
    require(kind in ("cycle", "stroke", "static"), "unknown kind")
    require(type(rows) is list and rows, "empty path")
    require(len(rows) == 1 if kind == "static" else len(rows) >= (3 if kind == "cycle" else 2),
            "wrong path length for case")
    hours = number(case["hours"], "hours", 0, 1e10)
    require((hours > 0) == (kind == "cycle"), "only cycles may have operating hours")
    expected, radii = [], []
    t_prev = None
    for row in rows:
        _sequence(row, 5)
        t, held, xyz, tool_a, payload_a = row
        number(t, "time", 0)
        require(t_prev is None or t > t_prev, "time must increase")
        t_prev = t
        require(type(held) is bool, "held must be boolean")
        vector(xyz, 3, "TCP")
        for a in (tool_a, payload_a):
            vector(a, 3, "acceleration")
            require(kind != "static" or hypot(*a) <= 1e-10, "acceleration in static case")
        kg = mass["payload_kg"] if held else 0.
        force = [mass["tool_kg"]*(g-a) + kg*(g-b) for g, a, b in zip(gravity, tool_a, payload_a)]
        expected.append((t, kg, force))
        radii.append(hypot(*xyz[:2]))
    period = rows[-1][0]-rows[0][0]
    repeats = None
    if kind == "cycle":
        require(period >= 1e-9 and rows[0][1] == rows[-1][1] and
                all(dist(a, b) <= 1e-7 for a, b in zip(rows[0][2:], rows[-1][2:])),
                "cycle needs matching path endpoints")
        repeats = hours*3600/period
    loaded = [r for r, (_, kg, _) in zip(radii, expected) if kg]
    ranges = []
    for i, (_, kg, _) in enumerate(expected):
        if kg and (not i or not expected[i-1][1]):
            ranges.append([i, i])
        elif kg:
            ranges[-1][1] = i
    return expected, dict(kind=kind, samples=len(rows), duration_s=period, repeats=repeats,
                          reversal_decimals=digits, loaded_ranges_inclusive=ranges,
                          max_radius_mm=max(radii), loaded_radius_mm=max(loaded, default=None),
                          loaded_samples=len(loaded), peak_terminal_N=max(hypot(*f) for _, _, f in expected),
                          max_payload_kg=max(m for _, m, _ in expected))


def _trend(samples, rel_limit, pressure=False):
    require(type(samples) is list, "refinement must be a list")
    previous, changes = 0, []
    for row in samples:
        _sequence(row, 2)
        n, value = row
        require(_size(n) > previous, "refinement counts must increase")
        number(value, "refinement peak", 0)
        if previous:
            changes.append(abs(value-old)/max(1e-30, old))
        previous, old = n, value
    stable = len(changes) >= 2 and max(changes[-2:]) <= rel_limit
    return {"peak_pressure_MPa" if pressure else "peak_stress_MPa": samples,
            "relative_changes": changes, "stable_last_two": stable}


def _response(req, frames, logged, result, fail, pending):
    rows, mode = logged["response"], logged["mode"]
    require(type(rows) is list and len(rows) <= len(frames), "excess response rows")
    if len(rows) < len(frames):
        pending.append("response.incomplete")
    errors, shifts, first = [], [], [None]*len(frames)
    mismatches = {"time_or_payload": [], "terminal_force": []}
    for i, row in enumerate(rows):
        _sequence(row, 5)
        t, payload, force, displacement, modes = row
        time, kg, load = frames[i]
        number(t, "response time", 0)
        number(payload, "response payload", 0)
        if not isclose(t, time, abs_tol=1e-9) or not isclose(kg, payload, abs_tol=1e-10):
            mismatches["time_or_payload"].append(i)
        err = dist(vector(force, 3, "terminal force"), load)
        errors.append(err)
        if err > 1e-6 + 1e-7*hypot(*load):
            mismatches["terminal_force"].append(i)
        shifts.append(hypot(*vector(displacement, 3, "displacement")))
        require(type(modes) is list, "expected modal frequencies")
        if modes:
            vector(modes, len(modes), "Hz")
            require(0 < modes[0] and sorted(modes) == modes, "positive sorted frequencies required")
            first[i] = modes[0]
    result["force_error_N"] = max(errors, default=None)
    for kind, indices in mismatches.items():
        if indices:
            fail.append(f"response.{kind}[{indices[0]}]")
            result[kind+"_mismatches"] = len(indices)
    if shifts:
        high = shifts.index(max(shifts))
        result.update(peak_mm=shifts[high], displacement_frame=high)
        if req["displacement_mm"] is None:
            pending.append("displacement.no_limit")
        elif shifts[high] > req["displacement_mm"]:
            fail.append("displacement.over_limit")
    # A missing row limits coverage, never an observed failure. Keep original frame IDs.
    if None in first:
        pending.append("modal.incomplete")
    limit = req["first_Hz"]
    if limit is None:
        pending.append("modal.no_limit")
    lowest = min((f for f in first if f is not None), default=None)
    if lowest is not None:
        result.update(min_first_Hz=lowest, frequency_frame=first.index(lowest))
    below = limit is not None and lowest is not None and lowest < limit
    if mode is None:
        pending.append("modal.no_witness")
    else:
        detail = mode_check(mode, first)
        result["mode"] = detail
        if detail["matches_history"] is None:
            pending.append("modal.witness_frame_missing")
        if not detail["first"] or detail["matches_history"] is False or detail["residual"] > 1e-6:
            fail.append("modal.eigenpair")
        if not detail["at_minimum"]:
            pending.append("modal.minimum_unchecked")
        hz = detail["rayleigh_Hz"]
        if limit is not None and hz < limit and not isclose(hz, limit, rel_tol=1e-12):
            below = True
    if below:
        fail.append("modal.below_limit")
    if result["kind"] == "cycle" and len(rows) == len(frames):
        if (dist(rows[0][3], rows[-1][3]) > 1e-6 or
            (first[0] is not None and first[-1] is not None and
             not isclose(first[0], first[-1], rel_tol=1e-7))):
            pending.append("response.open_cycle")


def _bound(bound, n, result, mat):
    fields(bound, "points goodman_MPa raw_MPa", "bounds")
    require(_size(bound["points"]) == n, "bound count differs from plan")
    a = number(bound["goodman_MPa"], "Goodman bound", 0)
    b = number(bound["raw_MPa"], "raw bound", 0)
    require(result["kind"] == "cycle" and mat["sn"] is not None, "bounds need a cycle and S-N")
    cycles, tail_a, tail_b = mat["sn"][-1]
    limit = (result["samples"]-1)//2*result["repeats"]/cycles
    return dict(**bound, conditional_upper=limit if a <= tail_a and b <= tail_b else None,
                source="supplied all-point amplitude bounds, field not reconstructed")


def _region(spec, data, plan, case, fail, pending):
    fields(data, "samples refinement bounds", "region")
    mat, n = plan["material"], spec["points"]
    samples = data["samples"]
    require(type(samples) is list and len(samples) <= n, "more samples than planned")
    trend = _trend(data["refinement"], plan["limits"]["relative_change"])
    out = dict(**spec, trend=trend, candidates={}, replayed=len(samples))
    if len(samples) != n:
        pending.append("coverage.sampled_only")
    if not samples:
        pending.append("coverage.no_history")
    if not trend["stable_last_two"]:
        pending.append("mesh.not_stable")
    peaks = [p for _, p in data["refinement"]]
    if peaks and max(peaks) >= mat["elastic_MPa"]:
        fail.append("mesh.elastic_limit")
    if data["bounds"] is not None and mat["sn"] is None:
        pending.append("bounds.no_curve")
    elif data["bounds"] is not None:
        out["bounds"] = _bound(data["bounds"], n, case, mat)
        if out["bounds"]["conditional_upper"] is None or out["bounds"]["conditional_upper"] >= 1:
            pending.append("bounds.insufficient")
    vm_max = 0.
    complete = len(samples) == n
    for point in samples:
        fields(point, "id stress_MPa extra_directions element", "sample")
        label = point["id"]
        _label(label)
        require(label not in out["candidates"], "duplicate integration point")
        stress = point["stress_MPa"]
        require(type(stress) is list and len(stress) <= case["samples"], "invalid stress length")
        extra = point["extra_directions"]
        list(directions(extra))
        vm = [hypot(*deviator(vector(row, 6, "stress_MPa"))) for row in stress]
        item = out["candidates"][label] = {}
        exceeds = False
        if vm:
            peak = max(vm)
            vm_max = max(vm_max, peak)
            item.update(peak_MPa=peak, peak_frame=vm.index(peak))
            exceeds = peak >= mat["elastic_MPa"]
        if point["element"] is None:
            pending.append(label+".no_element")
        else:
            check = item["element"] = recover(point["element"], mat, stress, case["samples"])
            recovered = hypot(*deviator(check["stress_MPa"]))
            exceeds = exceeds or recovered >= mat["elastic_MPa"]
            vm_max = max(vm_max, recovered)
            if check["matches"] is None:
                pending.append(label+".element_frame_missing")
            elif not check["matches"]:
                fail.append(label+".tensor_mismatch")
            elif not isclose(vm[check["frame"]], peak, abs_tol=1e-6):
                pending.append(label+".peak_not_recovered")
        if exceeds:
            fail.append(label+".elastic_limit")
        if len(stress) != case["samples"]:
            complete = False
            pending.append(label+".incomplete_tensor_history")
        elif case["kind"] == "cycle":
            if dist(stress[0], stress[-1]) > 1e-7:
                pending.append(label+".open_cycle")
            elif mat["sn"] is None:
                pending.append(label+".no_curve")
            else:
                item["damage"] = estimate(stress, mat, case["repeats"], extra,
                                          case["reversal_decimals"])
                for method, stats in item["damage"].items():
                    key = label+"."+method
                    if stats["lower"] >= 1:
                        fail.append(key+".damage")
                    if stats["upper"] is None:
                        pending.append(key+".outside_curve")
                    elif stats["lower"] < 1 <= stats["upper"]:
                        pending.append(key+".interval_crosses_limit")
                    if "bounds" in out:
                        field = "goodman_MPa" if method == "goodman" else "raw_MPa"
                        amp = stats["peak_amplitude_MPa"]
                        if amp is None or amp > out["bounds"][field]+1e-6:
                            out["bounds"]["conditional_upper"] = None
                            fail.append(key+".bound_contradicted")
    if peaks and samples:
        if vm_max > peaks[-1]+1e-6 or (complete and abs(vm_max-peaks[-1]) > 1e-6):
            fail.append("mesh.peak_mismatch")
    return out


def _review(run, previous):
    fields(run, "plan evidence", "run")
    plan, data = run["plan"], run["evidence"]
    fields(plan, "revision geometry material boundary loads spectrum solver regions contacts limits", "plan")
    fields(data, "binding source cases pressure", "evidence")
    for k in ("revision", "solver", "boundary"):
        _label(plan[k])
    _material(plan["material"])
    mass = _mass(plan)
    req = plan["limits"]
    fields(req, "displacement_mm first_Hz relative_change", "limits")
    for k in ("displacement_mm", "first_Hz"):
        if req[k] is not None:
            number(req[k], k, 1e-12)
    number(req["relative_change"], "relative_change", 0, 1)
    contacts, spectrum, regions = plan["contacts"], plan["spectrum"], plan["regions"]
    require(type(contacts) is list, "invalid contacts")
    for key in contacts:
        _label(key)
    require(len(set(contacts)) == len(contacts), "duplicate contact")
    _table(spectrum)
    _table(regions)
    require(spectrum, "declare a case")
    sides = set()
    for region in regions.values():
        fields(region, "part scope points", "region plan")
        part, level = region["part"], region["scope"]
        _label(part)
        require(part in plan["geometry"] and level in ("global", "local"), "invalid region")
        _size(region["points"])
        sides.add(level)
    schedules = {k: _schedule(v, mass, plan["loads"]["gravity_m_s2"]) for k, v in sorted(spectrum.items())}
    stamps = binding(plan, previous)
    _table(data["binding"], stamps)
    for digest in data["binding"].values():
        _stamp(digest)
    changed = [k for k, digest in sorted(stamps.items()) if data["binding"].get(k) != digest]
    require(data["source"] in ("solid3d", "beam", "rigid", "measurement"), "unknown source")
    fail, pending = [], []
    out = dict(revision=plan["revision"], source=data["source"], run_sha256=_digest(run),
               failed=fail, pending=pending, mass=mass, stale=changed, cases={}, pressure={})
    if changed:
        pending.extend("stale."+k for k in changed)
        return dict(**out, status="UNVERIFIED",
                    recompute=["loads", "solid response", "modes", "fatigue", "coverage"])
    _table(data["cases"], spectrum)
    _table(data["pressure"], contacts)
    if data["source"] != "solid3d":
        pending.append("solid3d.required")
    for level in sorted({"local", "global"} - sides):
        pending.append("missing."+level)
    if sum(s["kind"] == "cycle" for s in spectrum.values()) > 1:
        pending.append("independent_cycles.no_combined_damage")
    if mass["payload_kg"]:
        cyclic = [info for _, info in schedules.values() if info["kind"] == "cycle"]
        if not any(info["loaded_samples"] for _, info in schedules.values()):
            pending.append("payload.unexercised")
        elif cyclic and not any(info["loaded_samples"] for info in cyclic):
            pending.append("payload.no_loaded_cycle")
    for k in contacts:
        trend = _trend(data["pressure"].get(k, []), req["relative_change"], pressure=True)
        out["pressure"][k] = trend
        if not trend["stable_last_two"]:
            pending.append("pressure."+k+".not_stable")
    for k, (frames, result) in schedules.items():
        out["cases"][k] = result
        if k not in data["cases"]:
            pending.append(k+".missing_case")
            continue
        measured = data["cases"][k]
        fields(measured, "response mode regions", "case evidence")
        _table(measured["regions"], regions)
        errors, gaps = [], []
        _response(req, frames, measured, result, errors, gaps)
        result["regions"] = {}
        for name, spec in sorted(regions.items()):
            if name not in measured["regions"]:
                gaps.append(name+".missing_region")
                continue
            issues, missing = [], []
            entry = _region(spec, measured["regions"][name], plan, result, issues, missing)
            result["regions"][name] = entry
            errors.extend(name+"."+s for s in issues)
            gaps.extend(name+"."+s for s in missing)
        fail.extend(k+"."+s for s in errors)
        pending.extend(k+"."+s for s in gaps)
    return dict(**out, status="FAIL" if fail else "UNVERIFIED" if pending else "PASS")


def review(data: dict) -> dict:
    """Recalculate supplied evidence for each independent case and retained revision."""
    fields(data, "schema plan evidence history", "request")
    require(type(data["schema"]) is int and data["schema"] == 1, "expected schema 1")
    require(type(data["history"]) is list, "history must be a list")
    history, previous = [], None
    for run in data["history"]:
        history.append(_review(run, previous))
        previous = run
    current = _review(dict(plan=data["plan"], evidence=data["evidence"]), previous)
    if any(r["stale"] for r in history):
        current["pending"].append("history.invalid_binding")
    if any(r["revision"] == current["revision"] and r["failed"] for r in history):
        current["pending"].append("history.unresolved_same_revision")
    if current["pending"] and current["status"] == "PASS":
        current["status"] = "UNVERIFIED"
    return dict(**current, history=history, engineering_release=False, safety_release=False,
                scope="Independent discrete case screens on supplied fields and modal witnesses.",
                exclusions=["rated payload", "measured accuracy", "forced vibration",
                            "fracture time", "manufacturing or operating release"])
