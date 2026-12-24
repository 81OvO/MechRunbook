# Horizontal feed axis screening

[axis.json](axis.json) contains a synthetic duty cycle and twelve invented components.
The identifiers, costs, efficiencies, pairing factors and ratings serve only to demonstrate
selection. No vendor has qualified these combinations. A passing result covers the
nineteen checks below and gives no purchasing, manufacturing or safety approval.

Run the example from the repository root with Python 3.12.

~~~sh
python -m mechrunbook sizing select examples/sizing/axis.json --out study
python -m mechrunbook sizing verify study
~~~

The output directory must be new. Open `study/report.html` locally, or join
`combinations.csv` and `checks.csv` by `position`. The full signed spectra are in
`selection.json`. For an in-memory study, call `mechrunbook.sizing.select(request)`.
The API raises `ValueError` for invalid data and returns a complete `FAIL` result for
a valid study with zero feasible combinations.

## Input contract

Every field shown in the example is required. Unknown fields and implicit unit
conversions are rejected. Set `schema` to integer 1 and `source` to `"illustrative"`.
Use finite JSON numbers, without unit strings or booleans. Bounds are inclusive and
describe the numerical domain of the example. Physical suitability still needs review.

| Duty field | Range | Meaning |
|---|---:|---|
| stroke_mm | 0.1–4900 | One-way travel S |
| mass_kg | 0.01–10000 | Total translating mass m, including payload |
| speed_mm_s | 0.1–10000 | Speed cap V |
| accel_mm_s2 | 0.1–100000 | Common acceleration and deceleration magnitude a |
| dwell_s | 0–3600 | Rest at each reversal |
| forward_n, return_n | 0–10⁶ | Constant resistance opposing travel in each direction |
| radial_n | 0.01–10⁶ | Assumed total radial reaction at the fixed unit, including weight |
| span_mm | 100–5000 | Bearing span, at least S + 100 mm |
| life_h | 1–10⁷ | Required basic rating life in hours of repeated cycles |

The 100 mm reserve is an illustrative allowance for end clearances and nut length.
The same `radial_n` must envelope every candidate. Use a separate case if support
reactions change significantly. Guides carry the translating weight on this level axis.

Each of `motors`, `screws`, `bearings` and `reducers` must contain 1–100 records.
The Cartesian product is limited to 2000 combinations. Each record requires a unique
case-insensitive `id` within its group, matching `[A-Za-z0-9][A-Za-z0-9_-]{0,31}`,
and integer `cost_points` in 1–1000000. Points are relative costs without currency.

| Group | Additional required fields | Meaning |
|---|---|---|
| Motor | shaft_mm, rotor_kg_m2, max_rpm, continuous_nm, peak_nm, max_inertia_ratio | Input shaft, rotor inertia, speed and torque bounds, allowed external-to-rotor inertia ratio |
| Screw | diameter_mm, root_mm, lead_mm, journal_mm, drive_mm, max_rpm, dn_mm_rpm | Nominal and root diameters, travel per revolution, fixed journal, drive tip, speed and diameter × speed limits |
| Fixed bearing unit | bore_mm, max_rpm, x, y, x0, y0 | Journal bore, speed, dynamic and static combined-load coefficients for the complete pair |
| Reducer | ratio, input_mm, output_mm, input_kg_m2, max_input_rpm, continuous_nm, peak_nm | Motor turns per screw turn, mating bores, internal input-referred inertia, input speed limit and **output** torque limits |
| Screw and fixed unit | dynamic_n, static_n | Dynamic rating C at one million turns, static rating C₀ |
| Screw and reducer | eta_drive, eta_back | Positive-power and backdriven efficiencies, applied independently |

Catalog dimensions are in mm (0.1–250), inertias in kg·m² (10⁻⁹–100), speed
ratings in rpm (1–100000), torque ratings in N·m (0.0001–100000), and load
ratings in N (1–10⁸). The DN range is 1–10⁷ mm·rpm. Efficiencies are 0.05–1,
load coefficients 0.001–20, reduction ratios 1–1000 and inertia ratio limits
0.01–1000. Continuous torque cannot exceed peak. The root diameter must be below
nominal and both end diameters must be at most nominal.

## Motion and power flow

One cycle consists of outward motion, rest, return motion and rest. Using consistent
mm and seconds, the peak speed is `v = min(V, √(a S))`. Each ramp takes `tₐ = v/a`,
cruise takes `t꜀ = (S − v²/a)/v`, and the cycle takes
`T = 2 (2 tₐ + t꜀ + dwell_s)`. The speed profile is triangular when `a S ≤ V²`.
Zero-duration phases are omitted. Segment distance is the magnitude of mean velocity
times duration. Signed speeds, accelerations and forces are positive on the outward axis.

For the following equations, convert lengths to metres, speeds to m/s and
accelerations to m/s². Let `s` be the sign of segment velocity, `aⱼ` signed acceleration
and `Rⱼ` the specified resistance in that direction. Axial force is
`Fⱼ = m aⱼ + s Rⱼ`. The axial force and both drive torques are zero during dwell.
Holding force, preload drag and gravity along the axis are excluded.

Let lead be `p`, effective radius `r = p/(2π)`, reducer ratio `i`, span `L` and
nominal diameter `D`. The peak screw speed is `60 v/p` rpm and motor speed is
`i` times that value. Screw acceleration is `α = aⱼ/r` and motor acceleration is
`i α`. The full solid steel cylinder approximation gives
`Jₛ = ρ π D⁴ L/32` with `ρ = 7850 kg/m³`.

