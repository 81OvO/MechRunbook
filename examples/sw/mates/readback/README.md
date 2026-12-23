# Compare native mate receipts offline

Run from the repository root with a new destination directory.

```console
python -B examples/sw/mates/readback/fixture.py readback-demo
python -B -m mechrunbook sw mate-readback readback-demo/job/job.json --results readback-demo/records --intent examples/sw/mates/diagnostics/gear.json --motion readback-demo/motion.json --raw readback-demo/observations.json
```

The fixture uses the public gear request and creates **synthetic** records. Files with model extensions contain only text for byte inventory tests. Keep them out of CAD. The command prints one JSON report and leaves the input directories intact. It does not launch a host or inspect a running application.

For this example the structured stages match the requested gear. The supplemental reading has a different `Reverse` flag. The measured shortest steps give a signed gain of −2 in the chosen reference directions. Expect `comparison=MOTION_CORROBORATED`, `status=UNVERIFIED`, and exit code 3. Omit `--motion` to see the unresolved direction flag. Omit both `--motion` and `--raw` for a structured-only comparison.

## Reading a report

Pass a prepared assembly or edit-copy `job.json`. Prefer the full session directory as `--results`. The command also recognizes its `lab` and `lab/results` subdirectories. A standalone directory with `result.json` and the stage files lacks the strict session audit. The example uses this reduced scope.

- `strict_audit` retains the existing session audit or explains why it was rejected or unavailable. `process` shows recorded exits. Missing monitoring data cannot establish successful shutdown.
- `archive` checks the declared job, assembly, inventories, warnings, mobility and hashes of package and relocated bytes. `bindings` resolves the requested occurrences and geometry against the catalog.
- `stages` contains instance and mate readings for the initial state and for assembled, saved, reopened and rebuilt states. In edit-copy mode the initial state is the original assembly. `findings` names the affected stage and entity when available.
- `comparison` summarizes agreement within that scope. `MATCH` means the compared fields agree. `EQUIVALENT` includes a scaled ratio or swapped gear operands with reciprocal terms. Reversing the terms alone or changing a direction flag needs independent signed samples. `MOTION_CORROBORATED` describes agreement of those samples with the requested gain. `UNVERIFIED` leaves open questions, `DRIFT` records changes between readings, and `MISMATCH` flags conflicting data.
- The final `status` takes account of process errors and strict audit rejection even when the compared fields agree. Exit codes are 1 for `FAIL` or `INTERFERENCE`, 2 for `ERROR` and 3 for `UNVERIFIED`. A local comparison never grants engineering release, client drag approval, or verification of the capture source.

## Optional inputs

`--intent` accepts the independent design requirements used by `mate-diagnose`. This checks the job and its initial mobility. The design record alone cannot establish observed movement.

`--motion` accepts an object with `schema` equal to 1, `job_sha256`, `assembly_sha256` and `frames`. The hashes identify the staged job bytes and the saved assembly bytes. Use 3 to 4096 ordered frames with consecutive zero-based `index` and a full `instances` list. Use the same `Id`, `File`, `Name`, `Config`, `Fixed`, `Constraint`, `Origin` and `Rotation` convention as the stage records. Origins are in assembly millimetres. Rotation rows are the three local unit axes in assembly coordinates. Start at the recorded assembly pose, keep the base fixed and sample both directions. A change in the reported constraint state from the rebuilt state is flagged separately from the measured displacement.

Signed samples compare gear and crossed-axis angles in radians about fixed reference axes, and rack travel in millimetres along its line against the pinion angle times the pitch radius. The comparison uses shortest angular steps. Sample each shaft well below half a turn per step. `MODULO_ONLY` identifies a possible whole-turn ambiguity and withholds measured gain. No transform series establishes the actual turn count. For a supported fixed cam spindle and translating follower, supply `--intent` to compare overlap and radial separation with the nominal profile at sampled positions. `CONTACT_SAMPLED` reports a sample tolerance of 0.001 mm and separately reports compliance with the tighter design tolerance. It cannot establish alignment equivalence, continuous contact, verified native geometry or assembly-wide freedom from interference.

`--raw` accepts `schema` equal to 1, the two hashes above, `source_sha256` and 1 to 8192 `observations`. Record the hash of the original observation source. It is retained as a declaration. The command does not open that source. Each observation has three fields.

| Field | Meaning |
| --- | --- |
| `stage` | `assembled`, `saved`, `reopened`, `rebuilt` or `unassigned` if unknown |
| `binding_origin` | `observed` for a directly recorded binding or `catalog_inferred` for a reconstructed binding |
| `readback` | `Id`, `Kind`, `First`, `Second`, `KeyA`, `KeyB` and the kind-specific fields below |

Use `Numerator`, `Denominator` and boolean `Reverse` for gears and worm drives. For a rack use `DiameterType` equal to integer 0, `PitchDiameter` in millimetres and boolean `Reverse`. For a cam use both integer `Alignment` and `DefinitionAlignment`. They must agree. A resolved alignment of 0 or 1 against requested closest alignment 2 remains unresolved. Supply at most one observation per named stage and mate. Unknown stages and inferred bindings remain visible and cannot establish complete coverage.

Use local UTF-8 JSON files. The motion and supplemental files each have a 32 MiB limit. See [fixture.py](fixture.py) for a complete synthetic writer.
