# 四站带件转运 / Loaded transfer through four stations

[合成工况](line.json)将进料带、[压力检测工位](../pressline/README.md)、双道光学查件和出料带放在同一时钟和坐标系。上一件出料时下一件进料。释放后，两只探头同步下降并在夹爪空回期间读件。每拍 7.7 s，三个序号最后一个到 24.04875 s 才完成出料确认。分流为 1 OK、2 NG。生产时最小非许可包络间隙 3 mm。[反例](blocked.json)保持要求摘要，入口中段受阻、压头延迟制停越过初触面、X 轴连续额定不足且出料序号不符。

The [synthetic study](line.json) couples an inlet belt, a [pressure station](../pressline/README.md), a twin-head optical check and a discharge belt. The previous ring leaves as the next enters. After release both heads descend while the empty jaws return. Pitch is 7.7 s. The last of three serials clears at 24.04875 s, with one OK and two NG. The minimum nominal non-contact box gap is 3 mm. The [counterexample](blocked.json) keeps the requirement digest. An obstruction lies inside the inlet path, a delayed stop carries the ram past first contact, the X drive fails its continuous rating and a discharge identity disagrees.

## 调用和复算 / Run and replay

~~~console
python -B -S -m mechrunbook transferline tools
python -B -S -m mechrunbook transferline run examples/transferline/blocked.json --out bad
python -B -S -m mechrunbook transferline run examples/transferline/line.json --out trial
python -B -S -m mechrunbook transferline verify trial --expect-sha256 HEX
~~~

~~~python
from pathlib import Path
import json
from mechrunbook import transferline

request = json.loads(Path("examples/transferline/line.json").read_bytes())
report = transferline.run(request)
assert (report["screening_status"], report["status"]) == ("PASS", "UNVERIFIED")
assert report["flow"]["counts"]["NG"] == 2
bundle = transferline.build(request, out="another-trial")
check = transferline.verify("another-trial", expect_sha256=bundle["manifest_sha256"])
assert check["verified"]
~~~

用新目录，另存返回的 `manifest_sha256`，用它替换 HEX。从 `input.json` 重建 `result.json`、六张 CSV 和清单，逐字节比对。省略摘要只检内部一致性。省略 `--out` 得完整 JSON，输入 `-` 可读标准输入。退出码 0 为发现，1 为筛查失败，2 为输入或证据错误，3 为离线结果或缺测。重放一致的失败仍为失败。

Use a fresh directory. Save `manifest_sha256` separately and substitute it for HEX. Verification rebuilds `result.json`, six CSV files and the manifest from `input.json` and compares all bytes. Omitting the pin checks internal consistency only. Omit `--out` for full JSON or use `-` for stdin. Exit codes are 0 for discovery, 1 for a failed screen, 2 for invalid input or evidence and 3 for offline or unresolved results. Reproducing a failure preserves its verdict.

## 输入、交接与时序 / Input, custody and timing

使用样例全部字段，整数 `schema=1`，CLI 输入上限 1 MiB。沿用 `station` 的版本号、上游摘要、单位和工装坐标。输送 X 沿进料方向、Y 朝 OK、Z 向上。若进料沿工装 Y，则输送坐标 (x,y,z) 对应工装 (−y,x,z)。单位 mm、s、kg、N、MPa、J、W、N·m、kg·m²、rpm、NL/min 见后缀。要求摘要含两层 `requirements`。全请求摘要还绑定设备参数、信号、时序和能力。上游文件身份由调用方另核。

Use the exact example fields and integer `schema=1`. CLI input is limited to 1 MiB. The nested station supplies revision, upstream digest, units and fixture convention. Transport X follows feed, Y points to OK and Z points up. With fixture Y feed, transport (x,y,z) maps to fixture (−y,x,z). Suffixes use mm, s, kg, N, MPa, J, W, N·m, kg·m², rpm and NL/min. The requirement digest covers both `requirements` objects. The input digest also binds equipment, signals, timing and capabilities. Check upstream files separately.

1. **S1 与 S4。** 设工位半程 P，分料横距 L。S1 自 X=−P−inlet_mm 到 −P，本件居中。S4 上一件在 Y=±L，自 +P 到 +P+outlet_mm。S1 稳定与 S4 清空确认都须在分度窗内完成。输送带顶面按平齐台面处理。按最大加速度或制动减速度核静摩擦与倾覆。
   
   **Inlet and outlet.** For pitch distance P and lane offset L, S1 brings centered stock from X=−P−inlet_mm to −P. S4 takes the previous ring at Y=±L from +P to +P+outlet_mm. Inlet settling and outlet confirmation must fit the index window. Belt tops are flush deck extensions. Peak acceleration and braking govern traction and tip checks.
