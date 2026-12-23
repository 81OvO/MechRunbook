# MechRunbook

Mechanical engineering tools for AI agents and engineers. Compare measurements, solve a mechanism, check new limits against an existing solution, or generate a report. Each command can be called independently.

[中文](README.md) · [Agent instructions](.agents/skills/mechrunbook/SKILL.md) · [Detailed guide in Chinese](GUIDE.md) · [Contributing](CONTRIBUTING.md) · [MPL-2.0](LICENSE)

**0.11.0 candidate** · Python 3.12 standard library · JSON CLI and Python API · Optional Adams and SOLIDWORKS integrations

## Try it offline

[Pre-releases and checksums](https://github.com/81OvO/MechRunbook/releases) · [Changelog](CHANGELOG.md)

From an extracted source archive, run only the third line. Install Git and Python 3.12. These examples use no CAD installation or third-party Python packages.

~~~sh
git clone https://github.com/81OvO/MechRunbook.git
cd MechRunbook
python -B -m mechrunbook compare examples/compare-pass.json
~~~

The [sample](examples/compare-pass.json) compares measurements in mm against references in cm. The largest difference occurs at index 1 and equals the 5 µm limit. Expect `PASS` and exit code 0. Substitute [compare.json](examples/compare.json) to get a 0.020 mm difference, `FAIL` and exit code 1. Inputs must share a physical quantity, datum and sample order.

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

## Validation scope

The offline suite passed on Python 3.12. Two Adams 2024.1.1 runs were cross-checked at 722 sample points in total.

We recommend SOLIDWORKS 2023 SP5 and 2024 SP4. You can try other releases. Run `python -B -m mechrunbook sw probe` to inspect installed versions. Use [Test-SwBuild.ps1](native/Test-SwBuild.ps1) with -App and a fresh -Out directory to compile all five targets and run offline checks without starting CAD. This build was compiled against the 2023 SP5 interop library. Compilation and operation on a 2024 SP4 installation remain unverified.

The crossed-axis example uses a 1-start worm and a 30-tooth wheel represented by smooth envelopes and a native gear mate. Two instances of one generated radial cam drive guided rollers 90 degrees apart. The offline model predicts approximately 6 mm of stroke per slide. Each track must have a single outer spline face. Actual contact, direction, reopening and direct client dragging remain unverified.

The two-stage reducer turns the eccentric disk once per six input turns. The translating follower travels 8.107 mm between extremes. The example locks the roller to its pin. The cycle assumes maintained external contact between two circular rims and a straight guide. A separate 143-instance gear train passed offline checks. Client behavior, persistence and interference remain unverified.

The two-rack example has six instances and twelve mates. Offline checks predict 2.5 mm of output travel per 1 mm of input. Native edge selection, solver direction and persistence still require testing on the client.

A separate 0.7.0-based test build moved the four-bar mechanism through a full turn in each direction on 2023 SP5. It saved a new pose, reopened the copy and moved it again. **The session ended in ERROR/2** with heap corruption at shutdown. Manual dragging, clearance throughout the path and the other three mechanisms still need live verification.

Native execution requires separately licensed software. Read the [native component guide](native/README.md) first. Earlier runs encountered shutdown and cleanup failures. Stop on abnormal exit and preserve the evidence. Never retry automatically.

Licensed under the [Mozilla Public License 2.0](LICENSE).
