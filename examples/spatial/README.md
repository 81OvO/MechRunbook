# 空间机构运动学 · Spatial mechanism kinematics

用给定关节量计算位姿，或从末端目标反求关节量。串联、并联与混联共用同一套刚体、关节和闭环定义。示例全为合成数据。只做理想刚体的采样计算，实物、CAD、碰撞和安全均未核验。

Evaluate forward poses or solve inverse targets with one model for serial, parallel and hybrid mechanisms. All examples are synthetic. The solver checks ideal rigid geometry at supplied samples only. Hardware, CAD, collision and safety are unverified.

## 运行 · Run

从项目根运行。求解需要 NumPy，工具发现无需 NumPy。Run from the repository root. NumPy is optional for discovery and required to solve.

```console
python -B -m mechrunbook tools
python -B -m mechrunbook spatial tools
python -B -m mechrunbook spatial solve examples/spatial/good.json
python -B -m mechrunbook spatial solve examples/spatial/bad.json
python -B -m mechrunbook spatial solve examples/spatial/singular.json
python -B -m mechrunbook spatial solve examples/spatial/limits.json
python -B -m mechrunbook spatial solve examples/spatial/redundant.json
python -B -m unittest discover -s tests -p "test_spatial*.py"
```

```python
import json
from pathlib import Path
from mechrunbook.spatial import solve

request = json.loads(Path("examples/spatial/good.json").read_bytes())
report = solve(request)
print(report["status"], report["diagnostics"], report["failed_index"])
for frame in report["frames"]:
    print(frame["time_s"], frame["q"], frame["max_error_m"], frame["monitors"])
```

| 输入 · Input | 退出 · Exit | 应复核的结果 · Checks |
| --- | --- | --- |
| [good.json](good.json) | 0 | 五帧混联往返，第三帧求逆。Five hybrid samples with inverse kinematics at 0.4 s. |
| [bad.json](bad.json) | 1 | 第二帧末端距离超过 0.5 m 几何上界。Sample 2 exceeds the 0.5 m reach bound. |
| [singular.json](singular.json) | 1 | 两杆伸直，残差为零但任务秩为 1，要求 2。Zero residual at full extension, rank 1 against 2 required. |
| [limits.json](limits.json) | 1 | 行程内，步长 0.18 m、区间速度 1.8 m/s 均超限。Both positions fit the stops, step and secant speed exceed their limits. |
| [redundant.json](redundant.json) | 0 | 三移动轴加四转轴，位姿秩 6，保留一个冗余自由度。Three slides and four hinges give pose rank 6 and one redundant coordinate. |

## 中文说明

### 空间混联算例

三个独立竖直滑座通过球铰定长杆连到同一托板。三层被动正交导轨允许托板平移并保持定向。托板上安装带偏置的偏航、俯仰腕和固定工具。滑座坐标为 `u, v, w`，导轨为 `x, y, z`，腕部为 `yaw, pitch`。杆只施加距离约束，模型省略杆轴向自转及杆的质量。

1. 在 0、0.2、0.6、0.8 s，给定三滑座和两腕轴。三球相交求导轨坐标。球心在各滑座原点减去托板局部杆端偏置的位置。首帧两个候选均能闭合，取有向体积为正的上支。比较 `attempts` 中的被拒解、残差和 `branch_mismatch`。
2. 在 0.4 s 只给工具完整位姿。八个关节联合求解，闭环秩 3，受约束的工具位姿秩 5。应得托板 `[0.05,-0.01,0.52]` m，两腕轴 `[0.28,0.05]` rad，三滑座约为 `[0.048395293,0.121141629,0.074444167]` m。
3. 可独立复算滑座高度。设等效球心平面坐标为 `(a,b)`、杆长为 `L`，上支满足 `h = z - sqrt(L² - (x-a)² - (y-b)²)`。三组 `(a,b,L)` 依次为 `(0.265,0.032,0.52)`、`(-0.154,0.254,0.52)`、`(-0.178,-0.199,0.535)`，单位 m。五帧的托板中心依次为 `[0.02,-0.025,0.5]`、`[0.029,-0.02,0.51]`、上述中点及前两点逆序。核对回程位置、速度符号和各帧奇异裕量。

