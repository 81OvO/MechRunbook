# 结构证据复算 / Structural evidence review

从包含 `mechrunbook/` 的目录执行。公开入口只需 Python 标准库。示例中的滑台、材料曲线、门槛、四面体位移和两自由度振子均为合成算例。

Run from the directory containing `mechrunbook/`. Only the Python standard library is needed. The transfer slide, material curves, thresholds, tetrahedral displacements and two-degree-of-freedom oscillator are synthetic test data.

```sh
python -B -m mechrunbook structural tools
python -B -m mechrunbook structural review examples/structural/press.json
python -B -m mechrunbook structural review examples/structural/notch.json
python -B -m unittest tests.test_structural
```

| 输入 / Input | 可独立核对的结果 / Independent checks |
| --- | --- |
| [press.json](press.json) | PASS · 装机质量 / installed mass 4.85 kg · 持件端力 / loaded terminal force 36 N · 首频 / first mode 60/√1.5 Hz · 局部候选损伤 / local candidate damage [0, 0.0162] |
| [notch.json](notch.json) | FAIL · 局部峰值 / local peaks 30 → 65 → 100 MPa · Goodman 下界 / lower damage 1.62 · 网格变化仍大 / refinement still sensitive |

## 中文

### 使用边界

此工具复算输入的端力、三维位移模长、有限元张量时程、疲劳、网格变化和首阶模态证据。先另行求解结构，再从原始记录生成输入。它不划分网格、不求解整机接触、不验证外部材料来源。独立算例中的节点位移是解析构造的校核值。全局和局部各一个点只能覆盖所声明的两个离散点。

返回码 0 对应限定范围内 PASS，1 对应 FAIL，2 对应输入或执行错误，3 对应 UNVERIFIED。先看 `failed` 和 `pending`，两类问题可同时存在。低于屈服筛查线仍可能疲劳超限。出现尖角不收敛或支承压敏感时，保留失败和未决项。由此无法认定额定载荷、实际定位精度、受迫振幅、断裂工时或制造运行许可。

### 按示例准备数据

