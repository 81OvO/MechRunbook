# 五杆动力学与仿真校核 · Five-bar dynamics and simulation checks

~~~sh
python -B -m mechrunbook dynamics tools
python -B -m mechrunbook dynamics fivebar examples/dynamics/fivebar.json
python -B -S -m unittest tests.test_dynamics tests.test_probe
~~~

~~~python
import json
from pathlib import Path
from mechrunbook.dynamics import fivebar

s = json.loads(Path("examples/dynamics/fivebar.json").read_bytes())
r = fivebar(s)
print(r["screening_status"], r["status"], r["failed"], r["unresolved"])
print(r["impact"], r["drives"], r["probe_sample_N"], r["probe"]["force_N"])
for pair in r["clearance"]["pairs"]:
    print(pair["body"], pair["status"], pair["lower_mm"], pair["gap_mm"])
s["probe"]["limit_mm"] = 0.01
print(fivebar(s)["failed"])
~~~

## 中文

[合成示例](fivebar.json) 取[上版综合](../synthesis/README.md)的 G001，重算给定平面运动。冲击峰值落在原始采样点之间。数值筛选通过，输入有假设，整体 UNVERIFIED，退出码 3。将探杆允许挠度收紧至 0.01 mm 后，探杆不满足载荷包络要求，返回 FAIL 和退出码 1。

**按数据来源复算**

1. synthesis 内嵌单组几何与肘形的完整原请求，可保留齿轮备选。工具重算轨迹、奇异裕量和两轴传动。要复用上一版结果，请核对选中传动与几何。上游无法通过数值筛选时以 stop=synthesis 停止。顶层和上游 mode 一致，课设在转换前删除两层 prices。工程报价、采购和放行另审。
2. 顶层 source 说明本轮载荷、限值与障碍依据。任一假设填 basis assumed，证据完整才填 documented。crank_kg、rod_kg 分别为每根均匀细曲柄、连杆的质量，tip_kg 是探杆末端集中质量。rotor_kg_m2 是折算至左右电机轴的惯量。external_N 是作用于末端的固定平面力。水平运动，重力另由支承承担。忽略摩擦、齿隙、弹性反馈、探杆分布质量和偏置产生的面外力矩。
3. impact 可为 null。给出外部滑块沿法向的相对碰前速度、质量、恢复系数、起始时间、持续时间和施加在末端的方向。方向自动归一化，滑块与保持规定轨迹的末端作一维冲量交换。力脉冲采用半正弦。起点、峰值、终点及脉冲内分点加入 frames，另加入各段速度和加速度极值时刻。冲击位置、接触时长与碰撞发生均需外部确认。
4. 比较 drives 中带符号合成转矩的最大绝对值 signed_peak_abs_Nm、分项绝对值和的采样峰值 peak_Nm，以及整段保守上界 upper_Nm。前两者对应 signed_peak_s 和 peak_s。合成采样超额定转矩时 FAIL。整段上界不超限才 PASS。夹在其间保留 UNVERIFIED。转矩采用恒定正驱效率折算，反驱效率、制动再生与热循环另算。
5. 探杆轴线垂直于运动平面，根部固结。probe_sample_N 和 probe_sample_s 给出末端横向需求的采样峰值与时刻。加速度与冲击在极值点之间各沿固定方向单调变化，每个小区间取两者端值的四种组合，以范数最大值包围连续载荷。将全程最大包络 probe.force_N 输入[锥形梁静力有限元](probe.md)。包络超限只说明该设计工况未通过。超过 10⁶ N 不做梁求解，保留原载荷和未决。未计算瞬态波传播、动态放大和局部压痕。

**连续净空**

clearance 中 tip_mm、crank_mm 和 rod_mm 都是半径。每个障碍用固定圆柱投影表示。对末端圆盘与每根曲柄、连杆胶囊逐一检查，接触也算干涉。正的 lower_mm 证明本模型在给定浮点保护带下整段分离。未覆盖机构自碰、齿轮、其他零件或三维装配。