### 建模

- 请求包含 `schema=1`、`units={"length":"m","angle":"rad","time":"s"}`、非空 `joints` 和 `frames`。所有字段严格检查，禁止未知字段。标识符为不超过 128 字符的非空可打印字符串，首尾无空白。各列表内的 `id` 唯一。
- `joints` 可乱序，`parent`、`child` 构成以 `world` 为根的树。每个非根刚体恰有一条入边。每个关节包含 `id, parent, child, type, origin_m`。原点在父系表示，`rotation` 为可选 3×3 右手正交矩阵，默认单位阵，列为零位子轴在父系的分量。转轴 `R` 和移动轴 `P` 另须给出零位子系单位 `axis` 与严格递增的闭区间 `limits`。轴长误差、正交残差及行列式偏差容许至 1e-10，先归一化轴并用 SVD 正交化矩阵。记零位为 `(p0,R0)`，转轴姿态为 `R0 Rot(axis,q)`，移动轴原点为 `p0 + R0 axis q`。刚接 `fixed` 无轴、行程或关节量。
- `constraints` 表示树外闭环。每条含 `id, type, a, b`，两端分别为 `{"body":"...","point_m":[x,y,z]}`，点在相应刚体局部系，两个刚体须不同，可含 `world`。`coincident` 检查世界系点差的三个分量。`distance` 另给正的 `length_m`，检查距离减杆长。距离两端重合时导数无定义，会标记 `degenerate_distance`。
- 每帧 `time_s` 严格递增，间隔至少 1e-12 s。`given` 是关节标识到规定值的映射，未列出的活动关节参与求解。`targets` 中每项给出 `id, body` 和 `position_m`、`rotation` 之一或两者。位置指该刚体上局部 `point_m` 的世界坐标，局部点默认取原点。姿态指刚体到世界系的旋转。各目标只在该帧生效，不能据此推断物理约束或反力。
- `branches` 的每项给 `id, a, b, c, d, sign`，四个点与约束端点格式相同，要求世界系三重积 `((b-a) × (c-a)) · (d-a)` 的符号等于整数 +1 或 −1。归一化绝对值不超过 1e-12 或方向无法分辨时符号记 0，阻断该候选。见证点要根据实际机构指定。
- 全给定正解仍可用 `monitors` 检查奇异。每项给 `id, body, type, expected_rank`。类型为 `position`、`orientation` 或 `pose`，涉及位置时可加局部 `point_m`。各监测项分开检查，投影到完整闭环雅可比零空间，计入已给定的活动关节。监测项不会驱动求解。

### 判读与边界

初值 `seed` 的缺项用行程中点补足。备用 `seeds` 各自覆盖此初值。后续帧先用上帧解，再试原初值及备用初值，跳过重复起点。每次按解析雅可比、带阻尼 SVD 最小二乘、边界投影与回溯求局部解。转角误差取世界系主旋转向量，接近半转且最短方向受阻时尝试另一方向。`selected_seed` 的 −1 表示上帧，0 表示初值，其余从 1 计。合格候选按自由坐标归一化位移最小选取，距离取 12 位小数比较，同距时优先先试者。首帧相对初值，后续相对上帧。没有合格候选时保留归一化最大残差最小者及每次尝试的证据。

令 `L=options.length_scale_m`。位置行除以 L，移动轴列乘 L。角度以 rad 计。秩取超过 `rank_tolerance × max(1,最大奇异值)` 的奇异值个数。`margin` 为所需最后一个奇异值除以同一参考值，期望秩零时为空。实测秩必须等于期望值，正期望秩还须满足 `singular_margin`。这些是一阶指标，未扣除止挡引起的单向运动限制。

