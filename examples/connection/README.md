# 预紧螺栓与接触循环 / Preloaded joint cycles

适用对象为中央带孔、两端下方有矩形支座的板。板和两支座各自划分三维 HEX8 网格。支座底面全约束。接口只受压，螺栓只受拉。几何、材料、摩擦、载荷和疲劳数据均为合成假设。计算不构成制造、寿命或安全放行。

This tool models a bored plate over two rectangular supports. Each body has its own 3D HEX8 mesh. Both support bases are clamped. Contact carries compression, and axial bolts carry tension. Geometry, materials, friction, loads and fatigue data in the examples are synthetic assumptions. No manufacturing, life or safety qualification is implied.

## 运行与复算 / Run and replay

在项目根使用 Python 3.12、NumPy 和 SciPy。复算保持相同的代码、数值库和线程设置。建议在启动 Python 前设置 `OPENBLAS_NUM_THREADS=1` 和 `OMP_NUM_THREADS=1`。每次导出选新目录。

Use Python 3.12, NumPy and SciPy at the repository root. Replay on the same code, numerical stack and thread settings. Set `OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1` before starting Python for repeatable runs. Use a fresh output directory each time.

```text
python -B -m mechrunbook connection tools
python -B -m mechrunbook connection solve examples/connection/clamped.json --out work/seat
python -B -m mechrunbook connection verify work/seat --expect-sha256 INPUT_HASH --expect-manifest-sha256 MANIFEST_HASH
python -B -m mechrunbook connection solve examples/connection/overload.json
```

```python
from pathlib import Path
import json
from mechrunbook.connection import solve

request = json.loads(Path("examples/connection/clamped.json").read_bytes())
result = solve(request)
print(result["status"], result["failed"], result["pending"])
print(result["levels"][-1]["values"])
```

- `INPUT_HASH` 为原始请求字节的可信 SHA-256，`MANIFEST_HASH` 为独立保留的清单摘要。API 的 `input_sha256` 基于规范化 JSON。CLI 另给原始字节的 `request_sha256`。复算重建四份文件并逐字节比较。不同平台、库或线程配置可能产生舍入差异。
- Supply the trusted request-byte SHA-256 as `INPUT_HASH` and the independently retained manifest digest as `MANIFEST_HASH`. The API's `input_sha256` covers canonical JSON. The CLI also reports `request_sha256` for the original bytes. Replay rebuilds four files and checks exact bytes. Platforms, libraries and thread settings can affect rounding.
- [夹紧例 / Clamped](clamped.json) 用三档网格检查有横向载荷的黏着状态。预期 `SOLVED`，退出码 0，仅覆盖所列算例与数值判据。 [过载例 / Overload](overload.json) 预紧不足，出现开离与滑移，预期 `FAIL`，退出码 1。仅一档网格和循环未闭合等原因仍列在 `pending` 中。输入、重放或执行错误为 2。证据不足为 `UNVERIFIED`，退出码 3。
- The clamped example checks sticking under lateral load over three meshes. Expect `SOLVED` and exit 0 within that scope. The overload example loses clamp margin and exhibits separation and slip. Expect `FAIL` and exit 1. Unresolved checks such as a single mesh and incomplete cycle closure remain in `pending`. Exit 2 indicates input, replay or execution errors. Incomplete evidence yields `UNVERIFIED` and exit 3.

## 坐标与输入 / Frame and inputs