- 末端按十进制有理数算弦上最小距离平方并判定符号，gap_mm 为最小净空。线圆交点通过五次时律二分反解为 contacts 起止时刻，停歇独立处理。
- 胶囊按几何进度细分。肘点位移界为弦长变化除以对应肘正弦绝对值下界，末端位移不大于该界。胶囊中线上任一固定比例点也满足该界。在中点间隙减半区间位移界和浮点保护量，若为正则该区间分离。见证非正即失败。到达 depth 或每对已查约 4096 个位置后停止新细分，其余未能证明分离的区间列入 unresolved。胶囊的 gap_mm 与 t_s 只对应已查最小见证。未决不能作无干涉结论。

## 方程与示例 · Equations and example

P is the moving tip, E an elbow, r and l the crank and rod lengths in m. Unit vectors e and w point along the crank and rod. R rotates 90° counterclockwise. In the following table a and v are tip acceleration and velocity. 各量采用 SI 单位，位置坐标输出 mm。R 为逆时针 90° 旋转，e、w 分别为曲柄和连杆单位向量。

| 项目 · Quantity | 计算 · Calculation |
| --- | --- |
| 末端 · Tip | v = 30u²(1−u)² ΔP/T, a = 60u(1−u)(1−2u) ΔP/T² |
| 角速度 · Angular rates | ω = (w·v)/(r cross(e,w)), β = cross(w,v−rωRe)/l |
| 角加速度 · Angular accelerations | α = (w·a + rω² w·e + lβ²)/(r cross(e,w)), a_E = r(αRe−ω²e), dβ/dt = cross(w,a−a_E)/l |
| 脉冲 · Pulse | J = (1+restitution) mass speed, peak = πJ/(2 duration), F(t) = peak × direction × sin(π(t−start)/duration) during contact |
| 探杆 · Probe | H = m_tip a − F_external − F(t) |
| 每根杆等效惯性 · Equivalent inertia of each rod | B_E = m_rod(2a_E+a)/6, B_P = m_rod(a_E+2a)/6 |
| 虚功 · Virtual work | Solve λ₀w₀ + λ₁w₁ = H + ΣB_P. For each crank, τ = m_crank r²α/3 + r cross(e,B_E+λw). |
| 电机 · Motor | M = −τ/(iη) − J_rotor i α, with i = wheel/pinion |
| 连续界 · Continuous bounds | V = 1.875 ‖ΔP‖/T, A = (10/√3) ‖ΔP‖/T². For minimum absolute elbow sine m, use V/(rm), V/(lm) as angular rate bounds. |

在加速度、等效惯性和虚功式中用三角不等式逐项取界。每个 λ 的绝对值不超过合力上界除以两连杆夹角正弦绝对值下界。均匀杆端点惯性包含质心平动和绕质心转动。测试以质心瞬时功率和角度差分另验。

Apply the triangle inequality through the acceleration, inertia and virtual-work equations. Bound each absolute λ by the resultant force bound divided by the minimum absolute sine between the rods. The endpoint inertia formulation includes translation of the centroid and rotation about it. Tests check instantaneous power using the centroid formulation and independently differentiate angles.

| 示例量 · Example quantity | 结果 · Result |
| --- | --- |
| 冲量、峰值与时刻 · Impulse, peak force and time | 0.01875 N·s, 2.94524 N at 1.837 s |
| 探杆采样及包络 · Sampled and bounded probe force | 3.347007 N, 3.347018 N |
| 左右电机转矩上界 · Left and right motor torque bounds | 0.04313, 0.04318 N·m |
| 探杆有限元 · Probe FEA | 0.053935 mm, 4.29323 MPa |

## English

The [synthetic example](fivebar.json) reuses geometry G001 from [synthesis](../synthesis/README.md). The pulse peak falls between original samples. The numerical screen passes. Assumptions keep the overall status UNVERIFIED with exit code 3. Tightening the probe displacement limit to 0.01 mm rejects the load envelope and gives FAIL with exit code 1.