| 输出 | 所检查的矩阵与默认期望 |
| --- | --- |
| `ranks.closure` | 对全部活动坐标的闭环矩阵。顶层 `expected_closure_rank` 默认取约束行数。 |
| `ranks.passive` | 仅取未给定列。帧级 `expected_passive_rank` 默认为闭环期望秩与未给定列数中的较小值。 |
| `ranks.task` | 目标点速度和角速度矩阵投影至未给定闭环矩阵的零空间。帧级 `expected_task_rank` 默认为目标行数与剩余预期自由度中的较小值。 |
| `mobility, redundancy` | 前者为活动坐标数减实测闭环秩。后者为未给定列数减实测被动秩与任务秩。仅显式 `allow_redundancy=true` 时允许冗余。 |

期望秩应依据设计提前指定。平面闭环、相关行或特殊导向可能需要低于默认值的期望秩。所有行仍须满足残差，不能根据求解失败反向放宽要求。闭环冗余行可能使反力不唯一。

`frames` 保留每帧 `q`、所有刚体及世界系的 `poses`、`residuals`、`ranks`、`branches`、`monitors` 和 `attempts`。旋转坐标不按整周折返。轴级可选 `max_step`、`max_speed` 分别限制相邻帧绝对步长和割线速率，单位按该轴的 m 或 rad 及秒。绝对行程严格比较。步长和速率余量对各数最短往返十进制进行有理数比较，原始浮点 `q_step`、`interval_speed` 保留。边界判定差异见 `roundoff_adjustments`。缺省的限值或见证项不在检查范围，详见 `coverage`。采样间连续性、沿途奇异、峰值速度、加速度和碰撞均未证明。

全量输入预检后才开始计算。遇首个非 `SOLVED` 帧保留该帧并停止，`failed_index` 从 0 起。退出 0 表示所声明的数值判据满足，1 为 `FAIL`，2 为输入或执行错误，3 为 `UNVERIFIED`。输入错误在 Python 中抛出 `ValueError`。超出保守几何包围球会报告 `outside_reach`。局部停滞、求解碰限或迭代用尽本身不能证明全域不可达，查看 `stalled`、`search_at_limit`、`iteration_limit`。位置分辨率筛查未过会报告 `resolution_limited`，该筛查仅作数值风险提示。未通过帧的位姿只供诊断。

## English reference

### Reproduce the hybrid example

Three vertical sliders drive a translating plate through three fixed-length rods with spherical ends. Three passive orthogonal guides hold plate orientation. An offset yaw and pitch wrist carries the tool. The rods constrain distance only. Their masses and axial spin are omitted.

1. At 0, 0.2, 0.6 and 0.8 s, the three heights and the two wrist angles are prescribed. Intersect three spheres to obtain the passive slide coordinates. A sphere center is its slider origin minus its plate attachment offset. Both initial assembly modes close. The signed-volume witness rejects the lower mirror solution. Inspect `attempts` and `branch_mismatch`.
2. At 0.4 s the tool pose alone drives all eight coordinates. Expect closure rank 3 and constrained tool pose rank 5. The plate center is `[0.05,-0.01,0.52]` m, wrist angles are `[0.28,0.05]` rad and heights are approximately `[0.048395293,0.121141629,0.074444167]` m.
3. Independently recompute each height as `h = z - sqrt(L² - (x-a)² - (y-b)²)` for upper assembly mode. Use effective center and rod length triples `(a,b,L)` of `(0.265,0.032,0.52)`, `(-0.154,0.254,0.52)` and `(-0.178,-0.199,0.535)` in m. The first two plate centers are `[0.02,-0.025,0.5]` and `[0.029,-0.02,0.51]` m. After the middle sample the path reverses. Check the return, secant speed signs and margins at all samples.

### Input

