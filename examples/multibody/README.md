# 空间多刚体逆动力学与驱动初筛 | Spatial inverse dynamics and drive screening

在项目根用带 NumPy 的 Python 3.12 执行。所有几何、外力、质量和目录数值均为公开合成例。下列命令只计算离线模型。

Run at the package root with Python 3.12 and NumPy. All geometry, loading, mass properties and ratings are synthetic. The commands solve offline models only.

```text
python -B -m mechrunbook multibody tools
python -B -m mechrunbook multibody solve examples/multibody/good.json
python -B -m mechrunbook multibody solve examples/multibody/bad.json
python -B -m mechrunbook multibody solve examples/multibody/revised.json
python -B -m mechrunbook multibody solve examples/multibody/closed.json
python -B -m unittest discover -s tests -p test_multibody.py
```

| 输入 / Input | 预期 / Expected | 复核要点 / Check |
| --- | --- | --- |
| [good.json](good.json) | SOLVED · 0 | 重力下的倾转、进给与刚接夹具，偏置时变外力和随动力偶。倾转选 `heavy-24`，进给选 `ball-15`。 / Tilt, feed and fixed gripper with eccentric time-varying force and a follower couple. Check the two selected drives. |
| [bad.json](bad.json) | FAIL · 1 | 0.5 s 的竖向力由 −44 改为 −1800 N。倾转减速器输出峰值约 754.551 N·m。进给电机保持需求 1.1384 N·m，超过 1.1 N·m。 / Overload at 0.5 s exceeds tilt output ratings and feed holding torque. The required loads and rejected candidates remain visible. |
| [revised.json](revised.json) | SOLVED · 0 | 保持反例全部载荷和轨迹，仅追加 `heavy-100`、`ball-20`。进给速比由 1.5 提到 2，保持需求降至 0.8538 N·m，最高转速升至 150.7964 rad/s。 / Add two options, preserving the overload and original alternatives. Check the reduced hold demand against higher motor speed. |
| [closed.json](closed.json) | SOLVED · 0 | 正交滑块通过一根 1 m 无质量杆闭合，X 驱动、Z 被动。检查杆压缩、回驱与被动加速度。 / Orthogonal slides linked by a massless 1 m bar. X drives, Z follows. Inspect compression, backdrive and the passive acceleration. |

`SOLVED` 只覆盖采样与所列技术约束。`FAIL` 是给定判据未满足。`UNVERIFIED`（3）包括不唯一反力和未收敛运动。错参抛出 `ValueError`（CLI 退出码 2）。CLI 的 `--expect-sha256 HEX` 核对原始请求字节，标准输出的 `request_sha256` 对应这份原文。`input_sha256` 绑定排序、紧凑、ASCII 转义后的请求 JSON。更换候选也会改变该摘要。

`SOLVED` covers only the stated sample checks. `FAIL` denotes a violated criterion. `UNVERIFIED` (3) includes indeterminate reactions and unresolved motion. Invalid input raises `ValueError` (CLI 2). CLI `--expect-sha256 HEX` and `request_sha256` refer to raw request bytes. `input_sha256` binds compact, sorted, ASCII-escaped request JSON, including the candidate list.

## 参数 | Inputs

`schema` 为整数 1。严格采用示例的 `units`、字段和数据类型。`motion` 是完整的[空间运动请求](../spatial/README.md)，每次重算，不能传缓存位姿或载荷。位置与姿态目标只规定运动。转轴用 rad，移动副用 m，时间用 s。至少 3 帧，最多 4096 帧，相邻帧间隔至少 1 µs。最多 64 个非世界刚体，帧数乘刚体数不超过 40000，帧数乘外载条数与候选总数之和不超过 50000。

Use integer `schema` 1 and exactly the fields, units and JSON types shown. Embed a full [spatial request](../spatial/README.md) in `motion`. The solver recomputes it and accepts no cached poses or loads. Pose targets prescribe motion only. Joint units are rad for R and m for P. Supply 3 to 4096 frames in seconds with steps of at least 1 µs and up to 64 non-world bodies. Bounds are 40000 frame–body pairs and 50000 frames times the total number of external loads and drive candidates.

