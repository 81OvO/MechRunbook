# 从轨迹综合双输入五杆 · Two-input five-bar synthesis

~~~sh
python -B -m mechrunbook synthesis tools
python -B -m mechrunbook synthesis fivebar examples/synthesis/fivebar.json
python -B -S -m unittest tests.test_synthesis
~~~

~~~python
import json
from pathlib import Path
from mechrunbook.synthesis import fivebar

s = json.loads(Path("examples/synthesis/fivebar.json").read_bytes())
r = fivebar(s)
print(r["screening_status"], r["status"], r["technical_matches"])
for candidate in r["candidates"]:
    if candidate["id"] == r["selected"]:
        print(candidate["geometry"], candidate["drives"], candidate["bounds"])
    elif candidate["failed"]:
        print(candidate["id"], candidate["failed"], candidate.get("location"))
s["axes"][0]["required_Nm"] = 3
print(fivebar(s)["status"])
~~~

## 中文

[合成示例](fivebar.json) 给出三段往返移位和两台电机的假设额定值。8 组几何中 4 组满足数值要求。参考方案 G001 共用同规格传动，G005 需要不同速比，G003 右支链够不到第一段终点。整体为 UNVERIFIED，退出码 3。将左输出轴需求改为 3 N·m 后，所有组合均无法满足要求，返回 FAIL 和退出码 1。

**设计域与输入**

- 采用严格的 schema 1、model fivebar。source 写清几何、工况和电机依据。有任何假设用 basis assumed，均有依据才填 documented。调用方核实来源。以下各列表按[请求](fivebar.json)给全，数组均有序，坐标与长度单位为 mm。
- 固定铰 A=(0,0)、B=(base,0)，两侧等长曲柄 r 指向 C、D。两根等长连杆 l 汇交于 P。points_mm 给出 2 至 65 个 P 坐标，durations_s 每段一个正时长。相邻重合表示停歇，至少有一段运动。steps 是每段等时间输出的区间数，公共端点只列一次。每段都在静止状态起止，直线插值使用下表的五次时间律。
- geometry 的 base_mm、crank_mm、rod_mm、elbows 做笛卡尔积。肘形按左右顺序，每组由两个整数 +1 或 −1 指定相对于基点至末端射线的逆、顺时针支路。全程固定，不能换支。min_sine 是两侧肘夹角、末端两连杆夹角的正弦绝对值下限。角度以 +X 逆时针为正，跨 ±180° 连续展开。
- gears 枚举模数及电机齿数 pinion、曲柄齿数 wheel，统一正驱效率 efficiency。20° 标准全齿高无变位直齿外啮合，齿顶高为一倍模数。要求齿数均不低于 2/sin²20°，端面重合度至少 1。两电机位于 AB 延长线外侧，两曲柄轮的齿顶圆须严格分离。wheel_tip_mm 和 pinion_tip_mm 是直径。轴、轮毂、齿侧间隙、齿根强度、反驱及布置空间另验。
- axes 依次给左右中心距闭区间、最大绝对电机转速、额定电机转矩、允许的电机角跨度和所需曲柄输出转矩。电机从转速零到限值均可提供声明的转矩。角跨度取全程展开角最大值减最小值，电机角以起点为零。所需转矩由调用方提供，尚未复核惯性与冲击。

**结果与边界**

逐几何记录首次运动学失败位置或未决原因。location 的 segment、axis 从 0 开始，fraction 是几何进度，u 是段内时间分数。先检查弦上平方半径的端点与最近点，以十进制有理数核对两支链可达性和肘部死点。以有向面积符号 assembly 区分两肘圆的交点，用正解回算每帧 P。residual_mm 取正解偏差与两杆长度误差的最大值。装配支路变化或末端共线会使候选失败。

bounds 独立于输出帧建立。每段先分 64 个等时区间，由下表的方向变化界包围整段正弦、曲柄速度和展开角。末端裕量不能确认时细分。并联正弦检查留 1e−10 的数值保护带，细至时间宽度 2⁻²⁰ 或细分检查达到 4096 次仍有疑义则记未核验。该方法是浮点工程筛选，不能代替形式化区间证明。速度或行程采样已超限则失败，上界合格则通过，两者夹住限值时记未核验。options 给出各轴全部齿轮的检查结果，drives 给出配对后可用的一组。传动按不同规格数、总齿数、左右模数与齿数依次择简。

