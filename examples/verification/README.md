# 圆轴选型与全行程间隙 · Shaft selection and swept clearance

[中文](#本机复算) · [English](#local-replay)

[深沟球轴承选型与替代 · Radial bearing selection and alternatives](bearings.md)

[旋转轴、支反力和受压立柱 · Rotating span, reactions and compression posts](span.md)

直线行程两端请用 [`verification clearance INPUT`](clearance.md) 或 `mechrunbook.verification.clearance(request)`。有伺服轴实测证据时可直接[复核限位和端面](../sw/axis/stroke.md)。下文介绍圆轴和圆盘。

For linear stops, see [axial clearance](clearance.md) or [replay a recorded axis](../sw/axis/stroke.md). The sections below cover shafts and disks.

## 本机复算

在源码根目录用 Python 3.12 执行。每条命令只将一份 JSON 写到标准输出，输入路径可用 `-` 从标准输入代替。仅使用标准库。

~~~sh
python -B -m mechrunbook.verification tools
python -B -m mechrunbook.verification run examples/verification/engineering.json
python -B -m mechrunbook.verification run examples/verification/course.json
python -B -m mechrunbook.verification run examples/verification/impossible.json
python -B -m mechrunbook.verification sweep examples/verification/crossing.json
python -B -S -m unittest tests.test_verification
~~~

| 输入 | 预期结果 | 复核重点 |
| --- | --- | --- |
| [工程示例](engineering.json) | PASS / 0，R20 | R16 疲劳等超限，R26 间隙不足。R20 与 R24 均满足要求，R20 全包报价较低 |
| [课设示例](course.json) | PASS / 0，R24 | 换材料、轴长、轨迹和载荷。R24 满足约束且工序少于 R20 |
| [无解示例](impossible.json) | FAIL / 1，推荐为空 | 挠度上限 0.01 mm，所有方案均超限 |
| [中途相撞](crossing.json) | FAIL / 1，OVERLAP | 起终点均分离，两圆心在 400/3 ms 重合，间隙为 −2 mm |

Python 入口为 `mechrunbook.verification.solve(request)` 和 `sweep(request)`。按示例的字段、单位和模型传入完整字典。非法、缺失、重复 JSON 键、未声明字段或不支持的模型使 CLI 返回 ERROR / 2。输入上限 1 MiB，CLI 拒绝转换后十进制数值改变的浮点输入。ID 和来源为 1 至 64 位 ASCII 标识，首位为字母或数字，其余可加点、连字符、下划线。所有示例和来源均为合成数据。程序不核实真实证书、供货、工艺能力、价格或试验结果，始终返回 `engineering_release=false`。

### 怎样判定全行程

`sweep` 检查 2 至 32 个平面圆盘的所有两两组合。每个圆盘给出固定半径和一组与 `time_ms` 一一对应的 `xy_mm` 圆心。时间严格递增，共 2 至 256 个同步节点。模型定义相邻节点间为匀速直线运动，允许停留。要使用不同时间网格，先取节点并集并在各自直线段内插值。

逐段取两圆心的相对位置 r 和相对增量 v。令 u 为 −(r·v)/(v·v) 截至区间 [0,1]，当 v 为零时取 u=0。比较每段的 |r+u v|²，取最小值和最早时刻。用输入十进制数的有理数进行计算，`exact_time_ms`、`exact_distance_sq_mm2` 和 `exact_required_sq_mm2` 给出复核用分数，段号从 0 开始。中心距必须大于两半径之和，并至少达到两半径之和加 `clearance_mm`。相交、相切、净空不足分别返回 OVERLAP、TOUCH、SHORTFALL。要求净空为零时仍不允许接触。

全程结论仅覆盖声明的平面圆盘与分段直线路径。用圆盘包围真实零件时要证明投影始终在圆内，包围圆相交可能属于保守拒绝。实际曲线运动离散后直接连线不能证明原曲线安全。此工具不验证任意三维 CAD 表面、滚动接触、关节约束或动态跟随误差。

### 圆轴载荷与寿命

`run` 对 1 至 64 个方案分别校核。轴沿 Z 向，一端固支，另一端施加拉力 F、两个有符号的端弯矩 Mx 和 My、扭矩 T。各量均在材料坐标系中给出。每个载荷块包含一对同步线性往复端值 a、b 和已计数的完整循环数。最多 64 组。用户应将过渡循环计入谱内。程序不从原始时序识别循环。模型假定均匀光滑实心圆轴、各向同性、线弹性、小变形和准静态载荷。它不涵盖轴向压力、横向力、键槽、缺口、旋转动力学、塑性、多轴非比例疲劳或残余应力。

最小直径 d 用于应力、疲劳、挠度和扭角，最大直径用于毛坯和间隙。公式中的长度用 mm，载荷用 N 与 N·mm，应力和弹性模量用 MPa，扭角计算用弧度，输出为度。

~~~text
M = sqrt(Mx² + My²)            I = π d⁴/64, J = 2 I, G = E/[2(1+ν)]
σ = 4 |F|/(π d²) + 32 M/(π d³)
τ = 16 |T|/(π d³)             V = sqrt(σ² + 3 τ²)
δ = M L²/(2 E I)              θ = |T| L/(G J)
Vm = V((a+b)/2)               Va = V((b-a)/2)
S = Va/(1 − Vm/Su)            D = Σ ni/Ni
~~~

- 端点的最大 von Mises 包络 V 应不超过屈服强度除以 `yield_factor`，挠度和扭角各按上限判断。同步线性载荷下这些凸函数的上界在端点取得。
- 先对载荷分量取均值和半差，再分别求周向应力包络 Vm 和 Va。峰位可能不同。用二者与极限强度 Su 做修正 Goodman 筛选。均值不低于 Su 且交变幅值非零时拒绝。零幅值块只做静态校核，损伤为零。
- `material.sn` 输入 2 至 64 个完全反复的 [失效循环数, 等效应力幅 MPa] 点，循环数严格增加，应力幅严格减小。使用前应提供适用于该尺寸、表面和环境的数据。在双对数坐标内插值。高于曲线最高幅值时拒绝，低于最低非零幅值数据点时只计末点寿命。在幅值低端采用寿命随幅值降低不减少的假设。
- Miner 损伤 D 须不超过 `max_damage` 且限值至多为 1。以报告的每组寿命做分数求和。应力、变形和插值使用双精度。正损伤下 `spectra_to_unit_damage` 和 `spectra_to_limit` 分别给出达到 D=1 及指定限值的载荷谱等效重复次数。失效曲线不可用或总损伤为零时重复次数为空。结果用于所给材料与载荷模型的筛选，不代表保证寿命。

工程示例 R20 的 d=19.95 mm，第一组弯矩合力矩为 50,000 N·mm，峰值 V≈98.7396 MPa，S≈97.7534 MPa。S 在 160 MPa 和 95 MPa 两点之间，对应 N≈881,439 次。第二组按末点上限计入 10,000,000 次。D≈120000/881439+240000/10000000≈0.160141，低于上限 0.5。

### 工艺、运动和排序

- 每种方案给出直径及对称半公差、毛坯直径、表面粗糙度 Ra 和工序数。公差带须在设计范围内，毛坯要覆盖上偏差。校核 `process` 声明的长度、毛坯、最小可实现半公差和 Ra 下限，同时检查设计的 Ra 上限。
- `motion` 将名为 `shaft` 的圆盘与 1 至 31 个障碍圆盘一起校核。其半径取最大直径的一半加 `radius_allowance_mm`。这项给定余量至少要覆盖最大挠度，另应由使用者计入定位、轨迹误差等。障碍之间也要互相通过。
- 仅在全部校核通过后比较方案。工程模式需要 `prices.source` 及每个候选的正整数全包单价 `unit_fen`，单位为人民币分，按每件总价由低到高排。课设模式先移除整段 `prices`。课设排序和工程同价时的排序均按给定工序数、名义直径、ID 依次升序。输入缺少报价不能按免费处理。

## Local replay

Run the commands at the top from the source root with Python 3.12. Each command prints one JSON object except the test invocation. Use `-` for stdin. The Python functions are `mechrunbook.verification.solve(request)` and `sweep(request)`. Use the linked JSON examples as complete field and unit templates. Unknown or missing fields, duplicate JSON keys, unsupported models and invalid numbers return ERROR / 2. The CLI accepts up to 1 MiB and rejects floating-point literals whose decimal values change on conversion. Identifiers and source references use 1–64 ASCII letters, digits, dots, hyphens or underscores, starting with a letter or digit.

| Case | Expected | Interpretation |
| --- | --- | --- |
| engineering | PASS / 0, R20 | R16 fails fatigue among other checks and R26 lacks clearance. R20 costs less than the other feasible candidate R24 |
| course | PASS / 0, R24 | A different material, span, motion and load favor R24 with fewer operations than R20 |
| impossible | FAIL / 1, no selection | Every shaft exceeds the 0.01 mm deflection limit |
| crossing | FAIL / 1, OVERLAP | Both endpoints are clear. The centers coincide at 400/3 ms, giving a gap of −2 mm |

### Clearance over the complete path

Supply 2–32 constant-radius disks and 2–256 strictly increasing common time knots in ms. Supply one center per knot per disk in mm. Motion is affine between knots, including stationary segments. For each pair and interval, project the origin onto the relative center segment. With initial offset r and relative displacement v, clamp −(r·v)/(v·v) to [0,1], using zero for stationary relative motion. Keep the earliest minimum. The algorithm uses rational arithmetic on the supplied decimal values. The exact time and squared distances are fractions. Segment numbering starts at zero. Contact fails even with zero requested clearance. A positive clearance requirement allows equality. OVERLAP, TOUCH and SHORTFALL distinguish penetration, tangency and a smaller positive gap.

This guarantee covers the declared planar disks and piecewise linear paths. To bound real parts, justify continuous containment inside each projected disk. Envelopes may produce conservative rejections. Chords through samples of curved motion do not certify the original path. Arbitrary CAD surfaces, dynamic tracking and allowed rolling contact are outside scope.

### Load and fatigue model

Use the equations above, with N, mm, MPa and N·mm. The uniform smooth solid shaft has a fixed end and a free end along Z. Supply tensile force F, signed bending couples Mx and My and torque T in material coordinates. Each of up to 64 counted blocks describes synchronous linear reversal between load vectors a and b. Include transitions in the counts. This is a small-deflection, linear elastic, isotropic and quasi-static screen. Compression, transverse forces, notches, plasticity, rotordynamics, residual stress, raw history counting and nonproportional multiaxial fatigue need separate analyses.

Use minimum diameter for section calculations. The convex von Mises envelope V, bending deflection and absolute twist peak at the load endpoints. Require V ≤ yield strength divided by the specified factor. Compare tip deflection in mm and twist in degrees with the specified limits. Compute mean and alternating load components before taking their separate circumferential stress envelopes. Maxima can occur at different points. Apply modified Goodman with ultimate strength Su. Reject a nonzero amplitude when Vm ≥ Su. Static-only blocks have zero fatigue damage.

Provide 2–64 fully reversed [cycles to failure, equivalent stress amplitude in MPa] points, with strictly increasing life and decreasing amplitude. Use material data appropriate to the surface, size and environment. Interpolate in log-log space. Reject amplitudes above the curve. Below its lowest amplitude credit only the final tested life, assuming life does not decrease at lower amplitude. Sum Miner ratios from the reported lives as fractions. Stresses, deflections and interpolation use double precision. Require D ≤ the supplied damage limit ≤ 1. Equivalent repetitions to unit damage and to the specified limit are undefined for zero damage or unavailable life.

For R20, the minimum diameter is 19.95 mm and the first bending couple magnitude is 50,000 N·mm. Peak V is approximately 98.7396 MPa. The first corrected amplitude of 97.7534 MPa gives about 881,439 cycles between the 160 and 95 MPa anchors. The second block uses the 10,000,000-cycle bound. The sum is approximately 0.160141 against 0.5.

### Selection and assumptions

Check 1–64 candidates. Require the full symmetric diameter tolerance band inside the design range, enough blank stock for its upper bound, and compliance with declared length, blank size, half-band and Ra process capabilities and design Ra limit. For motion, use radius equal to half the maximum diameter plus the supplied allowance. The allowance must cover peak bending. Include any positioning and trajectory errors when specifying it. Test all disk pairs, including the 1–31 obstacles against one another. Disk ID `shaft` is reserved.

Rank feasible designs only. Engineering mode requires a source and a positive all-in quote per candidate in integer CNY fen, lowest first. Course mode discards `prices` before evaluation. Course priority and engineering ties use ascending supplied operation count, nominal diameter and ID. All examples use synthetic data. Certificates, capacity, quotations, field performance and safety remain unverified. No output grants engineering release.