| 字段 / Field | 约定 / Convention |
| --- | --- |
| `gravity_m_s2` | 世界坐标重力矢量。 / World gravity vector. |
| `bodies[child]` | 每个非世界刚体含正质量 `mass_kg`、本体坐标 `com_m` 和质心处本体坐标完整对称正定惯量张量 `inertia_kg_m2`。主惯量须满足三角不等式。 / Supply every non-world body's mass, local COM and symmetric positive definite inertia about its COM in body axes. Principal moments must satisfy the triangle inequalities. |
| `external[]` | `id` 唯一，`body` 是受载构件，`point_body_m` 始终是本体点。`frame` 为 `world` 或 `body`，同时作用于 `force_N` 和关于该点的力偶 `moment_Nm`。两者分别可用恒定三矢量或逐帧等长三矢量表。 / Unique ID, receiving body and body-local application point. The frame sets both vector bases. Each force or free couple can be constant or a three-vector per frame. Use an empty list for no loads. |
| `axes[joint]` | 每个 R/P 一项。`coulomb` 用 N·m 或 N，`viscous` 用 N·m·s/rad 或 N·s/m。`candidates` 非空为主动，空数组为被动。 / One row per R or P joint. Give nonnegative Coulomb and viscous coefficients in the preceding units. Empty candidates indicate passive joints. |
| `candidates[]` | 唯一 `id`，`ratio` 为电机转速除以减速器输出转速，`efficiency` 是传动效率。`motor_inertia_kg_m2` 和 `gear_input_inertia_kg_m2` 都在输入侧。P 另给输出轴丝杠的 `lead_m_per_rev`、`screw_efficiency`、`screw_inertia_kg_m2`。 / Unique candidate ID per joint. Ratio is motor speed divided by reducer output speed. Motor and gear inertias are input-side. A P joint also needs screw lead, efficiency and output-side inertia. |
| `motor`, `reducer` | 分别给电机和减速器输出端的 `continuous_Nm`、`peak_Nm`、`hold_Nm`、`max_rad_s`。电机另给 `max_inertia_ratio`。两端都要求峰值额定转矩不低于持续和保持额定转矩。保持值可为零。 / Specify continuous, peak and holding torque and maximum angular speed at the motor and reducer output respectively. Each peak rating must cover both the continuous and holding ratings. Zero holding capacity is allowed. The motor also needs a maximum load-to-rotor inertia ratio. |

## 运动、反力与功率 | Motion, reactions and power

主动坐标按真实时刻在相邻三点作局部二次插值求导，端点使用单边三点。静止段应显式采样。相邻位置相同不能保证拟合导数为零。对闭环约束 `c(q)=0`，用 `C = dc/dq` 解 `C q' = 0` 和 `C q'' = −C' q'`，包含定长杆的横向速度平方项。`coincident` 有三个平动约束，`distance` 有一个轴向约束。被动列须构成非奇异方阵。运动冗余未消除、被动雅可比奇异或跨帧行列式变号均阻断传载。机构有并联驱动或冗余支承时，需要另定分载或柔度模型。

Use local three-point quadratics in actual time for independent rates and accelerations, one-sided at endpoints. Explicitly sample dwells. Equal adjacent positions alone do not imply a zero fitted rate. The equations above differentiate the loop constraints twice, including the transverse velocity term for a fixed distance. Coincidence supplies three translational rows, distance one axial row. The passive Jacobian must be square and nonsingular. Unresolved motion redundancy, singularity or a determinant sign change blocks load export. Redundant supports and parallel actuation need a separate load-sharing or compliance model.

世界系下按质心的 `m(a−g)` 与 `I α + ω × (I ω)` 求需求力和力矩，再扣除外载并换算到构件原点。用被动行平衡解约束乘子，主动行求驱动。由末端向根回传各关节六分量，复核导出的每个刚体和地基平衡、关节轴投影及功率。`balance.errors` 记录最大绝对残差。每组容差为 `1e-7 + 1e-8 × max(|actual|, |target|)`，取该组最大分量，单位分别为 N、N·m、W。`drive_W + external_W − friction_W` 应等于动能和势能变化率之和。`closures[id].tension_N` 正为拉力。闭环例可独立核对 `z = sqrt(1−x²)`、`z'' = −0.3²/z³`、`tension_N = −3(9.81+z'')/z`、`effort_x = x × tension_N`。

Compute COM force and angular momentum rate in world axes, subtract external loads and transfer to each body origin. Passive rows determine multipliers. The remaining rows give actuator effort. Propagate wrenches toward the root. Recheck exported body and ground balances, axis projections and instantaneous power using the tolerance above, with a maximum component norm per group. Drive plus external power less friction must match the rates of kinetic and potential energy. Positive bar tension means pulling. The closed example admits the independent formulas above.

## 传动和筛选 | Transmission and selection

`frames[i].axes[j]` 中，`effort` 是驱动所需的有符号输出力矩或力，`friction` 是要克服的阻力 `c sign(v)+b v`。任何非零速度都按速度定方向。恰好零速时用加速度方向，两者为零时动摩擦为零。未建模静摩擦或死区。逆解噪声可能触发近停摩擦换向，精确停留应提供明确主动坐标。关节轴净传递量为 `effort−friction`。`hold` 单独在相同姿态和外载下置零速度、加速度和摩擦。`apparent_inertia` 是其余主动轴锁住时约束后质量矩阵的对角元。被动副该项为空。