technical_matches 仅列出通过的几何。mode course 在转换前丢弃顶层 prices，先满足功能，再按传动规格数、总齿数和候选序号择简。mode engineering 按最小正弦下界从高到低、序号从小到大给出技术参考 selected。工程安全与制造尚未核实，本入口不接收工程报价，也不推荐采购。后续由外部 Agent 复核其他约束，全部满足后才能据有效报价和供货证据做经济比较。输入有假设或工程模式下的数值通过都保留 UNVERIFIED。未覆盖碰撞、实物和安全放行。

## 模型与核算 · Model and checks

| 量 · Quantity | 计算 · Calculation |
| --- | --- |
| 平面自由度 · Planar mobility | 3(5−1)−2×5 = 2. With two pinions and two meshes, 3(7−1)−2×7−2 = 2. |
| 时律 · Timing | u = t/T, s = 10u³−15u⁴+6u⁵, P = P₀ + s ΔP, ds/dt = 30u²(1−u)²/T |
| 曲柄角 · Crank angle | d = ‖P−O‖, q = arg(P−O) ± acos((d²+r²−l²)/(2rd)), O ∈ {A,B} |
| 肘点 · Elbow | E = O+r e, e = (cos q, sin q), w = (P−E)/l |
| 角速度 · Angular rate | dq/ds = (w·ΔP)/(r cross(e,w)), rad per unit s. Multiply by (ds/dt)×30/π for rpm. |
| 正解 · Forward | g = ‖D−C‖, P = (C+D)/2 + assembly × sqrt(l²−g²/4) × rot90(D−C)/g |
| 支路 · Assembly | assembly = sign(cross(D−C,P−C)) |
| 传动 · Drive | i = wheel/pinion, center = module × (wheel+pinion)/2, Δq_motor = −i Δq, M_out = efficiency × i × M_motor |
| 端面重合度 · Contact ratio | (Σ sqrt((z+2)²−(z cos α)²) − Σ z sin α)/(2π cos α), z ∈ {pinion, wheel}, α = 20° |

每个时间小区间，用 **几何进度** 中点求解。h 为该小段路径半长，m 为整段肘夹角正弦绝对值的最小值。将末端速度投影至曲柄和连杆方向可得下列界。

Evaluate each time interval at the midpoint of its **geometric progress**. Let h be half its path length and m the minimum absolute elbow sine on the entire stroke. Projecting tip velocity onto the crank and rod directions gives the following bounds.

- Δq ≤ h/(r m), Δarg(w) ≤ h/(l m) in absolute radians.
- For two rods, subtract the sum of their angular bounds from the center value of abs(cross(w₁,w₂)) to bound the parallel margin from below.
- For each side, use max(m, abs(cross(e,w)) − h/(r m) − h/(l m)) in the rate denominator. Bound abs(w·ΔP) above by min(‖ΔP‖, abs(w·ΔP) + ‖ΔP‖ h/(l m)). Integrate the resulting slope bound over half the progress range for angle excursions. Multiply it by the maximum timing rate on that interval for speed.

| G001 · 左 / 右 · Left / right | 示例结果 · Example results |
| --- | --- |
| 基距、曲柄、连杆 · Base, crank, rod | 100, 32, 80 mm |
| 齿轮 · Both trains | 20 → 60, module 0.8 mm, center 32 mm |
| 电机速度上界 · Motor speed bounds | 25.621 / 10.709 rpm |
| 电机行程上界 · Motor span bounds | 123.340° / 48.443° |
| 可用转矩 · Available output torque | 2.208 / 1.656 N·m |

## English

The [synthetic request](fivebar.json) specifies three strokes and assumed motor ratings. Four of eight geometries meet the numerical constraints. G001 uses identical trains. G005 requires different ratios. G003 cannot reach the first stroke endpoint with its right arm. The overall result is UNVERIFIED with exit code 3. Raising the required left output torque to 3 N·m in the Python example eliminates all designs and gives FAIL with exit code 1.

**Design domain and inputs**