- 世界坐标，长度 mm，力 N，应力 MPa，密度 kg/m³，时间 s。原点在两支座底面之间的中心，X 沿跨距，Y 沿宽度，Z 向上。几何和材料字段与 [bolster](../bolster/README.md) 一致。接触面位于 `support_height_mm`。环带上的仿射压力在多边形上保持合力和一阶矩。`down_N` 沿 −Z，`shear_N` 为 X、Y 峰值分量，按同一压力形状分配。压力中心是载荷偏心，环带本身保持居中。
- World coordinates use mm, N, MPa, kg/m³ and s. The origin lies midway between the two bases. X runs along the span, Y along the width and Z upward. Geometry and materials follow [bolster](../bolster/README.md). The interfaces lie at `support_height_mm`. Affine pressure preserves resultant and first moments on the polygonal annulus. Positive `down_N` acts along −Z. The two peak `shear_N` components act along X and Y with the same spatial weighting. Eccentric pressure shifts the resultant on a centered annulus.
- `joint` 给出法向与切向单位面积刚度 N/mm³ 及摩擦系数。刚度代表可压缩层，需自行标定并复核敏感性。法向允许有限压缩。每个节点按分摊面积计力。板相对支座的 Z 跳量为正时开离。切向试算力超出 `μN` 后按方向投影到摩擦圆。只在步收敛后更新切向历史。开离时切向力为零并重设切向参考。滑移距离不包括悬空行程。
- `joint` supplies normal and tangential stiffness per area in N/mm³ and friction coefficient. This compliant layer allows normal compression. Calibrate both stiffnesses and check sensitivity. Forces use tributary areas. A positive plate-minus-support Z jump opens the pair. The tangential trial force is projected onto the Coulomb disk of radius `μN`. Shear history is committed after convergence. Opening clears traction and resets the shear reference. Open travel is excluded from sliding distance.
- `bolts` 给出各轴心和同时施加的目标预紧力。每个等效螺栓的两端都用边长 `pad_mm` 的正方形平均位移，面内精确积分 Q4 插值，层间线性插值。板侧承压面低于板顶 `head_depth_mm`，省略时为 0。另一端低于支座顶 `anchor_depth_mm`。毛截面不扣除沉孔、通孔与螺纹，局部压溃和剪切承载能力须另核。
- `bolts` gives the axes and simultaneous force-controlled pretensions. Both bolt ends average axial displacement over a square of side `pad_mm` using integrated Q4 interpolation in plane and linear interpolation through layers. The head lies `head_depth_mm` below the plate top, default 0. The anchor lies `anchor_depth_mm` below the support top. Gross sections retain the material at counterbores, bolt holes and threads. Local crushing and shank shear capacity need separate evaluation.

轴向刚度、预紧平衡后锁定的等效自由长和之后的拉力采用下式。Δ 为板侧平均轴向位移减去锚端平均轴向位移，Δ₀ 为预紧步的值。此处的刚度按初始几何定义。

Axial stiffness, the effective free length locked after the preload solution and subsequent tension follow these equations. Δ is the averaged head displacement minus the averaged anchor displacement in Z. Δ₀ is its preload value. Stiffness uses the reference grip length.

```text
L = thickness_mm - head_depth_mm + anchor_depth_mm
k = E_MPa × area_mm2 / L
L_free = L + Δ₀ - preload_N / k
T = max(0, preload_N + k × (Δ - Δ₀))
```

## 求解与疲劳 / Solution and fatigue

