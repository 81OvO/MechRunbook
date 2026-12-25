# 旋转简支轴与受压立柱 · Rotating shaft and compression posts

~~~sh
python -B -m mechrunbook verification span examples/verification/span.json
python -B -m mechrunbook verification tools
python -B -S -m unittest tests.test_span
~~~

~~~python
import json
from pathlib import Path
from mechrunbook.verification import span

data = json.loads(Path("examples/verification/span.json").read_bytes())
result = span(data)
print(result["status"], result["cases"][0]["reactions_N"])
data["limits"]["deflection_mm"] = 0.2
print(span(data)["status"])
~~~

## 中文

[合成输入](span.json) 中的尺寸是设计变量，各材料、限值和工况均属假设。数值初筛通过，外层结果为 UNVERIFIED，退出码 3。偏载工况下轴承承受的径向力大小依次为 420、180 N，最大挠度约 0.192151 mm，距左支承约 179.697 mm。居中工况以挠度控制，约 0.259587 mm，剩余裕量 0.040413 mm。上面的第二次 API 调用把限值收紧到 0.2 mm，得到 FAIL。实际设计应保留原限值，修改设计后再复算。

- 逐项填写示例字段，单位为 N、mm、MPa 和整循环。每个来源组的 basis 取 assumed 或 documented，source 填假设说明或可定位的资料与适用条件。混有假设的组按 assumed 处理。工具保留 inputs，列出 assumptions，无法核实文件真伪。材料同一标识的弹性模量和屈服强度必须一致。K 是按实际端部约束给出的有效长度系数，示例取两端铰支的 1。
- 1 至 128 个工况分别代表独立运行方案。理想简支、光滑等截面实心圆轴旋转，单个静止向下点力作用于跨内。两端径向反力大小写入 cases[].reactions_N 的 left、right，等值向下传给各自轴心受压的直实心圆柱。不计自重、支承沉降和局部接触。
- 固定空间方向的弯矩使表面每转经历一次零均值全反复弯曲。reversed_bending_MPa 为适用于实际尺寸、表面、温度及可靠度的应力幅下限，覆盖至 tested_cycles。按较短寿命强度不降低的前提直接沿用该下限。超出试验循环数则不外推。多工况不计算累积损伤。未校核扭矩、缺口、多轴疲劳、动态放大、初弯曲和偏心受压。
- 判据见下表。细长梁初筛限跨径比至少 10、挠跨比至多 0.01。这两项是本模型的适用性保护条件。超出时挠度只提供估算。Euler 应力超过给定比例极限时不采用弹性临界载荷，需另作非弹性稳定核验。domain_issues 列出未覆盖项。
- 各判据按需求不大于许用量检查，margin 为许用量减需求，utilization 为需求除以许用量。controlling 取可计算项中利用率最大者，同值取先出现项。screening_status 汇总数值判据，存在超限优先 FAIL（1），否则存在未覆盖项则 UNVERIFIED（3）。外层 status 还将含假设的 PASS（0）降为 UNVERIFIED。缺字段、非有限值、重复标识和无效输入报 ERROR（2）。任何结果均不构成工程放行。

## Equations · 计算式

F = force_N, L = span_mm, a = x_mm, b = L − a, d = shaft diameter, I = πd⁴/64, A = πd²/4.

| Quantity · 量 | Calculation · 算法 |
| --- | --- |
| Reactions and peak moment · 反力与峰值弯矩 | R₁ = Fb/L, R₂ = Fa/L, M = R₁a |
| Peak stresses · 峰值应力 | σ = 32M/(πd³), τ = 4 max(R₁,R₂)/(3A) |
| Conservative yield bound · 独立峰值组合上界，非同点应力 | √(σ² + 3τ²) ≤ Sy / yield_factor |
| Shear · 剪切 | τ ≤ Sy / (√3 × yield_factor) |
| Fully reversed bending · 全反复弯曲 | σ ≤ reversed_bending_MPa / fatigue_factor |
| Zero slope · 零斜率 | h = min(a,b), z = √((L² − h²)/3), x = L − z if a < b, otherwise z |
| Peak Euler–Bernoulli deflection · 最大挠度 | Fhz³/(3LEI) ≤ deflection_mm |
| Post compression · 柱压缩 | R / A_post ≤ Sy_post / yield_factor |
| Elastic buckling · 弹性失稳 | λ = 4K length_mm / d_post, σE = π²E_post/λ², R ≤ σE A_post / buckling_factor |

## English

The [synthetic input](span.json) uses design dimensions and assumed properties, targets and forces. Its numerical screen passes with overall UNVERIFIED (exit 3). The offset duty gives radial loads of 420 and 180 N and a peak deflection of 0.192151 mm at 179.697 mm from the left. The central duty governs at 0.259587 mm with 0.040413 mm remaining. The second API call demonstrates FAIL by tightening the target to 0.2 mm. Preserve real requirements when revising a design.

- Supply all example fields in N, mm, MPa and whole cycles. Use basis documented for externally supported groups and assumed for any group containing assumptions. Give a locator and applicable conditions or the rationale in source. The tool retains inputs and lists assumptions. It cannot authenticate sources. Identical material IDs require consistent modulus and yield strength. Choose the effective length factor K from actual restraints, 1 for the pinned example.
- Each of 1–128 alternative duties applies one stationary downward point force between simple supports on a smooth uniform solid rotating shaft. The magnitudes in cases[].reactions_N.left and .right transfer to the corresponding straight, centrally compressed solid posts. Ignore self-weight, support settlement and local contact.
- Each revolution gives one zero-mean fully reversed bending cycle at the surface. Use a lower bound on amplitude strength for the actual size, finish, temperature and reliability at tested_cycles. Assume no loss at shorter lives. Longer lives remain unverified. Exclusions include cumulative damage across duties, torque, notches, multiaxial fatigue, dynamic amplification, imperfections and eccentric compression.
- The table combines independent stress maxima into an upper bound. The beam screen requires L/d ≥ 10 and deflection/L ≤ 0.01. Beyond these model guards the calculated deflection is indicative only. Euler stress above proportional_limit_MPa requires an inelastic check. See domain_issues for exclusions.
- Each check compares demand to its allowable. Margin is allowable minus demand. The largest available demand/allowable ratio governs, with first occurrence breaking ties. Any failed check gives FAIL (1), otherwise missing coverage gives UNVERIFIED (3). Overall status also downgrades numerical PASS (0) to UNVERIFIED for assumptions. Invalid input including missing fields, nonfinite numbers and duplicate case IDs gives ERROR (2). No outcome authorizes release.
