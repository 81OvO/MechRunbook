# 直线冲击、回弹与重复损伤 / Guided impact and repeated damage

```sh
python -B -m mechrunbook impact tools
python -B -m mechrunbook impact solve examples/impact/stop.json
```

```python
import json
from pathlib import Path
from mechrunbook.impact import solve

q = json.loads(Path("examples/impact/stop.json").read_bytes())
result = solve(q)
assert result["events"]["ending"] == "SEPARATED"
assert result["screening_status"] == "PASS"
assert result["status"] == "UNVERIFIED"
```

## 读数与修改

[示例](stop.json)是假设工况和合成材料曲线。质量 3 kg 的滑块以 200 mm/s 通过 1 mm 间隙后撞击弹性挡块。首次接触约在 5.013 ms，最大压缩 0.835 mm，最大接触反力 129.18 N，最大梁根弯曲应力 161.20 MPa，首次分离约在 18.873 ms，回弹速率 182.62 mm/s。指定 100 万次复位冲击，估算累积损伤约 0.130。将 `cycles` 改为 1000 万次，累积损伤约 1.301，超过上限 0.8。修改厚度后需重新积分，刚度、碰撞力、应力和寿命都会改变。

* 输入采用 `schema=1`。按例填写来源、质量、初速、初始间隙、带符号的恒定驱动力、法向力、动静摩擦系数、导轨黏性系数、压缩阻尼、梁几何与材料。初速为正，速度沿冲向挡块为正。负驱动力是全程反向的外力。动摩擦系数不得高于静摩擦系数。CLI 可用 `-` 从标准输入读取。
* `history` 记录细步长轨迹。时间用 s，位移、速度用 mm、mm/s，加速度用 m/s²，力用 N，应力用 MPa。`x_mm` 从初始位置计。力的正负号按运动轴，接触反力列给出反向作用力的非负大小。相同时间的相邻记录保留事件两侧状态。长时程按 `history_stride` 抽样，并保留事件和峰值候选。峰值加速度取绝对值，回弹速率为首次分离时的速率。
* 设计要求为一次完整接触和分离。`NO_CONTACT` 表示触碰前停止，`STUCK` 表示最大压缩时静摩擦可保持，`NO_RELEASE` 表示卸载未分离即停止。上述情形收敛后按事件失败计。`HORIZON` 表示时间窗不足，需延长时窗。未完成冲击不推算寿命。即使设计未通过，也保留已算出的时程、失败和待核项。
* 退出 0 表示目录或完整模型通过，1 为已确认的模型内失败，2 为输入错误，3 为 UNVERIFIED。检查 `status`、`screening_status`、`failed`、`pending` 和 `assumptions`。任一来源为 assumed 时，筛查通过仍是 UNVERIFIED。无材料曲线时显式设置 `fatigue=null`。即使资料标为 documented，仍须单独核实来源、校准和现场安全，工具不作放行。

## 计算范围

按米和秒积分。接触压缩量 δ 为位置超出间隙的部分。矩形梁长 L、宽 b、弯曲厚度 h，弯曲刚度采用 E b h³ / (4 L³)。接触时弹簧力为 kδ，仅压缩时并联阻尼力为 c v。卸载时阻尼关闭，分离后无拉力。阻尼器载荷经独立支路传递，梁根应力使用 6 kδ L / (b h²)。动摩擦与滑动方向相反，导轨黏阻为速度乘负的黏性系数。静止时按剩余力与静摩擦上限判断能否反向启动。

时间积分采用四阶 Runge–Kutta，在触碰、速度过零和分离处用二分法定位事件，分别处理各段的受力。反力或加速度极值可能早于最大压缩，另定位其导数过零处。初始动能加外力做功，减当前动能、弹性能和三类耗散，得到能量残差。相对残差按初始动能加外力功绝对值归一，取各积分步最大值。步长与半步长均受 `energy_tol` 约束。事件时间、峰值和有效疲劳损伤的相对变化按 `relative_tol` 检查。粗步长乘以固有角频率与总黏性阻尼质量比之和须不超过 0.4，粗步数上限 100000。超出步长条件时返回建议上界，未计算的量留空。独立无损极限算例沿用同一质量、刚度及初速，核对压缩 v₀/ω、力峰 k v₀/ω、分离时间 π/ω 和回弹 v₀，其中 ω = √(k/m)。该对照仅验证无损极限。

