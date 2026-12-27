# 两级平行轴斜齿减速器 · Two-stage helical reducer

## 复算与改版

从项目根执行。第一条与第二条只用标准库，实体和 STEP 需要 [OCP 8](../../docs/solid.md)。每次 build 用新目录。保留首次输出的 manifest_sha256，复验时替换下例的 HASH。

~~~text
python -B -m mechrunbook gearbox tools
python -B -m mechrunbook gearbox layout examples/gearbox/reducer.json
python -B -m mechrunbook gearbox build examples/gearbox/reducer.json --out work/g1
python -B -m mechrunbook gearbox verify work/g1 --expect-sha256 HASH
python -B -m mechrunbook gearbox build examples/gearbox/short-shim.json --out work/g0
python -B -m mechrunbook gearbox build examples/gearbox/flange.json --out work/g2
~~~

- [R1 脚座](reducer.json) 是 3 kW、1440 r/min 的布置例。输出转速 160 r/min，名义输出转矩约 168.47 N·m。精简档齿轮止于分度圆，不能用于齿面、质量或侧隙判断。
- [R0 端盖干涉](short-shim.json) 取 0.15 mm 调整片，右盖止口伸出 0.30 mm。三处重叠均须保留。输入功率单改为 7.5 kW 时，以 R1 其余条件初筛，二级齿根代理值也会超限。
- [R2 法兰](flange.json) 联改功率、比值、两级中心距、螺旋角和安装面。详细档用左右旋渐开线轮齿、分圈滚珠与密封唇。四孔是法兰面盲螺孔名义包络，脚座为四个通孔。

Python 可直接用同一 JSON 对象。layout 返回轴线、齿轮、零件、安装孔、转速与反力。build 另含静态筛查、读回测量和清单摘要。省略 out 时仍执行完整构建。verify 在内存重建逐字节比较。复算已知失败时，verified 为 true 仍保留 FAIL。

~~~python
import json
from pathlib import Path
from mechrunbook import gearbox

q = json.loads(Path("examples/gearbox/reducer.json").read_bytes())
p = gearbox.layout(q)
r = gearbox.build(q, out="work/g3")
v = gearbox.verify("work/g3", expect_sha256=r["manifest_sha256"])
print(v["status"], p["ratio"], v["geometry"]["interference_mm3"])
~~~

### 输入与判据

| 字段 | 范围与约定 |
| --- | --- |
| revision、detail、mount | 版次为 1 至 40 位 ASCII 字母数字及点、下划线、连字符，以字母或数字开头。compact 或 detailed。foot 或 flange |
| power_kw、input_rpm | 0.05 至 60 kW，100 至 5000 r/min，正向输入 |
| teeth | 两对整数齿数，主动 18 至 40，从动 20 至 96，逐级减速 |
| centres_mm、helix_deg | 两级中心距各 70 至 300 mm，螺旋角绝对值各 5 至 30° |
| 可选 schema、efficiency、face_width_mm、float_shim_mm | 模式 1。每级效率 0.8 至 1，默认 0.97。齿宽每级 16 至 60 mm，省略时自动定宽。右端垫片 0.1 至 2 mm，默认 0.6 |

工程假设可在 result.json 核对。设计域内组合仍须满足部件库的成形限制。法向压力角 20°，零变位。中心距 a、齿数 p 和 w 决定法向模数 mn = 2a cos β / (p+w)。未指定采购模数。绝对值转矩驱动轴径，功率和模数驱动默认齿宽。图纸接入读取 assembly.json 的世界坐标与 bom.csv 的同名实例。每行数量 1，多体轴承按一件列出。spec_sha256 绑定 detail、spec 与追加 drill 数组。输入摘要使用 api.digest 对 JSON 值编码，文件摘要另在 manifest.json。

轴线沿 +Z，Y 向上，输入至输出沿 +X 排列。两级主动轮分别右旋和左旋，从动轮反手。主动齿中心在 +X，对轮齿槽中心在 −X，齿相取齿宽中面。轴向分力偏心产生的弯矩计入左右支反力。左端定位，右端浮动，允许游隙 0.1 至 0.6 mm。承载力、寿命和加工精度均待核。

按实际安装方向先装两侧键与齿轮，隔套和轴承从端部推到位，以开槽圆螺母锁紧。三轴啮合成组下放至下箱，用销复位上箱，螺栓紧固，再装调整片、端盖和密封，最后装外伸端键。检修先卸载、脱开外部联接并放油，拆外键和端盖，移除合箱螺栓及定位销，上提上箱后将三根轴成组取出。轴向推压不得经滚珠传力。注油塞有横向通气孔，前壁设油窗与低位泄油塞。此处仅给名义结构和拆装意图，工具可达、真实装入路径、防尘、泄漏、甩油、润滑分配和热平衡需另验。