- Require `schema=1`, `units={"length":"m","angle":"rad","time":"s"}`, nonempty `joints` and `frames`. Unknown keys are rejected. Use unique IDs per list, 1–128 printable characters without surrounding whitespace.
- Each joint has `id, parent, child, type, origin_m`. Order is arbitrary. Every non-root body has exactly one parent edge in the tree rooted at `world`. The origin is in the parent frame. Optional `rotation` is a proper 3×3 matrix mapping zero-pose child coordinates into the parent, default identity. Moving joints require a unit `axis` in the zero-pose child frame and strictly increasing inclusive `limits`. Unit, orthogonality and determinant errors up to 1e-10 are accepted before normalization and SVD orthogonalization. With zero transform `(p0,R0)`, a revolute `R` gives `R0 Rot(axis,q)` and a prismatic `P` gives `p0 + R0 axis q`. A `fixed` joint has no coordinate, axis or limits.
- Each optional loop `constraints` entry has `id, type, a, b`. Endpoints are local `{"body":"...","point_m":[x,y,z]}` on distinct bodies, including `world` if needed. The `coincident` residual is the world point difference. For `distance` provide positive `length_m`. The residual is distance minus length. Coincident distance endpoints have no defined derivative and trigger `degenerate_distance`.
- Each frame has `time_s` increasing by at least 1e-12 s. Optional `given` maps prescribed moving joint IDs to values. All others are solved. Each optional `targets` entry has `id, body` and either or both of `position_m, rotation`. Position refers to local `point_m` (default origin) in world coordinates. Rotation maps body coordinates into world. Targets apply only to that sample and do not define physical reactions.
- Optional `branches` entries have `id, a, b, c, d, sign` using the same endpoint format. The world triple product `((b-a) × (c-a)) · (d-a)` must have the declared integer sign +1 or −1. A normalized magnitude at or below 1e-12 or unreliable orientation gives sign 0 and rejection. Choose witnesses appropriate to the assembly.
- Optional `monitors` entries have `id, body, type, expected_rank`. Types are `position`, `orientation` and `pose`. Position-bearing types can specify a local `point_m`. Each probe checks rank independently on the full closure null space, including prescribed coordinates. It cannot drive the solution. Use monitors for singularity checks on fully prescribed trajectories.

### Interpretation

Partial `seed` entries override joint midpoints. Optional `seeds` override that base independently. Later samples try the previous solution first, followed by the base and alternate starts, skipping duplicates. Each local solve uses analytic Jacobians, damped SVD least squares, bound projection and backtracking. Orientation uses the principal world rotation vector. Near a half turn the opposite arc is tried when the principal direction is blocked. In `selected_seed`, −1 denotes continuation, 0 the base and positive numbers the alternates. Among acceptable candidates choose minimum normalized displacement in free coordinates from the previous solution or initial seed. Compare distances to 12 decimal places, keeping the first on ties. If none passes, retain the candidate with the smallest maximum tolerance-normalized error and the evidence for all attempts.

Divide position rows by `L=options.length_scale_m`, multiply prismatic columns by L, and use rad for angles. Rank counts singular values above `rank_tolerance × max(1,largest singular value)`. The last required singular value divided by the same reference is `margin`, null for expected rank zero. Rank must match exactly and the required margin must reach `singular_margin`. These are first-order diagnostics before unilateral effects of hard stops.

| Output | Matrix and default expectation |
| --- | --- |
| `ranks.closure` | Full closure matrix. Top-level `expected_closure_rank` defaults to the number of closure rows. |
| `ranks.passive` | Closure matrix restricted to free columns. Frame `expected_passive_rank` defaults to the smaller of expected closure rank and free count. |
| `ranks.task` | Target point and angular velocity rows projected onto the passive null space. Frame `expected_task_rank` defaults to the smaller of target row count and remaining expected freedom. |
| `mobility, redundancy` | Moving coordinate count minus actual closure rank, and free coordinate count minus actual passive and task ranks, respectively. Redundancy requires explicit `allow_redundancy=true`. |

