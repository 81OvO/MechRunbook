# MechRunbook

[中文](README.md) · [Try it offline](#try-it-offline) · [Agent Skill](.agents/skills/mechrunbook/SKILL.md) · [Guide in Chinese](GUIDE.md) · [MPL-2.0](LICENSE)

**Mechanical design checks for AI agents and engineers.** Give MechRunbook a path, dimensions and operating limits. See which linkages can follow the path and where the others fall short. Your agent chooses the checks and decides what to revise. The Python API and JSON CLI return the numbers behind each result.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/demo/fivebar.svg">
  <img alt="Five-bar linkage G001 traces a closed path in 3.6 seconds. The plot tracks both crank angles. Four of eight candidates match. Hardware is unverified." src="docs/demo/fivebar-motion.svg" width="100%">
</picture>

**Can a linkage miss by just 21.74 µm?** G001, shown above, passes the screen. On G003 the right links reach 92 mm at full extension. The second target is 92.02174 mm away. That small gap rules it out. [Input](examples/synthesis/fivebar.json) · [Still image](docs/demo/fivebar.svg) · [Reproduce the result](#ask-an-agent-to-check-the-five-bar)

## Try it offline

Use **Python 3.12**. The first two comparisons require no CAD or third-party packages. If you extracted a [source archive](https://github.com/81OvO/MechRunbook/releases), run just the third line in the directory containing `mechrunbook/` and `examples/`. With Git, run all three lines.

~~~sh
git clone https://github.com/81OvO/MechRunbook.git
cd MechRunbook
python -B -m mechrunbook compare examples/compare-pass.json
~~~

The [first sample](examples/compare-pass.json) lands exactly on the 5 µm tolerance. Try a measurement outside the limit.

~~~sh
python -B -m mechrunbook compare examples/compare.json
~~~

| Input | Worst `actual` | `limit` | `status` | Exit |
| --- | ---: | ---: | --- | ---: |
| [compare-pass.json](examples/compare-pass.json) | 0.005 mm | 0.005 mm | PASS | 0 |
| [compare.json](examples/compare.json) | 0.020 mm | 0.005 mm | FAIL | 1 |

Both peak at the second observation (`worst_index = 1`). The tool converts the reference from cm to mm. Check that the quantity, datum, sampling times and order agree.

## Ask an agent to check the five-bar

Open the full checkout in your agent and point it to [SKILL.md](.agents/skills/mechrunbook/SKILL.md). The skill folder alone lacks the solver and examples. Try this request.

> Work offline. Screen the eight geometries in the five-bar example. Where does G003 fail? Check it by hand using the link lengths. Show the selected design, the command and what still needs verification.

~~~sh
python -B -m mechrunbook synthesis fivebar examples/synthesis/fivebar.json
~~~

- **Check G003 by hand.** The right pivot is at (100, 0) mm. The first segment ends at (38, 68) mm. The distance √(62² + 68²) ≈ 92.0217366 mm exceeds 32 + 60 mm. Find `unreachable` and the location under `candidates`.
- **Inspect G001.** Both sides use a 32 mm crank and an 80 mm rod. Four designs appear in `technical_matches`. The solver returns G001 in `selected`. The plot tracks both cranks across 49 frames of this synthetic example. [Method and worked example](examples/synthesis/README.md) · [Figure source](docs/demo/render.py)
- **Read the exit code.** `screening_status = PASS` covers the stated screen. Inputs include assumptions. Collision, dynamic loads, strength, manufacturing, safety and hardware remain unchecked. Expect overall `status = UNVERIFIED` and exit code `3`. No CAD session starts.

Run `python -B docs/demo/render.py` at the project root to regenerate both SVGs with the included solver, input and rendering script.

## Explore by task

[Command examples](#give-an-agent-one-question) · [Validation scope](#validation-scope) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

| Engineering question | Start here |
| --- | --- |
| How do feature dependencies and datums affect a revised part? | [Parametric part features](examples/featuretree/README.md) · featuretree tools |
| Which dimensions conflict and how many degrees of freedom remain? | [Sketch constraints and dimensions](examples/sketchsolve/README.md) · sketchsolve tools |
| Can I check derived bodies, sweep paths and section transitions? | [Multiple bodies and section geometry](examples/shapeops/README.md) · shapeops tools |
| How can I inspect gear hand, shaft shoulders and seats? | [Gears and shaft components](examples/driveparts/README.md) · driveparts tools |
| What changes in the housing and bearing seats after a layout revision? | [Two-stage helical gearing and housing](examples/gearbox/README.md) · gearbox tools |
| How does a bend or frame edit affect the flat pattern and cut lengths? | [Sheet development and frames](examples/fabrication/README.md) · fabrication tools |
| How can I edit an imported solid and check unaffected geometry? | [Imported solids and revisions](examples/remodel/README.md) · remodel tools |
| Which instances, interfaces and clearance checks change with a configuration? | [Assembly hierarchy and configurations](examples/assemblies/README.md) · assemblies tools |
| Do sections, dimensions and callouts refer to this revision? | [Drawing checks against solid geometry](examples/shopprints/README.md) · shopprints tools |
| How do I verify the geometry and expected changes of a machine assembly? | [Machine geometry and revision audit](examples/modelcheck/README.md) · modelcheck tools |
| Will the fasteners still engage after an edit? | [Bolted fixture and drawing review](examples/seat/README.md) · seat build and audit |
| Where does the joint lift or slip under preload? | [Three-dimensional contact and fatigue](examples/connection/README.md) · connection solve |
| Can concurrent stations transfer a part and brake in time? | [Four-station motion and drives](examples/transferline/README.md) · transferline run |
| Does a plate edit agree with the drawing, stroke and loading? | [Bridge study](examples/bridge/README.md) · [Controlled native issue](examples/sw/bridge/README.md) |
| Will the gripper clear both posts and stop in time? | [Transfer and testing](examples/pressline/README.md) · pressline run INPUT |
| Does the joint need tensile restraint? | [Three-body finite elements](examples/bolster/README.md) · bolster solve INPUT |
| How do station timing, quarantine and routing interact? | [cell](examples/cell/README.md) · cell run INPUT --out NEW |
| Which substitutions fit and what does the quote cover? | [supply](examples/supply/README.md) · supply review INPUT |
| Can tools and gauges reach the work? Is there service access? | [process](examples/process/README.md) · process review INPUT --out NEW |
| Are sections and dimensions tied to the same geometry? | [sheets](examples/sheets/README.md) · sheets build INPUT --out NEW |
| Do mates and stops survive a part change? | [rotary](examples/rotary/README.md) · rotary review INPUT |
| Can moving solids collide between samples? How can a tool approach? | [Solid clearance and access](examples/contact/README.md) · contact review INPUT |
| How can I compute solid stresses, modes or fatigue? | [3D finite elements](examples/fem3d/README.md) · [Structural evidence review](examples/structural/README.md) |
| What effort does each axis need and what reaches the supports? | [Multibody dynamics and drive sizing](examples/multibody/README.md) · `multibody solve INPUT` with NumPy |
| Can the mechanism follow one branch through the target poses? | [Spatial kinematics](examples/spatial/README.md) · `spatial solve INPUT` with NumPy |
| Which checks change when a dimension changes? | [Revise a design](#diagnose-a-failure-and-revise-linked-parts) · [Tolerance stacks](#review-turned-parts-and-worst-case-stacks) |
| Can the motor and gearbox meet the same duty point? | [Component selection](#match-six-component-classes-to-a-duty-point) · [Fault response](#multi-axis-process-and-fault-review) |
| How can I check deflection and clearance? | [Beam FEA](examples/fea/README.md) · [Five-bar dynamics](#five-bar-dynamics-continuous-clearance-and-probe-fea) |
| How do I translate motion goals into mates? | [Plan offline](#infer-mates-from-motion-targets) · [SOLIDWORKS](examples/sw/live/README.md) · [Adams](examples/adams/README.md) |

Use [reopen](examples/reopen/README.md) for package, relocation and host exit checks, [articulation](examples/articulation/README.md) for spatial motion and bidirectional stops, [sweep](examples/sweep/README.md) for domains, loaded paths and installation order, and [structural](examples/structural/README.md) for loads, local stress, fatigue, modal evidence and stale revisions.

**v0.68.0 pre-release** · Some geometry features use optional OCP. Native integrations require separate licenses and isolated sessions. SOLIDWORKS has failed on shutdown. Read the [validation scope](#validation-scope) first. Calculations do not authorize production or certify safety.

Use [integrated reviews](examples/machine/integrated.md) to see how an edit affects the assembly, drawings and four evidence checks. Inspect invalidated results and replay the revised design.

## Give an agent one question

> Using the slider-crank example, calculate the slider displacement at 90° offline. Show the command, units and limits of the result.

~~~sh
python -B -m mechrunbook sw linkage-pose examples/sw/linkage/slider.json --phase 90
~~~

The [example geometry](examples/sw/linkage/slider.json) gives **28.1754 mm**. The JSON reports `SOLVED`, with both `cad_started` and `motion_verified` set to `false`.

| Goal | Command after `python -B -m mechrunbook` |
| --- | --- |
| Discover tools | `tools`, `sw tools`, `adams tools` |
| Solve and retain curves | `solve examples/solve.json --out work/solution` |
| Try tighter limits on that solution | `check work/solution/solved.json --limits examples/narrow.json --out work/check` |
| Turn the saved decision into a report | `report work/check/checked.json --out work/report` |
| Compose a [crossed-axis dual cam drive](examples/sw/mates/radial_train/README.md) | `sw mate-compose examples/sw/mates/radial_train/discover.json --plan examples/sw/mates/radial_train/plan.json --intent examples/sw/mates/radial_train/intent.json --out work/radial` |
| Sample synchronized shaft and slide motion | `sw mate-train-cycle work/radial/request.json --mate Follower1 --intent examples/sw/mates/radial_train/intent.json --out work/forward` |
| Compose a [two-stage cam train](examples/sw/mates/cam_train/README.md) | `sw mate-compose examples/sw/mates/cam_train/discover.json --plan examples/sw/mates/cam_train/plan.json --intent examples/sw/mates/cam_train/intent.json --out work/design` |
| Compute one ideal cam cycle | `sw mate-cam-cycle work/design/request.json --intent examples/sw/mates/cam_train/intent.json --mate Follower --out work/cycle` |
| Compose a [two-rack transmission](examples/sw/mates/transmission/README.md) | `sw mate-compose examples/sw/mates/transmission/discover.json --plan examples/sw/mates/transmission/plan.json --intent examples/sw/mates/transmission/intent.json` |
| Inspect [assembly constraints](examples/sw/mates/README.md) offline | `sw mate-list examples/sw/mates/rocker.json` |
| Check [transmission intent](examples/sw/mates/diagnostics/README.md) | `sw mate-diagnose examples/sw/mates/gear.json --intent examples/sw/mates/diagnostics/gear.json` |
| Generate [Adams input files](examples/adams/README.md) offline | `adams build examples/adams/slider.json --out work/model` |

For a self-contained batch example, run the following command from the repository root. Always choose a fresh output directory.

~~~sh
python -B -m mechrunbook run examples/batch.json --out work/demo
~~~

Open `work/demo/report.html`. Two of the four synthetic cases intentionally exceed their limits. Expect two passes, two failures and exit code 1. Code 2 indicates a tool or input error. Code 3 means verification is incomplete.

## Infer mates from motion targets

The arm drives a dial in the opposite direction at 1.5 times its speed. Moving the slide must leave the dial stationary. Start with geometry, initial poses and independent motion targets. No joint list is needed for this example.

~~~sh
python -B -m mechrunbook sw mate-plan examples/sw/mates/independent_axes/discover.json --intent examples/sw/mates/independent_axes/intent.json --out work/two-inputs
python -B -m mechrunbook sw mate-autofix examples/sw/mates/independent_axes/damaged.json --intent examples/sw/mates/independent_axes/intent.json --out work/two-fixed
python -B -m mechrunbook sw mate-diagnose work/two-fixed/request.json --intent examples/sw/mates/independent_axes/intent.json
~~~

The first command plans eight mates across four occurrences. The second starts from a separate damaged draft, adds a slide guide plane and corrects the gear mate. Expect `OK` on the final check and dial gains of `[-1.5, 0]` under `responses`.

[Two independent inputs](examples/sw/mates/independent_axes/README.md) · [Planning and repair](examples/sw/mates/planner/README.md) · [Native readback review](examples/sw/mates/readback/README.md)

The planner checks instantaneous motion at one pose. Specify cam, worm and rack connections explicitly with `sw mate-compose`. Review ambiguous geometry or unsupported connections using explicit rules. Use `sw mate-readback` to compare archived native records and optional measured poses. The original audit and any shutdown error stay visible.

## Prepare a four-bar assembly offline

Three occurrences share one long-bar file. Inspect the base and crank, then use the joint rules and independent motion targets to prepare all seven mates.

~~~sh
python -B -m mechrunbook sw mate-scan examples/sw/mates/joints/rocker-discover.json --between Base Crank
python -B -m mechrunbook sw mate-build examples/sw/mates/joints/rocker-discover.json --rules examples/sw/mates/joints/rocker-rules.json --intent examples/sw/mates/joints/rocker-intent.json --out work/rocker-demo
~~~

Expect four occurrences, seven mates and one instantaneous degree of freedom. Inspect `work/rocker-demo/report.json` and `work/rocker-demo/job/job.json`. Use a new directory for every run. `PREPARED` describes an offline job. Native creation and motion require separate verification.

Use `sw mate-repair` for a targeted correction and `sw mate-from-receipt` to bind a trusted catalog to the saved files. [Joint examples](examples/sw/mates/joints/README.md) include gear direction, slide guidance and repeated occurrences. Supply the initial poses, connections and motion targets. Ambiguous geometry stops the operation.

## Inspect and edit an existing assembly

[`sw live`](examples/sw/live/README.md) connects to a dedicated C# add-in over a local named pipe. Query the active part or assembly, check face selections by occurrence, or inspect a flat assembly in an isolated copy. Edits can replace a part, remove mates and add native mates in order. The saved assembly uses native SOLIDWORKS features. The add-in is an authoring tool.

Start with `python -B -m mechrunbook sw tools` and the [offline Windows build and IPC test](native/addin/IPC.md). Real use requires a separately authorized, exclusive session. Use `sw live-compare` to review matched add-in and external COM runs offline. Run `inspect` again to refresh face keys after upgrading. Test builds on 2023 SP5 exercised native mate edits, same-geometry replacement and paired timing. A separate session without the add-in used the native drag API to move a four-bar assembly, save it and reopen it. **SOLIDWORKS can still fail during shutdown.** Manual dragging, replacement with different geometry, general speedups and 2024 SP4 remain unverified.

## Connect Adams Controls to Simulink

The [AEI adapter and synthetic example](examples/adams/controls/README.md) use a Level-2 MATLAB S-Function. Run `adams controls-check MODEL.adm CONFIG.json` to check names, IDs and port order. Supply the PINPUT list ID declared by the model. Add `--msg RUN.msg` after a run to catch solver errors even if MATLAB exited successfully.

Explicit selection of the correct input list cleared a PINPUT/0 error in a separate Adams 2020 and MATLAB R2024b case. The cart example with optional input transition refinement was tested on Adams 2024.1.1 and MATLAB R2026b. Rebuild the adapter and supply 200 as the fourth argument to run_cart_axis to enable it. The three-argument form keeps the original exchange. Live use requires compatible, licensed software. Vendor components are excluded.

## Design a two-input five-bar and gear drives from a planar path

Specify waypoints, stroke times, available dimensions and motor limits. Screen link lengths, elbow configurations and independent drives together. Inspect forward closure, singularity margins along the path, motor travel and the reasons for rejecting alternatives.

~~~sh
python -B -m mechrunbook synthesis fivebar examples/synthesis/fivebar.json
~~~

Four of eight geometries pass the [numerical example](examples/synthesis/README.md). Assumed inputs give UNVERIFIED and exit code 3. Check collisions, dynamic loads and manufacturability separately.

## Five-bar dynamics, continuous clearance and probe FEA

Recompute acceleration, inertia and drive torques from a fixed geometry and timed path. Evaluate the mechanism at the impact peak. Apply a full-cycle load envelope to a tapered probe. Check the tip and each link continuously against fixed circular obstacles.

~~~sh
python -B -m mechrunbook dynamics fivebar examples/dynamics/fivebar.json
~~~

The [example](examples/dynamics/README.md) uses assumed inputs and returns UNVERIFIED with exit code 3. Distinguish sampled peaks, continuous bounds and unresolved intervals. The beam analysis is static and the impact pulse is prescribed.

## Diagnose a failure and revise linked parts

Trace a failed check through a machine graph while holding the acceptance criteria fixed. Test isolated and joint changes, identify new failures and compare minimal repair sets. Recompute every branch. With optional OCP, regenerate both designs and replay assemblies, parts, sheets and bills of materials against a pinned manifest.

~~~sh
python -B -m mechrunbook diagnose search examples/diagnose/study.json
~~~

The [sliding block example](examples/diagnose/README.md) retains failure evidence and resolves a modeled reach deficit. It returns UNVERIFIED with exit code 3. Physical cause and safety require further checks.

## Generate and optimize design alternatives

From a functional brief the external agent proposes principles, structures and adjustable dimensions. The tool generates combinations for each family and checks common performance, safety and manufacturing limits across cases. Compare worst-case performance, complexity and neighboring dimensions. Rejected alternatives remain available for review.

~~~sh
python -B -m mechrunbook concept explore examples/concept/course.json
python -B -m mechrunbook concept explore examples/concept/engineering.json
~~~

[Both examples](examples/concept/README.md) return UNVERIFIED with exit code 3. Course mode selects for simplicity without using prices. The engineering example has no offers and provides a technical reference only. Review equations, sources and physical performance separately.

## Review turned parts and worst-case stacks

Check diameter clearances, signed axial stacks and tool and gauge access against one definition of each stepped shaft or through sleeve. With OCP, build STEP geometry, section drawings and an inspection plan. Verify with the original digest. Capability inputs require shop confirmation. Review does not authorize production.

~~~sh
python -B -m mechrunbook turning tools
python -B -m mechrunbook turning build examples/turning/pair.json --out turned
~~~

[Inputs, example and verification](examples/turning/README.md)

## Match six component classes to a duty point

Check motors, gearheads, bearings, guides, cylinders and fasteners together. Compare mounting limits, derated loads, life and substitutions. Review each source before using the BOM. Missing safety or manufacturing evidence limits engineering results to a technical reference. Course mode excludes pricing.

~~~sh
python -B -m mechrunbook catalog tools
python -B -m mechrunbook catalog review examples/catalog/cell.json
~~~

[Inputs, example and verification](examples/catalog/README.md)

## Compliant contact and cyclic life

Integrate guided motion with friction, contact compression and rebound. Check the energy balance and step refinement. Assess damage per load cycle within the supplied material model. Check assumptions against measurements.

~~~sh
python -B -m mechrunbook impact tools
python -B -m mechrunbook impact solve examples/impact/stop.json
~~~

[Inputs, example and verification](examples/impact/README.md)

## Multi-axis process and fault review

Replay axis motion, process dependencies and shared resource demand. Examine coast distance, isolation, stored energy, service and manual reset under injected faults. The model cannot certify machine safety.

~~~sh
python -B -m mechrunbook cycle tools
python -B -m mechrunbook cycle run examples/cycle/line.json
~~~

[Inputs, example and verification](examples/cycle/README.md)

## Review a modular machine

Individual ports can meet demand while their shared supply is overloaded. Recheck interface alignment, combined loads, task order, resource conflicts, cycle time and withdrawal paths for each proposed replacement.

~~~sh
python -B -m mechrunbook system review examples/system/review.json
~~~

The [three-module example](examples/system/README.md) has 10 W of spare capacity. Adding 20 W to the first load causes overload. The original model passes its checks and returns UNVERIFIED with exit code 3. Field performance and isolation remain open.

## Native assembly, drawing and bill of materials review

Compare file hashes, component references, parameter changes and restoration, mates and mobility across two records. Check motion in both directions and retention of a displaced pose after relocation. Reconcile the parts list by occurrence, including repeated components.

~~~sh
python -B -m mechrunbook delivery check examples/delivery/check.json
~~~

The synthetic [offline example](examples/delivery/README.md) returns UNVERIFIED and exit code 3. Native modeling, programmatic viewport drags and linked drawing checks require a controlled environment. See the [five-bar example](examples/sw/fivebar/README.md). Verify manual operation and manufacturability separately.

## Bearing fits, machining and service access

Recompute the bearing selection, then check limiting fits, shoulders, fillets and the axial stack. Compare machining capability and roughness with each drawing requirement. Check installation and service envelopes separately.

~~~sh
python -B -m mechrunbook manufacture fit examples/manufacture/fit.json
~~~

Review nominal and worst cases, tolerance evidence, tooling, press loads, residual internal clearance and site obstructions. [Example and assumptions](examples/manufacture/fit.md)

## Selecting and substituting deep groove ball bearings

Recompute bearing loads from the rotating shaft duties. Review each candidate against life, static load, grease speed, mounting geometry and protection requirements. Trace accepted and rejected alternatives to their sources.

~~~sh
python -B -m mechrunbook verification bearings examples/verification/bearings.json
~~~

Check technical suitability before offers and supply in engineering mode. Course mode favors simplicity among feasible designs and excludes prices. Review missing catalog and upstream evidence. [Example and assumptions](examples/verification/bearings.md)

## Offset shaft loads and support checks

Trace each support reaction from a simply supported rotating shaft to a post. Check bending, transverse shear, peak deflection, fully reversed bending fatigue, compression and elastic buckling for each alternative load case.

~~~sh
python -B -m mechrunbook verification span examples/verification/span.json
~~~

The example uses assumptions and returns UNVERIFIED with exit code 3. Check the sources, cycle count and model limits before using the numerical screen. [Example and assumptions](examples/verification/span.md)

## From engineering calculations to a checked assembly

Use [design](examples/design/README.md) to bind calculations and selections to a driven assembly. Build part STEP files, review sheets and a BOM from the same geometry. Rebuild the package from its root request, retaining original failures.

~~~sh
python -B -m mechrunbook design tools
python -B -m mechrunbook design run examples/design/review.json --out review
python -B -m mechrunbook design verify review
~~~

## Check motion and installation order

Connect parametric solids with [assembly](examples/assembly/README.md). Solve joint relations and degrees of freedom, plan insertion order and inspect sampled gaps, contacts and volumetric interference. Keep editable drives, the first STEP pose and a quantity roll-up.

~~~sh
python -B -m mechrunbook assembly tools
python -B -m mechrunbook assembly run examples/assembly/drive.json --out motion
python -B -m mechrunbook assembly verify motion
~~~

## From a sketch to a review sheet

Define a local plane, a closed profile with lines or circular arcs, and dimensions in [a solid recipe](docs/solid.md). Combine features, change a parameter and rebuild in a fresh folder. Inspect the STEP solid and generate [projected views](examples/drawing/README.md). To draw the same revision, copy the entire recipe into the drawing request’s `solid` field. The two commands below use separate examples.

The optional geometry tools use Open CASCADE via OCP. Tested with CPython 3.12 and `cadquery-ocp-novtk==8.0.1.1.0`. For the isolated PowerShell launcher, set `MECHRUNBOOK_OCP` to the absolute trusted directory containing the OCP package. Other tools do not need it.

~~~sh
python -B -m mechrunbook solid tools
python -B -m mechrunbook solid build examples/solid/profile.json --out part
python -B -m mechrunbook solid verify part
python -B -m mechrunbook drawing render examples/drawing/part.json --out sheet
python -B -m mechrunbook drawing verify sheet
~~~

## Link engineering sources to calculations

Use [local source cards](examples/knowledge/README.md) for permitted catalog data, editions, handbook values and project evidence. Pin scope, edition, unit and purpose before binding values to a calculation. [Reuse a method](examples/knowledge/experience.md) by supplying the new project’s dimensions and allowances.

~~~sh
python -B -m mechrunbook knowledge tools
python -B -m mechrunbook knowledge search examples/knowledge/search.json --library examples/knowledge
python -B -m mechrunbook knowledge run examples/knowledge/run.json --library examples/knowledge --out study
python -B -m mechrunbook knowledge verify study --library examples/knowledge
python -B -m mechrunbook knowledge experience examples/knowledge/experience.json
~~~

The engineer or external agent reads the source and decides applicability. This local workflow needs no model service and does not fetch URLs. A matching digest checks file identity. It cannot establish provenance, current standard status or compliance. Examples use synthetic data.

## Trace a load change through the drive selection

Use [machine](examples/machine/graph.md) to link parameters, calculations, candidates, [nested assemblies](examples/machine/scene.md) and limits. The engineer or external agent supplies the design and decides what to change. The tools evaluate dependencies and report failed checks with replayable evidence. No model key is required.

~~~sh
python -B -m mechrunbook machine tools
python -B -m mechrunbook machine run examples/machine/graph.json --out first
python -B -m mechrunbook machine verify first
~~~

Use `--previous first` to verify the prior run and compare changes to adjustable inputs. Start a separate baseline for changes to limits or the model. The 3D files and sampled frames support review only. They do not establish continuous clearance, actual load capacity or production safety.

## Check the clearance at both travel limits

The [axial stop check](examples/verification/clearance.md) accepts tolerance loss, relative deflection, braking overshoot and required clearance at each end. At the original ±65 mm limits, the first example has 6 mm nominal clearance at the lower end and contact at the upper end. Noncontact fails with `FAIL` and exit code 1. Unknown losses stay unset. The second example uses separate synthetic inputs and returns `PASS`.

~~~sh
python -B -m mechrunbook verification clearance examples/verification/clearance-missing.json
python -B -m mechrunbook verification clearance examples/verification/clearance.json
~~~

The [native assembly example](examples/sw/axis/POSITION.md) edits lead, exercises automated bidirectional viewport motion, saves away from zero and reopens in another directory. Use [strict geometry and mate readbacks](examples/sw/axis/stroke.md) directly for the clearance check. Native observations cover specific development samples. Manual dragging is unverified. Host shutdown can still fail intermittently. Failed sessions cannot receive strict receipts.

Use `python -B -m mechrunbook verification tools` to find the [shaft, fatigue and swept disk checks](examples/verification/README.md). Run `python -B -S examples/verification/batch.py` for 164 shaft and motion cases including expected rejections. For design review only.

## Autonomous mechanical design agent

[Start from a cantilever brief](examples/agent/README.md). The agent converts unit-bearing clauses, ranks supplied flat bars and runs the beam finite element solver. A failed check triggers another screen using the violated criteria. The example corrects 20 × 12 to 24 × 12 mm while keeping the 1.5 mm deflection and 85 MPa bending stress limits.

~~~sh
python -B -m mechrunbook agent run examples/agent/brief.json --out review
python -B -m mechrunbook agent verify review
~~~

Open `review/report.html` and each attempt in `studies/`. Engineering includes material and process costs. Coursework excludes pricing and chooses the fewest operations that meet the requirements. Only verified designs receive a STEP solid, detail sheet and BOM. Missing data, exhausted stock and a spent attempt budget are distinct stops. This deterministic offline agent accepts structured fields or controlled bilingual clauses for uniform solid steel cantilevers. Review only.

## Drawing and fabrication automation

A single [twin-rib fixture](examples/manufacture/README.md) drives two detail drawings, an assembly drawing, BOM, weld schedule and inspection limits. Follow item 2 to two identical ribs. Finished base length is 239.9 to 240.2 mm. Underside Ra is at most 1.6 μm. Four fillet runs total 320 mm.

~~~sh
python -B -m mechrunbook manufacture build examples/manufacture/welded.json --out twin
python -B -m mechrunbook manufacture verify twin
~~~

Open `twin/assembly.svg`. Regenerate in a new directory after changes. `manufacture inspect twin MEASUREMENTS` checks length and Ra readings against a specific manifest. An [optional SOLIDWORKS fixture](examples/sw/manufacture/README.md) reopens native dimensions, bilateral tolerance, BOM and balloons for MR-240 revision A, exports PDFs and supports cross-checks against derived drawings. Roughness and weld requirements are native sheet notes with graphical symbols in the SVG set. For review only. General tolerances and welding procedures remain open.

## Multi-objective section design

[Compare two uses of the same cantilever](examples/optimize/README.md). Engineering studies include itemized costs with illustrative rates. Coursework studies prioritize the simplest feasible construction and never use prices, even to break ties.

~~~sh
python -B -m mechrunbook optimize tools
python -B -m mechrunbook optimize solve examples/optimize/engineering.json --out beam-engineering
python -B -m mechrunbook optimize solve examples/optimize/course.json --out beam-course
python -B -m mechrunbook optimize verify beam-engineering
python -B -m mechrunbook optimize verify beam-course
~~~

Open each `report.html` to compare dimensions, mass and stiffness, explore the Pareto set and inspect rejected sections. Results apply only to the supplied discrete candidates. See [method and assumptions](examples/optimize/METHOD.md).

## Automated finite element analysis

The separate [SOLIDWORKS Simulation benchmark](examples/sw/simulation/README.md) uses solid tetrahedra on the same part. It requires a licensed Windows installation and an isolated desktop. Review the unresolved shutdown risk before any live run.

[Analyse a rectangular cantilever](examples/fea/README.md) for bending stress, displacement, free vibration and linear buckling. Open `beam-study/report.html` for nodal curves, mode shapes and mesh refinement checks. This independent beam solver uses only the Python standard library. See [method and limitations](examples/fea/METHOD.md).

~~~sh
python -m mechrunbook fea solve examples/fea/cantilever.json --out beam-study
python -m mechrunbook fea verify beam-study
~~~

## Engineering calculations and component selection

[Screen a horizontal axis](examples/sizing/README.md) using a synthetic catalog. Check motor, screw, bearing and reducer combinations against a reciprocating duty cycle. Inspect signed torque, RMS demand, inertia, speed, stability, service life, margins and rejection reasons. Open study/report.html for the interactive study. JSON and CSV exports support independent analysis. [Method and assumptions](examples/sizing/METHOD.md).

~~~sh
python -m mechrunbook sizing select examples/sizing/axis.json --out study
python -m mechrunbook sizing verify study
~~~

## Parametric form features

[Plan ten dimensions](examples/sw/forms/README.md) for a round sweep, a swept thread cut, a three-section asymmetric solid and an open lofted surface. Run the planner without CAD. The optional controlled workflow builds, edits, restores and reopens native parts and checks a linked drawing after relocation. The round-root thread is a custom demonstration.

```sh
python examples/sw/forms/package.py plan examples/sw/forms/nominal.json
```

## Flexible subassemblies and planar five-bar linkage

The [five-bar example](examples/sw/fivebar/README.md) closes a loop at the parent level using two cranks in a child assembly. Compute intersections and singular cases offline or compare rigid and flexible native assemblies, bidirectional motion and closure after relocation.

## Drive replacement and mate migration

[Extract the interface from a STEP solid](examples/sw/retrofit/FIT.md) using optional Open CASCADE bindings. [Edit an isolated copy of the screw axis](examples/sw/retrofit/README.md), exercise rollback, check retained and rebuilt mates, update the original drawings, and inspect travel and reflected inertia after relocation. Supply your own licensed parts and software.

## Servo screw axis

- [Build or check a native axis](examples/sw/axis/README.md) with a rotating spindle, nonrotating nut, table, two rails, travel limits, native drawings and an editable lead. Each operation has its own entry point.
- [Build the reduced plant and verify co-simulation](examples/adams/axis/README.md) from the reopened mechanism. Compare closed-loop and disabled control at two sample intervals.
- Use a supervised, isolated installation. Strict runs retain shutdown failures. The separate functional audit can qualify a documented late exit warning. Simplified geometry and reference drawings require engineering review before manufacturing.

## Earlier examples in v0.16.0

- [Index and check a nested delivery](examples/sw/package/README.md) against a declared assembly graph, file sizes and hashes. CAD editing retains its existing flat-assembly guard.
- [Build a controlled native example](examples/sw/advanced/README.md) or [plan a signed lead screw](examples/sw/motion/plan.md) for offline pose checks. The native example and offline plan have separate inputs.
- [Vary the bearing carrier dimensions](examples/sw/carrier/README.md) for an offline reference drawing. The native multi-feature part and associated drawing use fixed example dimensions.
- [Test motor feedback and disturbance recovery](examples/adams/servo/README.md) in Adams Controls and Simulink. Software co-simulation only.

The earlier version also added optional input transition refinement to the [AEI cart example](examples/adams/controls/README.md). Programmatic viewport drags verified counter-rotation at half speed and a 1 mm/rev screw mate in the synthetic models. Manual dragging, relocation to another machine and other leads need separate checks. Drawings are for reference only.

## Audit a blind study and its deliveries

Freeze general tools, runtime and evaluation rules before an independent draw. Record the entire sample set. Check roles, chronology, history, coverage and calculations against a separately retained digest. Optional OCP supports rebuilding designs and checking file evidence.

~~~sh
python -B -m mechrunbook blind tools
python -B -m mechrunbook blind pin examples/blind/header.json
~~~

The [protocol examples](examples/blind/README.md) use synthetic identifiers and placeholders. Actual novelty, differences in principle and engineering deliverables need independent review.

## Frozen records and first-attempt scoring

Reconcile rules, environment and tool digests with the draw, evidence, attempts and missing work. Separate fresh external briefs from public historical tasks, proxy cases and synthetic tests. Consistent records cannot establish independence or physical success.

~~~sh
python -B -m mechrunbook exam tools
python -B -m mechrunbook exam audit examples/exam/record.json
~~~

[Inputs, example and verification](examples/exam/README.md)

## Validation scope

The offline suite passed on Python 3.12. Two Adams 2024.1.1 runs were cross-checked at 722 sample points in total.

We recommend SOLIDWORKS 2023 SP5 and 2024 SP4. You can try other releases. Run `python -B -m mechrunbook sw probe` to inspect installed versions. Use [Test-SwBuild.ps1](native/Test-SwBuild.ps1) with -App and a fresh -Out directory to compile all five targets and run offline checks without starting CAD. This build was compiled against the 2023 SP5 interop library. Compilation and operation on a 2024 SP4 installation remain unverified.

The crossed-axis example uses a 1-start worm and a 30-tooth wheel represented by smooth envelopes and a native gear mate. Two instances of one generated radial cam drive guided rollers 90 degrees apart. The offline model predicts approximately 6 mm of stroke per slide. Each track must have a single outer spline face. The example does not model tooth loads, efficiency or self-locking.

The two-stage reducer turns the eccentric disk once per six input turns. The translating follower travels 8.107 mm between extremes. The example locks the roller to its pin. The cycle assumes maintained external contact between two circular rims and a straight guide. A separate 143-instance gear train passed offline checks. Client behavior, persistence and interference remain unverified.

The two-rack example has six occurrences and twelve mates. The expected displacement gain is +2.5. Check signed travel and shaft rotation independently of the reversal flag.

**Field observations and limitations.** A separate test build on 2023 SP5 used automated viewport input after saving, relocating and reopening the models. It showed both cam-driven slides moving, both racks travelling in the same direction at different speeds and full crank turns in each direction. Replacing one seat in a managed four-bar copy preserved the other mates. The test build used its own readback handling. Ratio order, reversal flags and cam alignment can differ from their input values. This release retains strict native checks and can reject those readings or extended receipts. Both four-bar sessions ended in ERROR/2 during shutdown. Manual dragging, continuous clearance and safe shutdown remain unverified.

Native execution requires separately licensed software. Read the [native component guide](native/README.md) first. Earlier runs encountered shutdown and cleanup failures. Stop on abnormal exit and preserve the evidence. Never retry automatically.

Licensed under the [Mozilla Public License 2.0](LICENSE).