For either stage, define `transfer(q) = q / eta_drive` when `q s ≥ 0`, and
`q × eta_back` when `q s < 0`. Apply the correct stage efficiencies at each step.

1. The screw torque due to translation is `Tₛ = transfer_screw(Fⱼ r)`.
2. The reducer output torque is `Tₒ = Tₛ + Jₛ α`.
3. The motor torque is `Tₘ = transfer_reducer(Tₒ/i) + (Jᵢₙ + Jᵣ) i α`,
   where `Jᵢₙ` is the reducer input-referred inertia and `Jᵣ` is rotor inertia.

The screw and reducer may see opposite power directions during a ramp. A return
stroke alone does not imply regeneration. For both torque series, use the largest
absolute value for peak and `√(Σ Tⱼ² Δtⱼ / T)` for cycle RMS. The envelope assumes
constant available torque through the stated speed limit and permits the indicated
peak for the entire ramp. The motor matching ratio is
`[Jᵢₙ + (Jₛ + m r²)/i²] / Jᵣ`. This ideal reflected inertia is used only for matching.
The phase equations already include mass and shaft acceleration.

## Shaft, supports and life

The fixed-end pair takes all axial thrust in either direction. The other support
provides radial restraint and axial float. Assume an axially compliant, torsionally
rigid direct coupling at the drive end. Confirm floating-end speed, radial capacity,
expansion and coupling travel separately. The support model uses simple supports for
bending and a pinned column over the whole span for buckling.

Use `E = 210 GPa`, root diameter `d`, area `A = π d²/4`, and area moment
`I = π d⁴/64`. The first simply supported uniform-beam mode has
`ω₁ = (π/L)² √(E I/(ρ A))`. Convert it to `n₁ = 30 ω₁/π` rpm. The Euler load is
`Fₑ = π² E I/L²`. Screen against `0.8 n₁` and `Fₑ/2`. Using the largest absolute
axial force covers either compression direction conservatively. These factors are
example design choices. Added masses, shaft steps, support flexibility and real
end conditions can change the limits.

For each phase, the screw sees `Pₛ = |Fⱼ|`. With fixed-unit radial reaction `Fᵣ`,
the example pair sees `Pᵦ = max(Fᵣ, x Fᵣ + y |Fⱼ|)` and
`P₀ = max(Fᵣ, x0 Fᵣ + y0 |Fⱼ|)`. Pair coefficients and ratings already describe
the whole unit. Do not combine individual bearing capacities by addition.

For screw and bearing separately, use the ball-contact exponent 3. Let `Nⱼ` be
segment distance divided by lead, always nonnegative. Then

~~~text
N     = Σ Nⱼ                                  screw turns per cycle
n_avg = 60 N / T                              mean absolute rpm
P_eq  = (Σ Pⱼ³ Nⱼ / N)^(1/3)                  equivalent dynamic load in N
L10_h = 10⁶ (C / P_eq)³ / (60 n_avg)          basic rating life in cycle hours
~~~

Dwell adds elapsed time and no rolling turns. It contributes to the time average
of torque and is excluded from the turn average of load. This elementary L10 model
assumes applicable basic ratings and 90% survival for each element separately.
It excludes system reliability, contamination, lubrication, preload, shock,
short-stroke recirculation limits, fretting during dwell and maintenance intervals.

## Decision rule

| Checks | Required condition |
|---|---|
| 3 interfaces | Shaft equals reducer input bore, drive tip equals output bore, fixed journal equals bearing bore |
| 4 motor checks | Peak rpm, absolute peak torque, RMS torque and inertia ratio within their ratings |
| 6 screw checks | Peak rpm within catalog and 80% critical limits, nominal D in mm times rpm within DN, largest thrust within half Euler and half static rating, L10 at least the requested life |
| 3 fixed unit checks | Peak screw rpm within speed limit, maximum P₀ within half static rating, L10 at least the requested life |
| 3 reducer checks | Motor rpm within input speed limit, output peak and RMS within peak and continuous ratings |

Numeric utilization is demand divided by capacity. For life it is required hours
divided by predicted hours. Margin in percent is `100 (1 − utilization)`. Equality
checks have no numeric margin. All comparisons include the exact limit and use
unrounded computed values. Even incompatible tuples retain the full hypothetical
calculations and all failed keys. A single failed check excludes the tuple.

Feasible rows come first. Within each class, sort by total cost points, largest
numeric utilization, then motor, screw, bearing and reducer IDs in ascending
case-sensitive order. Only a feasible first row can be recommended. Cost points
are illustrative and do not measure closeness to feasibility.

For the supplied duty, the cycle takes 11/3 s. The screw travels 700 mm per cycle.
The first passing row, M-B / S-2010 / B-12 / R-2, has 70 screw turns, 1500 rpm
peak screw speed and 3000 rpm peak motor speed. Forward acceleration gives
`45 × 3 + 320 = 455 N` and approximately 0.99056 N·m reducer output torque.
At 1.3 N·m peak capacity this leaves about 23.80% margin. Return deceleration
has negative velocity and positive axial force `45 × 3 − 90 = 45 N`, so the screw
is backdriven. Two of 81 tuples pass. Setting only `stroke_mm` to 15 gives a
triangular profile. Setting only `mass_kg` to 1500 yields no feasible tuple.

Before using a design, obtain actual speed–torque curves, overload duration,
drive and braking limits, thermal behavior, gearbox duty and service factors,
radial and axial reactions, alignment and fits, shoulder and coupling geometry,
support stiffness, accuracy, backlash and assembly clearances. The three diameter
checks alone cannot establish mechanical interchangeability.