Set expected ranks from design intent before solving. Planar loops, dependent rows and specialized guides may require lower values. All residuals are still checked. Dependent closure rows can make reactions indeterminate.

Each result frame retains `q`, `poses` for every body and world, `residuals`, `ranks`, `branches`, `monitors` and `attempts`. Revolute values are unwrapped. Optional per-joint `max_step` and `max_speed` bound absolute increments and secant speeds in native m or rad and seconds. Absolute stops use strict comparisons. Interval margins use exact rational comparisons of the shortest round-trip decimals. Raw floating-point `q_step` and `interval_speed` remain available. Inspect `roundoff_adjustments` for boundary differences. See `coverage` for declared checks. No continuous path, intermediate singularity, speed peak, acceleration or collision guarantee follows from sampled checks.

The whole input is validated before computation. Stop at the first unsuccessful sample, retaining its zero-based `failed_index` and candidate for diagnosis only. Exit 0 means `SOLVED` for the declared numerical criteria, 1 means `FAIL`, 2 input or execution error, 3 `UNVERIFIED`. Invalid API requests raise `ValueError`. The conservative reach ball can establish `outside_reach`. Local search failure alone cannot establish global infeasibility. Inspect `stalled`, `search_at_limit` and `iteration_limit`. A position precision screen reports `resolution_limited` and cannot certify a rigorous error bound.

## 参数与资源上限 · Options and budgets

| `options` | 默认 · Default | 范围 · Range |
| --- | --- | --- |
| `length_scale_m` | 1 | 1e-6 … 1e6 |
| `tolerance_m`, `tolerance_rad` | 1e-9 | 1e-12 … 1e-3 |
| `rank_tolerance` | 1e-8 | 1e-12 … 1e-3 |
| `singular_margin` | 1e-5 | `rank_tolerance` … 1 |
| `max_iterations` | 80 | 1 … 500 |

每点或姿态按残差欧氏范数验收。每次求解可尝试进一步收敛，以减少奇异根附近误判。输入支持至多 512 条关节边、128 个活动轴、128 条闭环、每帧 128 个目标、各 64 个分支见证和监测项、16 个备用初值、10,000 帧。长度及关节值绝对值至多 1e6，时刻绝对值至多 1e12。非零数绝对值小于 1e-100 会被拒绝。杆长至少 1e-12，步长和速率上限取 1e-12 至 1e12。

Each point and orientation uses a Euclidean residual norm. The solver can refine further to reduce false acceptance near a singular root. Limits are 512 joint edges, 128 moving coordinates, 128 closures, 128 targets per sample, 64 branches and 64 monitors, 16 alternate starts and 10,000 frames. Lengths and joint values have maximum magnitude 1e6, times 1e12. Nonzero magnitudes below 1e-100 are rejected. Rod length is at least 1e-12. Step and speed caps range from 1e-12 to 1e12.

`budget.upper_bounds` 为去除重复初值前的保守计数，超过 `budget.limits` 即拒绝。These conservative counts precede duplicate-start removal. Exceeding any limit rejects the request.

| 计数 · Count | 上限 · Limit |
| --- | --- |
| 世界系及刚体位姿总数 · Total poses including world | 100,000 |
| 全部尝试，全给定帧只算一次 · Attempts, one for fully prescribed frames | 30,000 |
| 尝试数乘活动轴数 · Attempts × moving coordinates | 250,000 |
| 逐帧累计闭环、目标、监测、分支 · Sum of closures, targets, monitors and branches across samples | 100,000 |
| 有自由轴及残差行的尝试数乘迭代上限 · Attempts with free coordinates and residual rows × iteration cap | 2,000,000 |

使用 `--expect-sha256 HEX` 核对请求原始字节，CLI 报告 `request_sha256`。API 的 `input_sha256` 绑定键排序、ASCII 转义、无额外空白且禁止非有限数的标准化 JSON。Use the option to bind the raw request bytes. The API digest binds sorted compact JSON with ASCII escapes and finite numbers.