### 离线证据边界

SOLVED 与退出码 0 表示完成所列计算。FAIL 为超限或穿透，退出码 1。输入或证据错误为 2，待核状态为 3。原生未运行，工程始终 UNVERIFIED，无制造或安全放行。检查装配 STEP 的实例名、实体数、拓扑、位置、体积、支承孔、端盖孔、安装孔及轴向材料探点。先用包围盒排除各实例对，再对候选实体求交。只在此静态相位筛查，不能证明连续啮合或公差条件下无碰撞。下节给出计算式及假定阈值。

## English guide and calculation basis

Run the commands above from the source root. Discovery and layout need no geometry kernel. Build and verify use OCP 8. Use a new output directory for each revision and retain the returned manifest_sha256 independently. The Python example exposes the same operations. A successful replay preserves any failed engineering screen. Only locally generated STEP bytes enter the reader during verification. The engine also checks the exact package inventory and all file contents.

Use the eight required fields shown in reducer.json. Specify an ASCII revision token of at most 40 characters, a compact or detailed model, and foot or flange mounting. Power spans 0.05–60 kW and input speed 100–5000 rpm. Each reducing pair has 18–40 pinion teeth and 20–96 wheel teeth. Give two centres in 70–300 mm and two positive helix magnitudes in 5–30 degrees. Optional fields are schema 1, two efficiencies of 0.8–1 (default 0.97), two face widths of 16–60 mm (otherwise sized automatically), and a floating-end shim of 0.1–2 mm (default 0.6). A keyway entering a root circle or excessive twist is invalid even within these ranges. The synthetic stock sizes and thresholds do not imply a standard series or rating.

- For pinion and wheel counts p and w, signed speed n changes by −p/w. Shaft power P in kW falls by the stated efficiency factor. Signed transmitted torque T = 30000 P / (π n) in N·m. Losses act as drag couples on the driven shafts. The pinion pitch radius r = ap/(p+w) in mm. Normal module mn = 2a cos β/(p+w), with zero shift and 20° normal pressure angle.
- Let f = 1000 T/r in N. The pinion force at +r on X is [−|f| tan(20°)/cos β, −f, h f tan β]. Hand h is +1 on stage one and −1 on stage two. The wheel sees the opposite force at −R. Solve support equilibrium with each axial force at its actual radial offset, including the couple −x Fz about Y. The left bearing carries thrust. No external pulley loads, weight, shocks or shaft deflection are included.
- For face width b, screen |f|/(0.30 mn b) against a **hypothetical** 150 MPa tooth-root limit. The 0.30 coefficient is a fixed proxy. Require transverse and total contact ratios of at least 1 and 1.2. Evaluate bending at both sides of pitch couples. At nominal journal diameter d, use σ = 32 M/(πd³) + 4 Σ|Fz|/(πd²) and τ = 16 Tmax/(πd³), with moments in N·mm. Screen √(σ²+3τ²) against 120 MPa. Key shear and projected contact proxies use 90 and 200 MPa. See result.json for forces and margins by case. These assumed limits do not establish tooth contact strength, fatigue, keyway concentration, bearing life or shaft-end capacity.
- The split plane is Y = 0. The shafts point along +Z. A slotted nut and spacers clamp each inner race. Recessed seat ends keep the clamp load off the steps. The left cover locates the outer ring, while the right shim minus the 0.30 mm spigot sets 0.1–0.6 mm of desired free movement. Fit gears and keys from opposite ends, seat the bearings, and lower the meshed set into the lower case. Locate the upper case on its dowels before fitting caps, seals and finally the exposed keys. Remove couplings, oil, outer keys, caps, fasteners and pins before lifting the upper half and the rotor set. Tool paths, fits, seals and splash distribution remain unverified.
- R1 uses pitch cylinders. R0 intentionally overlaps the three right covers with their bearings. R2 has helical involute flanks and revised centres, ratio, power and mounting. Compare assembly.json with bom.csv by id and STEP by product name, never by import sequence. A bearing may have multiple products. The geometric input digest covers detail, spec and drill. The layout uses millimetres, degrees and world axes. The reader checks named solids, volume, centroid, bounds, bore locations and axial section probes. Static inter-instance common volumes over 10⁻⁶ mm³ count as interference after bounding-box rejection at 10⁻⁸ mm. A single pose gives no continuous contact or tolerance guarantee.

Exit codes are 0 for completed calculation, 1 for a failed screen, 2 for input or evidence errors and 3 for an unverified run. Engineering status remains UNVERIFIED. No native motion, physical qualification, manufacturing or safety release is supplied.