2. **S2 与 S3。** 分度窗后按原工位的三角或梯形轨迹执行。压力限初触位姿，另核扣公差后的行程余量。释放后按延时启动 S3，共轴探头中心相对 +P 进一步沿 +X 偏移 `probe_offset_mm`。光斑直径 `spot_mm` 必须完整落在环面。读完、退回和确认与 S2 复位均须赶上同步屏障。负向分流只镜像运动横坐标。
   
   **Press and scanner.** The station runs triangular or trapezoidal profiles after indexing. Pressure uses first-contact geometry with a separate tolerance-adjusted reserve. After jaw release and a delay, S3 moves both probes on one Z axis. Their centers are `probe_offset_mm` farther along X than +P. The entire `spot_mm` diameter must fit the annulus. Reading, retraction, confirmation and S2 reset must precede the barrier. Only the moving lateral coordinates mirror for NG.
3. **交接。** 逐件核 S1、S3、S4 的序号、压力检测分流和出料确认。缺失、出错或超限阻止后续放行。时刻仅为计划。每件在下一拍 S4 出料。缓存按同一去向连续到件，以区间 [到件, 到件+hold_s) 求所需槽数，边界同刻可释放。
   
   **Custody.** Each S1, S3 and S4 identity must agree with the station serial, pressure route and clearance record. Missing, inconsistent or failed checks block further confirmation. Times are scheduled. Each ring leaves through S4 in the next pitch. Required buffer slots assume consecutive arrivals on the same lane and half-open holds [arrival, arrival+hold_s).

## 如何读结果 / Reading the evidence

- `moves.csv` 和 `result.json` 的 `cycle` 提供运动时段、距离与轨迹。每个加速、匀速、减速交界都切段。对四种相邻去向，逐对比较填实外包箱。求每段相对坐标二次式 dᵢ 在 [0,1] 上的 min maxᵢ(|dᵢ|−hᵢ)，hᵢ 为半尺寸和。枚举端点、驻点和带符号分支交点。首、中、末三点用于恢复二次式。检查内点极值。负值表明包络重叠风险，不能解释成真实材料侵入深度。许可贴合仅容 10⁻⁸ mm 浮点误差。工位自身再用环体、圆柱和箱体核查。
  
  `moves.csv` and `cycle` describe travel and timing. Split at every acceleration, cruise and deceleration boundary. Check all four previous/current lane pairs with filled bounding boxes. Minimize maxᵢ(|dᵢ|−hᵢ) over normalized time [0,1] for quadratic relative coordinates dᵢ and summed half extents hᵢ. Three positions recover each polynomial. Check endpoints, stationary points and crossings of the signed branches for interior extrema. Negative gaps flag envelope overlap risk. Their magnitude does not measure material penetration. Intended surface contact permits 10⁻⁸ mm roundoff. The local station also tests annular, cylindrical and box geometry.
- `stops.csv` 按给定段内时间比例注入停车。冻结后续指令，全部运动轴同时响应。延迟期间按持续加速至限速、随后匀速估计，再以恒减速度 b 制停，制动距离 v²/(2b)。检查时间、程序端点和联合停车路径。`clearance.csv` 保留每个分支最小非许可间隙及每个失效对的最坏位置。检修单独按空机、驻停和隔离条件核两脚工具通道、残能和时序。
  
  `stops.csv` injects each specified time fraction. Freeze new commands and respond on every moving axis. Accelerate to the cap during the delay, coast there, then brake at constant b over v²/(2b). Check time, commanded endpoints and simultaneous stopping paths. `clearance.csv` records each branch minimum and each violating pair's worst witness. Service assumes an empty, isolated, parked setup and checks both foot access paths, energy and ordering.
- `drives.csv` 的每轴质量为该级全部平移质量，含下级，不含工件。仅带件段加环质量。每爪一台电机，双探头共轴，双出口共驱。按传动等效半径 r=导程/(2000π) m 计，推力含平动惯性、竖轴重力、运动阻力和工艺反力。移动扭矩取 |F|r/η + |J a/r|，静止升卸压按带符号扭矩线性变化积分平方。全拍均方根对连续额定值，峰值含单独跳闸校核。制动按满载限速消耗动能及不利重力功，另核保持力矩。
  
  `drives.csv` uses total translating mass per stage including downstream stages and excluding the ring. Add stock only when carried. Each jaw has its own motor. Twin probes share one axis and both discharge lanes share one drive. For effective radius r=lead/(2000π) m, thrust includes translation inertia, vertical weight, resistance and process reaction. Moving torque uses |F|r/η + |J a/r|. Squared signed torque integrates across linear stationary pressure ramps. Check full-pitch RMS against the continuous rating and separately check trip torque. Braking absorbs loaded speed-cap energy and adverse gravity work. Check static holding torque too.
