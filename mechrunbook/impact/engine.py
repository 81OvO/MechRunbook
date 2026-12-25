"""One-cycle contact assessment with independent evidence and numerical gates."""
from copy import deepcopy
from math import sqrt

from .. import __version__
from ..solid.spec import require
from ..verification.inputs import fields, number
from .integrate import analytic_test, integrate, properties, refinement


def _source(row):
    require(row["basis"] in ("assumed", "documented") and type(row["source"]) is str and
            row["source"].isprintable() and row["source"].strip() and len(row["source"]) <= 1024,
            "expected source and assumed or documented basis")


def _validate(req):
    fields(req, "impact", "schema", "basis", "source", "mass_kg", "speed_mm_s", "gap_mm", "drive_N",
           "normal_N", "mu_k", "mu_s", "viscous_Ns_m", "damper_Ns_m", "beam", "fatigue",
           "cycles", "limits", "integration")
    require(type(req["schema"]) is int and req["schema"] == 1, "expected schema 1")
    _source(req)
    number(req["mass_kg"], "mass_kg", .0001, 1e6)
    number(req["speed_mm_s"], "speed_mm_s", .001, 1e5)
    number(req["gap_mm"], "gap_mm", 0, 1e6)
    number(req["drive_N"], "drive_N", -1e8, 1e8)
    number(req["normal_N"], "normal_N", 0, 1e8)
    number(req["mu_k"], "mu_k", 0, 5)
    number(req["mu_s"], "mu_s", req["mu_k"], 5)
    for key in ("viscous_Ns_m", "damper_Ns_m"):
        number(req[key], key, 0, 1e9)
    number(req["cycles"], "cycles", 1, 10**15, integer=True)
    beam = req["beam"]
    fields(beam, "beam", "length_mm", "width_mm", "thickness_mm", "E_MPa", "yield_MPa")
    for key in beam:
        number(beam[key], key, .001, 1e7 if key == "E_MPa" else 1e5)
    fatigue = req["fatigue"]
    if fatigue is not None:
        fields(fatigue, "fatigue", "basis", "source", "ultimate_MPa", "reference_amplitude_MPa",
               "reference_cycles", "slope", "min_amplitude_MPa", "max_amplitude_MPa")
        _source(fatigue)
        number(fatigue["reference_cycles"], "reference_cycles", 1, 10**15, integer=True)
        number(fatigue["ultimate_MPa"], "ultimate_MPa", beam["yield_MPa"], 1e6)
        number(fatigue["slope"], "slope", .1, 20)
        for key in ("min_amplitude_MPa", "max_amplitude_MPa", "reference_amplitude_MPa"):
            number(fatigue[key], key, .001, 1e5)
        require(fatigue["min_amplitude_MPa"] <= fatigue["reference_amplitude_MPa"] <=
                fatigue["max_amplitude_MPa"] < fatigue["ultimate_MPa"] and
                fatigue["min_amplitude_MPa"] < fatigue["max_amplitude_MPa"], "invalid S-N range")
    lim = req["limits"]
    fields(lim, "limits", "yield_factor", "max_reaction_N", "max_compression_mm",
           "max_acceleration_m_s2", "max_rebound_mm_s", "max_damage")
    for key in lim:
        number(lim[key], key, 1 if key == "yield_factor" else 1e-9, 1 if key == "max_damage" else 1e12)
    opts = req["integration"]
    fields(opts, "integration", "step_s", "horizon_s", "relative_tol", "energy_tol")
    number(opts["step_s"], "step_s", 1e-9, 10)
    number(opts["horizon_s"], "horizon_s", opts["step_s"], 1000)
    require(opts["horizon_s"]/opts["step_s"] <= 100000.000001, "limit horizon to 100000 coarse steps")
    number(opts["relative_tol"], "relative_tol", 1e-9, .05)
    number(opts["energy_tol"], "energy_tol", 1e-9, .01)


def _fatigue(req, stress, pending):
    curve = req["fatigue"]
    if curve is None:
        pending.append("fatigue.missing_curve")
        return None
    # One reset stroke is one zero-to-peak-to-zero bending cycle, R=0.
    mean = amplitude = stress/2
    equivalent = amplitude/(1-mean/curve["ultimate_MPa"])
    result = dict(mean_MPa=mean, amplitude_MPa=amplitude, equivalent_MPa=equivalent,
                  life_cycles=None, damage=None, requested_cycles=req["cycles"])
    if not curve["min_amplitude_MPa"] <= equivalent <= curve["max_amplitude_MPa"]:
        pending.append("fatigue.outside_curve")
    else:
        life = curve["reference_cycles"]*(curve["reference_amplitude_MPa"]/equivalent)**curve["slope"]
        result.update(life_cycles=life, damage=req["cycles"]/life)
    return result