In each axis record the signed output demand includes opposing friction. Every nonzero speed sets its own friction direction. Only at zero speed does acceleration set the incipient direction. A full dwell has zero dynamic friction. There is no stiction or deadband model. Near stops, noise in inverse solutions can switch the friction sign. Prescribe explicit active coordinates for exact dwells. Net joint transfer is effort less friction. A separate hold case at the same pose and external load credits no friction. Apparent inertia uses the diagonal of the constrained mass matrix with other independent axes locked. It is null on passive joints.

```text
p = lead / (2 pi)                 P
p = 1, Js = 0, eta_s = 1          R
u = v / p                        reducer output speed
a = q'' / p                      reducer output acceleration
G = L(effort p, eta_s) + Js a    reducer output torque
T = L(G, eta_g) / ratio + (Jmotor + Jgear_input) a ratio
Jref = (apparent_inertia p² + Js) / ratio² + Jgear_input
```

`L(x,η)` 正向为 `x/η`，反向为 `xη`。按 `x u` 的符号判定，恰好零转速时改用 `x a`，静止保持按正向。每个候选的 `history` 含驱动时程和 `Jref/Jmotor`。`checks` 给采样绝对峰值、按实际时刻梯形积分扭矩平方的均方根、最大保持量、转速与惯量比。`deficit` 是正向缺额。先淘汰超限项，再按最大利用率最小、ID 字典序选择。`selected` 为空说明候选用尽。修订时保留原载荷、候选和失败记录，改变候选后重新计算。

`L` divides torque by efficiency for forward power and multiplies it by efficiency for backdrive. Use the sign of torque times output speed, substituting acceleration only at zero speed. Static hold uses forward efficiency. Each candidate history includes the reflected load-to-rotor inertia ratio. Checks compare absolute sampled peaks, RMS from trapezoidal integration of squared torque in actual time, holding torque, speed and inertia ratio. Deficits are positive shortfalls. Among feasible choices minimize worst utilization, breaking ties by ID. A null selection means all options failed. Preserve the original loads, candidates and failures when revising.

主动三点拟合对浮点往返十进制值做精确分数运算。构件运动和反力采用双精度。传动标量和均方根用 50 位十进制计算，再以报告的双精度值严格对照额定值。极小裕量需要更密采样和独立复核。

Active derivatives fit round-trip decimal samples as exact fractions. Body mechanics use double precision. Scalar transmission and RMS calculations use 50-digit decimal arithmetic, then compare the reported double values strictly with ratings. Review near-zero margins independently with finer sampling.

## 传给结构计算 | Transfer to a structural model

`loads` 每帧包含每个关节或闭环两侧分别**作用于接收体**的载荷。`point_m` 是实际子体原点（P 随滑动）或各自的闭环连接点。`moment_Nm` 关于该点。下例只取 `tilt` 作用在固定支承 `world` 上的一侧，并核对整份动力学输入摘要、时间和单位。把脚本从项目根运行。

Each record is an action **on the named recipient**, about the actual moving child origin or that side's closure attachment. The following Python example selects only the fixed support side of `tilt`. Run it at the package root.

```python
from hashlib import sha256
import json
from pathlib import Path
from mechrunbook.multibody import solve

req = json.loads(Path("examples/multibody/good.json").read_bytes())
raw = json.dumps(req, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
digest = sha256(raw.encode("utf-8")).hexdigest()
result = solve(req)
if result["status"] != "SOLVED" or result["input_sha256"] != digest:
    raise ValueError("unsolved or mismatched dynamics")
loads = [r for r in result["loads"] if (r["body"], r["interface"]) == ("world", "tilt")]
times = [r["time_s"] for r in req["motion"]["frames"]]
units = dict(time="s", point="m", force="N", moment="N*m")
if [r["time_s"] for r in loads] != times or any(
    r["frame"] != "world" or r["input_sha256"] != digest or r["units"] != units
    or r["point_m"] != [0, 0, .6] for r in loads
):
    raise ValueError("missing, duplicate or inconsistent load record")
print(json.dumps(dict(motion_input_sha256=digest, loads=loads), allow_nan=False))
```

从点 P 换到点 Q 用 `M_Q = M_P + (P−Q) × F`。两侧载荷勿叠加。运动构件要逐帧转换坐标、作用点、力和矩，不能把运动构件的世界载荷直接贴到固定网格。核对接收体、边界条件和分布方式，单独处理结构自身重力与惯性，避免重复。驱动轴系惯量只参与选型。离散峰值不保证全程包络。刚体模型未覆盖冲击、柔性、热容量、制动或实物安全。

Use the moment transfer formula above when changing reference points. Do not combine opposite sides. A moving part needs per-frame coordinate, point and wrench transformations before mapping to a fixed mesh. Confirm the recipient, support conditions and load distribution. Account for the structure's own gravity and inertia without double counting. Shaft inertias affect drive sizing only. Sampling cannot guarantee continuous extrema. The rigid model excludes impacts, compliance, thermal capacity, braking and hardware safety.