- Use schema 1 and model fivebar. Identify sources for geometry, duty and ratings in source. Set basis to assumed if any inputs are assumptions. Use documented only with complete evidence and check its authenticity separately. Supply all fields in the [example](fivebar.json). Coordinates and lengths use mm.
- Revolute joints A=(0,0) and B=(base,0) support equal cranks of radius r ending at C and D. Equal rods of length l meet at P. Give 2 to 65 tip locations in points_mm and one positive duration per stroke in durations_s. Repeated locations denote dwell. At least one stroke must move. Each straight stroke starts and ends at rest using the quintic law above. The steps field sets equal time intervals per stroke. Shared endpoints appear once.
- Search the Cartesian product of base_mm, crank_mm, rod_mm and elbows in geometry. Each left/right pair contains integers +1 for counterclockwise or −1 for clockwise relative to the pivot-to-tip ray. Keep both signs throughout the path. Angles run counterclockwise from +X and unwrap across ±180°. Require the absolute sines at both elbows and between the two rods to be at least min_sine.
- Supply module_mm, motor pinion and crank wheel tooth counts, and a common forward efficiency in gears. Use unshifted 20° full-depth spur gears with unit addendum coefficient. Require both tooth counts ≥ 2/sin²20° and transverse contact ratio ≥ 1. Place pinions outboard on the line through A and B. The two wheel tip circles must remain strictly separate. Both tip fields report diameters. Check shaft and hub fit, backlash, bending strength, reverse drive and packaging separately.
- For left and right axes, specify an inclusive center distance range, absolute motor speed limit, rated motor torque, permitted motor angle span and required crank torque. Assume rated torque is available up to the speed limit. Span is the full unwrapped maximum minus minimum. Motor angles start at zero. The caller supplies required torque and must check inertia and impact independently.

**Reading the result**

For each geometry inspect the first kinematic failure or unresolved location. Segment and axis indices start at zero. The fraction field refers to geometric progress, u to normalized time. Decimal rational checks at both endpoints and the closest point on each chord catch reach failures and serial singularities. The signed area selects one forward intersection of the two elbow circles. Each frame reports the largest forward tip error or rod length error as residual_mm. A sign reversal or parallel singularity rejects the candidate.

The bounds start with 64 equal time intervals per stroke, independently of the output frames. Refine when the parallel margin cannot be confirmed using the bounds above. Apply a 1e−10 numerical guard to the parallel sine. Unresolved intervals at time width 2⁻²⁰ or after 4096 interval checks remain UNVERIFIED. This floating-point engineering screen has no formal rounding proof. A measured numerical sample over a drive limit fails. An upper bound within the limit passes. A straddling range remains unresolved. Read options for the per-axis screens and drives for the chosen pair. Prefer fewer train variants, then fewer total teeth, then the left and right module and tooth counts.

Only passing geometries appear in technical_matches. Course mode removes top-level prices before conversion and ranks feasible solutions by train variety, total tooth count and candidate index. Engineering mode selects a technical reference by decreasing minimum sine bound, then index. Safety and manufacturing remain unchecked. This operation accepts no engineering quotes and makes no purchasing recommendation. The calling agent must check remaining constraints before comparing documented, available offers. Assumptions or engineering mode keep a numerical pass UNVERIFIED. Collision, hardware and safety release are outside scope.

## 约束与返回 · Limits and exit codes

| 字段 · Field | 范围 · Range |
| --- | --- |
| points_mm, durations_s, steps | ±100000 mm, 0.001…10000 s, 2…256 intervals |
| base_mm, crank_mm, rod_mm, min_sine | 0.01…100000 mm, 0.0001…1 for min_sine |
| module_mm, pinion, wheel, efficiency | 0.01…100 mm, 3…1000 integer teeth, 0.001…1 |
| center_mm, motor_rpm, motor_Nm, motor_travel_deg, required_Nm | 0…10⁶ mm for centers, 10⁻⁶…10⁹ for other ratings in the indicated units |
| 搜索量 · Search size | Geometry count G ≤ 128, meshes per axis M ≤ 128, GM ≤ 4096, G × (1 + strokes × steps) ≤ 50000 |
| 0 · PASS | 课设有依据且通过 · Documented course screen passes |
| 1 · FAIL | 无可行或未决项 · Every candidate rejected |
| 2 · ERROR | 输入不合法 · Invalid request |
| 3 · UNVERIFIED | 假设、工程待验或未决 · Assumed inputs, engineering review or unresolved limits |