def solve(request):
    """Audit one complete impact and release, from SI and millimetre inputs."""
    _validate(request)
    opts, beam, limits = request["integration"], request["beam"], request["limits"]
    h, horizon = opts["step_s"], opts["horizon_s"]
    k, stress_per_N = properties(request)
    mass = request["mass_kg"]
    scale = sqrt(k/mass) + (request["damper_Ns_m"]+request["viscous_Ns_m"])/mass
    pending, failed, checks = [], [], {}
    assumed = [key for key, row in (("duty", request), ("fatigue", request["fatigue"]))
               if row is not None and row["basis"] == "assumed"]
    result = dict(schema=1, version=__version__, inputs=deepcopy(request), engineering_release=False,
                  native_status="NOT_RUN", status="UNVERIFIED", screening_status="UNVERIFIED",
                  stiffness_N_mm=k/1000, bending_MPa_per_N=stress_per_N, assumptions=assumed,
                  failed=failed, pending=pending, checks=checks, fatigue=None,
                  events=None, energy=None, peaks=None, history=[], analytic=None,
                  convergence=dict(passed=False, step_parameter=h*scale, step_limit_s=.4/scale))
    if h*scale > .4:
        pending.append("integration.step_too_large")
        return result
    coarse = integrate(request, h, horizon)
    fine = integrate(request, h/2, horizon, record=True)
    result.update(fine)
    cg = result["convergence"]
    cg.update(refinement(coarse, fine), coarse={k:v for k,v in coarse.items() if k != "history"})
    benchmark = analytic_test(request, h/2)
    result["analytic"] = benchmark
    if not cg["same_event"] or cg["maximum"] > opts["relative_tol"]:
        pending.append("integration.refinement")
    if max(r["energy"]["max_relative_residual"] for r in (coarse, fine)) > opts["energy_tol"]:
        pending.append("integration.energy")
    if not benchmark["complete"] or benchmark["maximum"] > opts["relative_tol"]:
        pending.append("integration.analytic")
    cg["passed"] = not pending
    ending = fine["events"]["ending"]
    if ending == "HORIZON":
        pending.append("integration.truncated")
    elif ending != "SEPARATED" and cg["passed"]:
        failed.append("event."+ending)
    peaks = fine["peaks"]
    if beam["length_mm"] < 10*beam["thickness_mm"]:
        pending.append("beam.slenderness")
    if peaks["compression_mm"] > .05*beam["length_mm"]:
        pending.append("beam.large_deflection")
    if peaks["stress_MPa"] >= beam["yield_MPa"]:
        pending.append("beam.yield_reached")

    def upper(key, value, limit):
        if value is None:
            return
        checks[key] = dict(actual=value, maximum=limit, margin=limit-value, passed=value <= limit)
        if value > limit and cg["passed"]:
            failed.append(key)

    for key in ("compression_mm", "reaction_N", "acceleration_m_s2", "rebound_mm_s"):
        upper(key, peaks[key], limits["max_"+key])
    upper("stress_MPa", peaks["stress_MPa"], beam["yield_MPa"]/limits["yield_factor"])
    if cg["passed"] and ending == "SEPARATED" and not any(p.startswith("beam.") for p in pending):
        result["fatigue"] = _fatigue(request, peaks["stress_MPa"], pending)
        if result["fatigue"] is not None and result["fatigue"]["damage"] is not None:
            damage = result["fatigue"]["damage"]
            stress = coarse["peaks"]["stress_MPa"]
            old = _fatigue(request, stress, []) if stress < beam["yield_MPa"] else None
            if not old or old["damage"] is None:
                pending.append("fatigue.coarse_outside_curve")
            else:
                change = abs(old["damage"]-damage)/max(old["damage"], damage)
                cg["damage_relative_change"] = change
                if change > opts["relative_tol"]:
                    pending.append("fatigue.refinement")
                    cg["passed"] = False
                else:
                    upper("damage", damage, limits["max_damage"])
    else:
        pending.append("fatigue.incomplete_or_invalid_cycle")
    screen = "FAIL" if failed else "UNVERIFIED" if pending else "PASS"
    result.update(screening_status=screen, status="UNVERIFIED" if screen == "PASS" and assumed else screen)
    return result