**Recomputing the study**

1. Embed the original synthesis request for one geometry and elbow pair. Gear alternatives may remain. Check the selected trains and geometry against the intended study after recomputation. An unsuccessful upstream screen stops at synthesis. Both mode fields must match. Course mode removes prices at both levels before conversion. Engineering offers and release require separate review.
2. Identify the basis of loads, limits and obstacles in source. Use assumed for any assumptions and documented only with complete evidence. Supply individual uniform crank and rod masses, a tip point mass, the two motor-side inertias and a constant in-plane external force applied at the tip. Motion is horizontal with separate gravity support. The model neglects friction, backlash, flexibility feedback, distributed probe mass and out-of-plane moments.
3. Set impact to null or specify the normal relative speed, mass, restitution, start, duration and applied direction of an external slider. The model normalizes the direction and assumes one-dimensional momentum exchange with a tip held to its prescribed trajectory. The prescribed half-sine pulse contributes 33 points including start, peak and end. Each stroke includes speed and acceleration extrema. Contact occurrence, location and duration require external evidence.
4. In drives compare signed_peak_abs_Nm, the largest sampled magnitude after combining signed terms, with peak_Nm, the largest sampled sum of magnitudes. Their respective times are signed_peak_s and peak_s. A combined sample above rating fails. The continuous upper_Nm must fit the rating for a pass. Otherwise the result remains UNVERIFIED. The efficiency convention assumes forward drive. Check backdriving, regeneration and thermal duty separately.
5. The probe is clamped perpendicular to the motion plane. Use probe_sample_N and probe_sample_s to locate the sampled peak transverse demand. Between extrema, acceleration and impact each vary monotonically along a fixed direction. At each interval take all four combinations of endpoint values. The largest norm bounds the continuous load. The maximum over all intervals drives [static tapered beam FEA](probe.md) as probe.force_N. Above 10⁶ N the load remains unresolved without a beam result. The screen omits transient wave propagation, dynamic amplification and local indentation.

**Continuous clearance**

All three body dimensions in clearance are radii. Check the tip disk and four moving link capsules against each fixed circular obstacle. Contact counts as interference. A positive lower_mm covers separation in this planar model with numerical guards. Self-contact, gears, other components and full 3D assembly clearance remain outside scope.

- For the tip, exact decimal rational comparisons classify the minimum squared distance on each chord. The minimum gap is gap_mm. Invert the quintic by bisection at the circle intersections for the contact windows. Handle dwell separately.
- Subdivide link motion by geometric progress. Bound elbow displacement by the change in chord distance divided by the minimum absolute elbow sine. This also bounds tip motion and any fixed fractional point along the segment. Subtract the half-interval displacement bound and a numerical guard from midpoint clearance. A positive result certifies that interval. A nonpositive witness fails the pair. Stop new splits at depth or after about 4096 evaluations per pair. List intervals still in doubt in unresolved. Capsule gap_mm and t_s describe the smallest evaluated witness only.

## 输入与退出码 · Inputs and exit codes

| 字段 · Field | 约束 · Range |
| --- | --- |
| schema, model, mode, basis | 1, fivebar, course or engineering, assumed or documented |
| crank_kg, rod_kg, tip_kg, rotor_kg_m2 | 0…10000 kg each, 0…100 kg·m² per motor |
| external_N, direction, center_mm | Each component within ±100000 in the indicated units, nonzero direction |
| impact | 10⁻⁶…10000 kg, 10⁻⁶…1000 m/s, restitution 0…1, duration ≥10⁻⁶ s, full pulse inside the cycle |
| clearance | 1…16 distinct obstacles, radii 10⁻⁶…100000 mm, depth 0…20 |
| 0 · PASS | 有依据的课设通过 · Documented course passes |
| 1 · FAIL | 发现不合格 · Known failure of a check |
| 2 · ERROR | 非法请求 · Invalid request |
| 3 · UNVERIFIED | 有假设、未决或工程待验 · Assumptions, unresolved checks or engineering review |