1. 用 `plan.geometry` 把每个物理实例映射到其几何文件或清单的 SHA-256。多段外形合计一个质量时，用该实例的有序清单摘要。`loads.items` 每项为 `[实例, structure|adapter|tool, kg]`，实例必须恰好出现一次。`payload_kg` 独立计净载。工装过渡件 `adapter` 在装机侧，外端切口只含工具和持件净载。`attached_if_loaded_kg` 则合计过渡件、工具与净载。仅空程或只在静姿带载不能验证带载循环。
2. `spectrum` 每项为独立工况。`path` 每行是 `[秒, 持件布尔值, TCP毫米三向量, 工具质心加速度, 工件质心加速度]`。加速度用世界坐标 m/s²，重力由 `gravity_m_s2` 单列。`response` 逐行给出 `[秒, 持件kg, 端力N三向量, 弹性位移mm三向量, 升序固有频率Hz数组]`。端力复算为各端部质量乘以重力与对应加速度的差再求和。半径取 TCP 的 XY 投影长度。位移峰和最低一阶分别选帧。
3. `static` 恰好一帧、加速度为零，`stroke` 是单程，两者工时均为零。`cycle` 给正工时和重复末帧，首末运动状态及张量必须闭合。只在本工况内按工时乘 3600 再除周期得到重复次数。多组循环不自动接续或合计，混合谱保留未验。可选 `reversal_decimals` 为 6 到 15，仅对反转点判别按所给 MPa 小数位消除数值平台噪声。默认保留原精度。
4. `regions` 事先列出零件、全局或局部范围与应有积分点数。`samples` 每项仅跟踪一个固定材料点，`stress_MPa` 逐帧按 xx、yy、zz、xy、yz、zx 排列，对应局部坐标真剪应力。禁止用逐帧换点的包络做循环。`element` 给出峰帧的节点坐标、位移和重心坐标，按各向同性小应变重建张量。直边 TET10 的四个角点后依次为 01、12、02、03、13、23 边中点，TET4 只有角点。仅核该帧，无法据此确认整个场。
5. `material.sn` 为 `[寿命周数, 零均值应力幅MPa, 最大均值应力幅MPa]`，寿命递增，幅值递减。工具沿三个轴向、六个面对角法向、五个带符号 J2 分量和 `extra_directions` 指定方向做闭合雨流。附加方向长度 3 表示法向，长度 5 表示下文 J2 空间的方向。法向均值取两端平均，J2 循环均值取两端平均张量的最大主值。Goodman 修正幅为半幅除以 `1 − max(均值, 0)/抗拉强度`，查零均值曲线。另一条路径用原幅直接查最大均值曲线。两种结果、不同点和不同方向均分开。
6. 表内按双对数插值，Miner 损伤累加每次寿命倒数。表尾以下的每周损伤区间为 0 至末行寿命倒数。超过表首或 Goodman 分母无效时，相关上界为空。下界达到 1 则失败，区间跨 1 则保留未验。可选 `bounds` 独立输入全点幅值上界，仅当两项均在相应表尾以内时才给条件损伤上界。每周期至多 `floor((帧数−1)/2)` 个整循环。此值与候选点雨流损伤分别列示，少传点仍为未验。
7. `refinement` 按同范围细化顺序列出 `[单元数, 峰值MPa]`。`pressure` 对每个支承列出 `[分区数, 最大分区均压MPa]`。最近两次相对变化均不超过 `limits.relative_change` 只说明本组趋稳。位移上限或首频下限未知时填 `null`。`mode` 给出最低一阶所在帧的对称正定刚度 K、质量 M 和非零振型向量，单位须使 K/M 为 s⁻²。工具计算 Rayleigh 商、相对残差并用平移后正定性排查漏掉更低振型。此检查只覆盖一个冻结姿态。
8. `evidence.source` 选 `solid3d`、`rigid`、`beam` 或 `measurement`。后面三类不满足三维实体复核。缺证时用空响应、空点集、缺少相应区域、空压力序列或 `null` 的 `mode`、`element`、`bounds`、`sn` 表达。不得以通过标志代替数值。

## English

### Scope

Run the structural solver separately. This command checks the supplied forces, displacements, solid stresses, cyclic damage, refinement and frozen modes. Meshing, the full contact solve and verification of material provenance stay outside this review. Each example has two analytical material-point witnesses covering just the declared points. Exit codes are 0 for a scoped PASS, 1 for FAIL, 2 for an input or execution error and 3 for UNVERIFIED. Inspect both `failed` and `pending`. A low elastic peak can coexist with a fatigue failure. Retain failed screens even when notch peaks or support pressures remain mesh-sensitive. No rating, measured accuracy, forced vibration, time to fracture or release follows from these checks.

### Input contract