- `cycle.increments` 每个单程 1–12 个等分步，外载从零按比例升到峰值再降到零。`blocks` 显式复算 1–30 轮，预紧仅施加一次。`max_iterations` 每步 1–80 次牛顿修正。总计最多 129 步、5,600,000 个单元步。最多五档递增网格，范围 1–7。第 7 档建议单独运行，预留至少 8 GB 可用内存。缺曲线时单独报告疲劳未验，网格变化仅对已有物理量作判断。细化加载步与增大循环数应分别复查。
- `cycle.increments` divides each proportional rise and return into 1–12 steps. `blocks` solves 1–30 cycles explicitly after one preload step. `max_iterations` allows 1–80 Newton corrections per step. The study supports up to 129 steps and 5,600,000 element-frames. Use up to five increasing levels within 1–7. For level 7, run one study at a time with at least 8 GB of available memory recommended. Missing fatigue curves remain unverified and are excluded from the trend of available quantities. Check load subdivision and cycle count separately.
- 先分解含正刚度参考连接的系统，再将非线性残差凝聚到界面及螺栓自由度。用一致切线和回溯求解，回代后独立检查各实体节点力、合力、力矩与实体应变能。失稳或不收敛时保留已完成的步和 `stop`。没有螺杆侧向支承，零摩擦或整体滑动时可能无稳定解。
- One reference factorization condenses the nonlinear residual onto contact and bolt coordinates. A consistent tangent and backtracking solve those coordinates. Recovered element forces check body equilibrium, overall force, moment and solid strain energy. An unstable or unfinished step leaves the completed steps and `stop` available. Zero friction or gross slip may leave no stable solution because the bolts provide no transverse restraint.
- `fatigue` 可为 `null`，缺少疲劳资料时保留未验。给定假设曲线时，只对最后一轮做周期筛查。分别检查应力张量分量、螺栓力和切向历史变量首末最大绝对差与各自相对起点最大变化量之比，阈值 0.5%。分母下限分别为 0.0001 MPa、0.0001 MPa 乘螺栓面积、10⁻⁸ mm。未闭合时 `TRIAL_ONLY` 只供诊断。
- With `fatigue=null`, fatigue stays unverified. Otherwise the last block supplies the trial periodic record. For tensor components, bolt forces and stored shear offsets separately, the largest endpoint drift divided by the largest excursion from the start must stay within 0.5%. Denominator floors are 0.0001 MPa, 0.0001 MPa times bolt area and 10⁻⁸ mm respectively. `TRIAL_ONLY` flags an unclosed record.
- 全部高斯点检查 9 个法向和 5 个带符号偏应力投影。螺栓使用轴向名义应力。转折点识别保留 9 位小数，在闭合记录上雨流计数。法向投影和螺栓用每个循环的平均应力，偏应力投影用整轮最大主应力作均值上界。Goodman 修正不计压应力增益。按下面的假定幂律逐循环累加，取各位置和方向的最大损伤，不跨方向求和。`repeats` 指末轮的假定重复数，不包括之前的磨合历史。省略真实疲劳极限、变温、磨损、松动和残余应力。
- All Gauss points use nine normal and five signed deviatoric projections. Bolts use nominal axial stress. Closed-block rainflow counts reversals resolved to nine decimal places. Normal channels and bolts use cycle mean stress. Deviatoric channels use the block's maximum principal stress as an upper bound on mean tension. Goodman correction gives no benefit for compression. Accumulate the assumed power law below per cycle and take the maximum across sites and directions. `repeats` counts hypothetical repetitions of the last block, excluding earlier settling. Actual endurance limits, thermal changes, wear, loosening and residual stresses are outside scope.

```text
a_eff = amplitude / (1 - max(0, mean) / ultimate_MPa)
D = repeats × Σ (a_eff / amplitude_at_1e6_MPa)^slope / 1,000,000
```

## 读结果 / Read the evidence

`values.displacement_mm` 包含预紧变形，`incremental_mm` 相对于预紧后状态。`max_slip_mm` 为任一节点在单轮内累计的最大不可逆滑移路径，预紧步单列。`interfaces` 只统计接触面，螺栓力另列。`checks` 的能量校验用当前实体边界结点力与位移内积对照两倍实体弹性应变能。摩擦耗散单列。限值缺失可填 `null` 保留待验，网格变化限值必填。两次连续网格加密均须满足变化限值，含位移、应力、开离、滑移、疲劳、螺栓力、支承力和开离面积比例。检查失败优先，同时保留待验项。

`values.displacement_mm` includes preload deformation. `incremental_mm` uses the preloaded shape as its reference. `max_slip_mm` is the largest irreversible travel accumulated by a node within one block, treating preload separately. `interfaces` excludes bolt forces, which are reported separately. The energy check compares current solid boundary forces dotted with displacement against twice the elastic strain energy. Frictional dissipation is reported separately. Missing limits may be `null` except for required mesh-change tolerance. Two successive refinements must satisfy that tolerance for displacement, stress, opening, slip, fatigue, bolt force, support transfer and open area fraction. Failures take precedence while unresolved checks remain listed.

`fields.json` 保存网格、节点分摊面积、螺栓插值权重、各步接触状态与反力、首末轮全位移及末轮峰值八点高斯应力。节点和单元从零编号，左右支座按 X 从负到正排列。应力顺序为 XX、YY、ZZ、XY、YZ、ZX。中间轮的 `displacements_mm` 为 `null`，可从输入复算。

`fields.json` records the mesh, tributary areas, bolt interpolation weights, contact states and reactions at every step, full displacements in the first and last blocks, and eight-point Gauss stresses at the last peak. Node and element indices start at zero. Interfaces run from negative to positive X. Stress order is XX, YY, ZZ, XY, YZ, ZX. Intermediate blocks omit nodal displacements as `null` and can be replayed from the input.