- `power.csv` 累加各同步区间的轴功率上界、待机功率、按额定损耗乘扭矩比平方估计的铜损及固定用电，不抵扣回馈。用气包含固定量及开闭爪辅助用气。`trip_peak_W` 另算超压触发时的静态耗电。`flow.csv` 逐件列预定去向和确认时间。压头载荷经环件、桥板、双脚到底架。夹爪只搬运，竖向压测反力为零。
  
  `power.csv` sums coincident shaft bounds, idle demand, assumed rated losses scaled by squared torque ratio and fixed demand, without regeneration credit. Air includes baseline use and an auxiliary allowance during jaw motion. `trip_peak_W` separately estimates stationary supply at the pressure trip. `flow.csv` lists planned dispositions and confirmations. Ram thrust passes through ring, plate and feet into the frame. Transport jaws take zero vertical test reaction.

## 横移中的夹爪驱动 / Jaw loading in transverse travel

Y 向分流时，夹爪丝杆静止仍须出力。以 OK 方向为正，P 为每爪预紧力，m 为环质量，a 为带符号加速度，D 为台面滑动阻力，mⱼ 为单爪平移质量。两爪接触法向为 P ± (ma+D)/2，向内驱动推力还须分别加、减 mⱼa。空爪横向回程仅保留自身惯性项。X 向切向力由爪导向承受。NG 镜像交换两台电机。逐台积分一拍的扭矩平方，按重复同向分流较热电机核连续额定，铜损逐台相加。横移并未让夹爪丝杆产生轴功。Y 驱动的总质量已含两爪。

During Y diversion the stationary jaw screws carry load. Take OK as positive, preload P per jaw, ring mass m, signed acceleration a, deck drag D and moving mass mⱼ per jaw. Contact normals are P ± (ma+D)/2. Add and subtract mⱼa respectively to obtain inward actuator thrust. Empty lateral return retains jaw inertia only. The guides carry transverse X force. NG swaps motor roles. Integrate squared torque separately, check the hotter motor for repeated routing to one lane, and sum both copper losses. The stationary screws contribute zero shaft power. Y stage mass already includes both jaws.

按横移加速和制动减速度的较大值，采用不利摩擦方向，核单爪保持制动器及驱动瞬时能力。短行程延迟期间，速度上界取名义峰速加延迟期增速并受轴限速约束。每个运动段按继续加速或匀速计算响应功率上界，取同期轴之和与名义分段值的较大包络。独立制动器按全速满载吸能，未建模电机再生制动、夹紧弹性冲击和故障反复触发后的温升。

Check both actuator peak and brake holding torque with adverse friction and the larger of Y acceleration and braking deceleration. During a response delay, allow even a short move to reach nominal peak speed plus acceleration times delay, limited by the speed cap. Bound power during continued acceleration or coasting. Sum concurrent per-axis bounds including nominal duty. Independent brakes absorb full-load speed-cap energy. Motor regeneration, elastic clamping impacts and heating from repeated faults are outside the model.

- `rms_by_motor_Nm`、`copper_J`、`supply_bound_J` 分别给各电机均方根、该轴合计一拍铜损与供能上界。`carrier` 给横移时两爪受力和停止时推力界。 Per-motor RMS, combined pitch copper loss and supply bound are separate. The carrier fields expose individual loads and the holding bound.
- `peak_Nm` 和 `shaft_W` 为名义值。`response_Nm`、`response_shaft_W` 和 `power.response_peak_W` 覆盖响应包络。压力跳闸单独判断。 Nominal peaks and shaft power are separate from response bounds and the pressure trip.

在上方 Python 算例中追加以下反例。单看 48 N 预紧力需 0.090946 N·m。横移时名义峰值 0.092819 N·m，制停保持界 0.093291 N·m，驱动和制动都不足。

Append this counterexample to the Python example above. A 48 N preload alone takes 0.090946 N·m. Lateral motion raises nominal peak torque to 0.092819 N·m and the stop holding bound to 0.093291 N·m. Both ratings fail.

~~~python
from copy import deepcopy

weak = deepcopy(request)
weak["motors"]["jaw"].update(peak_Nm=.091, continuous_Nm=.090, brake_Nm=.091)
bad = transferline.run(weak)
assert bad["screening_status"] == "FAIL"
assert {i["channel"] for i in bad["issues"] if i.get("axis") == "jaw"} == {"peak_Nm", "brake_Nm"}
~~~

仅适用于声明的平移、简支、传动、时序及单故障触发条件。探头信号、制动器、热特性、储能与驱动参数均为假设。未核带内机构、供收料边界外设备、真实变形、连接刚度、全部触发时刻、控制器、防护、实机或制造。禁止以此作生产或安全放行。

Scope is limited to the declared translations, simple supports, drives, schedule and individual fault instants. Probe records, brake data, thermal behavior, stored energy and ratings are assumptions. Belt internals, external supply and pickup, physical deformation, joint stiffness, other trigger instants, controls, protection, hardware and manufacturing need separate evidence. No production or safety release.