1. Map every physical instance to the SHA-256 of its geometry or an ordered geometry manifest in `plan.geometry`. Each `loads.items` row is `[instance, structure|adapter|tool, kg]`. Enter each instance once. The installed assembly includes the adapter. Across the outboard cut, only the tool and a held net `payload_kg` contribute. The attached mass `attached_if_loaded_kg` includes the adapter too. Empty cycles and a loaded static pose leave the loaded cycle unverified.
2. Each independent case in `spectrum` supplies `path` rows of `[s, held_boolean, TCP_mm, tool_CG_acceleration, payload_CG_acceleration]`. Use world vectors, m/s² and a separate `gravity_m_s2`. Match with `response` rows of `[s, held_kg, force_N, displacement_mm, ascending_frequencies_Hz]`. The terminal force is the sum of each outboard mass times gravity minus that body's acceleration. Radius is the XY norm of the TCP. Displacement and first-frequency extrema have independent frame indices.
3. Use a single unaccelerated frame for `static` or an open path for `stroke`, both with zero hours. A `cycle` has positive hours and a duplicate endpoint with matching motion and tensors. Repetitions equal operating hours times 3600 divided by the period in seconds. Multiple cycles remain separate with an open combined-duty check. Optional `reversal_decimals` from 6 to 15 rounds projected MPa for reversal detection only. Full precision is the default.
4. Declare the part, global or local scope and expected point count of each region before importing fields. Each `samples` entry tracks a fixed material point. Supply local true stress `stress_MPa` in xx, yy, zz, xy, yz, zx order. Avoid time-varying envelope locations. Each `element` gives coordinates, displacements and barycentric coordinates at the peak frame. Isotropic small-strain recovery accepts TET4 and straight-sided TET10 with edges 01, 12, 02, 03, 13, 23 after the four vertices. The tensor check covers that frame only.
5. Each `material.sn` row gives increasing life in cycles and decreasing zero-mean and maximum-mean stress amplitudes in MPa. Closed rainflow runs along three axial and six face-diagonal normals, five signed J2 axes and optional `extra_directions`. A three-vector specifies a normal. A five-vector acts on `[√3(xx−yy)/2, (xx+yy−2zz)/2, √3xy, √3yz, √3zx]`. Normal cycles use the mean of the two endpoints. J2 cycles use the largest principal stress of the averaged endpoint tensor. Divide the amplitude by `1 − max(mean, 0)/ultimate` for Goodman and use the zero-mean curve. Query the maximum-mean curve directly with the unadjusted amplitude. Never sum across directions, points or methods.
6. Interpolate on log-log axes and sum inverse lives with Miner’s rule. Below the final amplitude the per-cycle damage lies between zero and the reciprocal of the final life. Above the table or outside the Goodman domain the upper bound is unknown. A lower bound of at least one fails. A straddling interval stays open. Optional `bounds` provide external all-point amplitude bounds. If both fit their curve tails, `conditional_upper` uses at most `floor((frames−1)/2)` full cycles per repetition. It remains separate from candidate rainflow damage. Missing histories stay unverified.
7. Supply `refinement` rows as `[element_count, peak_MPa]` over the same region and `pressure` as `[sector_count, peak_sector_average_MPa]` per support. Two successive relative changes within `limits.relative_change` demonstrate stability only over those levels. Use `null` for unknown displacement and first-frequency limits. At the minimum first-frequency frame, `mode` supplies symmetric positive definite stiffness K and mass M with consistent units giving K/M in s⁻², plus a nonzero shape vector. The review checks the Rayleigh quotient, relative residual and positive definiteness below that eigenvalue to detect a skipped lower mode. Only one frozen pose is cross-checked.
8. Choose `solid3d`, `rigid`, `beam` or `measurement` in `evidence.source`. A solid review requires `solid3d`. Represent missing data with empty response, point or pressure arrays, an absent region or `null` for `mode`, `element`, `bounds` or `sn`. Supply numerical records without pass flags.

## 版本与重放 / Revisions and replay

在求解时生成 `binding`。改几何、材料、边界、质量、载荷谱、求解器、验收范围或版本后，旧摘要拦截复用。保留上个完整 `{plan, evidence}` 在 `history` 末尾，并在新求解中绑定它。不能只刷新摘要。另存原输入文件的 SHA-256，再用 `--expect-sha256 HEX` 复验。摘要只能检查与保留记录一致，无法证明数据来源真实。

Generate bindings at solve time. Changes to geometry, material, supports, mass, spectrum, solver, criteria, scope or revision invalidate prior evidence. Keep the last complete run as the final `history` entry and bind it during the new solve. Regenerate the affected fields before refreshing hashes. Retain the original input file SHA-256 separately and use `--expect-sha256 HEX` on replay. Digests check consistency with retained records. Provenance needs independent verification.

```python
from mechrunbook.structural import binding, review

# plan and evidence come from the new run. History is ordered oldest first.
evidence["binding"] = binding(plan, history[-1] if history else None)
report = review(dict(schema=1, plan=plan, evidence=evidence, history=history))
```