疲劳假设每次从零应力到峰值再回零，独立复位后等幅重复。应力幅与均值均为峰值一半。用 Goodman 修正为全反复等效幅 S = σₐ / (1 − σₘ/Sᵤ)。输入 `slope` 为正指数 p，寿命为 Nᵣ (Sᵣ/S)ᵖ，Miner 损伤为指定循环数除以该寿命。超出输入幅值区间不外推。长厚比小于 10、压缩超过梁长 5% 或触及屈服均不作寿命估计。另按给定屈服安全系数核应力。上述阈值属于本模型适用性筛查。该模型忽略梁自身惯性、高阶振型、局部接触应力、塑性、间隙偏心、温升和多次反弹。实际挡块需按真实边界、阻尼器传力路径和材料疲劳数据重新确认。

## English reference

The example is synthetic. A 3 kg slide approaches at 200 mm/s across a 1 mm gap. Contact starts near 5.013 ms. Peak compression is 0.835 mm, reaction 129.18 N and root bending stress 161.20 MPa. Release occurs near 18.873 ms at 182.62 mm/s rebound speed. Estimated damage is 0.130 for one million identical strikes. At ten million strikes damage exceeds the specified limit of 0.8. A thickness change alters stiffness, impact force and fatigue together.

Use the example as a closed schema. Supply a positive initial speed, constant signed drive, normal force, kinetic and static coefficients, viscous guide drag, compression damper and rectangular cantilever data. Positive motion is toward the stop. Set `fatigue` to null if the curve is unknown. Pass `-` to read JSON from stdin. The fine history uses seconds, mm, mm/s, m/s², N and MPa. Travel starts at zero. Reaction is a nonnegative magnitude. Repeated times preserve both sides of a switch. Long histories use the reported stride with extra event and extremum samples.

The SI model uses a massless end-loaded cantilever with stiffness E b h³ / (4 L³). Beyond the gap, force is kδ plus c v during compression. A separate parallel damper carries its own load and disengages for unloading. Root stress is 6 kδ L / (b h²). Sliding friction reverses with direction. Static friction can prevent a reversal. The event sequence ends at first separation or the first failed motion segment. Stopping short, sticking or reversing before release fails the complete-stroke requirement. A truncated or unresolved stroke cannot pass.

Fourth-order Runge–Kutta integration splits the trajectory at located boundaries, velocity zeros and phase changes. Interior reaction and acceleration extrema are checked separately. Energy closure includes initial and current kinetic energy, signed drive work, spring storage, dry friction work and both viscous losses. Normalize the residual by initial energy plus absolute drive work. Require closure on both grids and compare events, peaks and valid damage at half step. The coarse step times √(k/m) + (guide drag + damper)/m must be at most 0.4, with up to 100000 coarse steps. A separate lossless test compares compression v₀/ω, force k v₀/ω, duration π/ω and rebound v₀ against the closed form at ω = √(k/m).

One load cycle is zero to peak and back to zero, followed by a full reset. Both mean and amplitude equal half the peak stress. Apply Goodman correction to obtain the equivalent fully reversed amplitude S. Use N = Nᵣ (Sᵣ/S)ᵖ with positive `slope` p and damage equal to requested cycles divided by N. No extrapolation beyond the stated amplitude range. Suppress life estimates after yield, beyond 5% length deflection or below a span-to-thickness ratio of 10. These are screening assumptions. Beam inertia, higher modes, plasticity, local contact stress, misalignment, heating and repeated bounces require separate assessment.

Exit codes are 0 for tools or full model pass, 1 for failure, 2 for input error and 3 for unresolved evidence or assumptions. A passing screen with assumed inputs remains UNVERIFIED. Check measured loads, calibration, damping path and applicable fatigue evidence separately. No manufacturing or safety release.
