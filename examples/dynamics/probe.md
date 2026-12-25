# 腕部探杆有限元 / Wrist probe finite elements

在源目录使用 Python 3.12。以下独立算例的尺寸、模量和限值均是假设值。组合入口 `python -B -m mechrunbook dynamics fivebar INPUT` 自动把腕部面内载荷包络传给同一个求解器。在给定时程的载荷包络下，超限表示未通过该保守工况筛查。

Use Python 3.12 in the source directory. The dimensions, modulus and limits below are illustrative. The integrated five-bar command passes an in-plane tip force bound to this same solver. Exceeding a limit under a bound rejects this load envelope. It does not establish an observed failure at a specific time.

```python
from mechrunbook.dynamics.probe import solve

probe = dict(length_mm=120, root_d_mm=12, tip_d_mm=6, E_MPa=200000,
             limit_MPa=100, limit_mm=0.20)
for force in (25, 40):
    result = solve(probe, force)
    print(result["status"], result["deflection_mm"], result["stress_MPa"])
```

|横向力 N / Force|64 单元挠度 mm / FE tip displacement|64 单元峰值 MPa / FE peak|距根 mm / Peak location|筛查 / Screen|
|---:|---:|---:|---:|---|
|25|0.14147106|20.95948|60|PASS|
|40|0.22635369|33.53516|60|FAIL, deflection_mm|

## 模型与对照

竖直实心圆截面探杆根部固结，自由端仅受水平横向合力。轴向坐标 x 从固端向自由端，直径 d(x) = d₀ + (d₁−d₀)x/L，截面惯性矩 I(x) = πd(x)⁴/64。圆截面对各弯曲方向等效。使用小挠度线弹性 Euler–Bernoulli 梁，在指定载荷下求静态响应。忽略剪切变形、梁自重、分布惯性、应力集中、轴力、扭矩、柔性反馈和冲击波传播。未据此验证瞬态响应、疲劳、夹具、实物或安全性。

1. 取 8、16、32、64 个等长三次 Hermite 梁单元，每节点为横移与转角，计算中以单元长度 h 缩放转角。由位移二阶导数构成 B，组装 ∫ BᵀEI(x)B dx。被积式为六次多项式，四点 Gauss 积分准确至七次。消去根部两自由度，用带状 Cholesky 分解求自由节点位移。根部两个原矩阵行乘以全位移得到反力与反力矩，正向力 F 的目标为 −F 与 −FL。
2. 单元内曲率为一次函数，外纤维弯曲正应力为 E d(x) κ(x)/2。逐单元检查两端与内部驻点，保留公共节点两侧的值，再取全长最大绝对值。顶层挠度、应力、峰位与反力来自最细网格。零载荷时峰位无唯一解，记作 null。各网格用无量纲单位载荷校验，再按实际力恢复单位。
3. 独立对照用虚功积分 δ = F ∫₀ᴸ (L−x)²/[E I(x)] dx。令 s=x/L、u=(1−s)/d(s)，则 du/ds=−d₁/d(s)²，得到 δ = 64FL³/(3πE d₀³d₁)。由静力平衡，σ(x) = 32F(L−x)/(πd(x)³)。当 3d₁ < 2d₀ 时，最大值在 x/L=1−d₁/[2(d₀−d₁)]，其余情形在固端。等直径时退化为 FL³/(3EI)。25 N 算例的解析挠度为 0.14147106 mm，峰值为 20.95868 MPa，根反力为 −25 N，反力矩为 −3000 N·mm。

## 输入与判据 / Input and checks

六个字段须齐全，不接受额外字段。只允许有限实数，布尔值、非有限值及越界值抛出 `ValueError`。The six keys are exact. Boolean, nonfinite and out-of-range inputs raise `ValueError`.

|量 / Quantity|范围 / Range|
|---|---|
|length_mm|1 … 5000|
|tip_d_mm, root_d_mm|0.1 ≤ tip_d_mm ≤ root_d_mm ≤ 500|
|E_MPa|1 … 10⁶|
|limit_MPa, limit_mm|各自 / each > 0 and ≤ 10⁹|
|force_N (separate argument)|0 … 10⁶|

|校验 / Check|最大允许值 / Maximum|
|---|---:|
|每级自由行最大残差与载荷之比 / Scaled maximum free-row residual, every mesh|10⁻⁷|
|每级根剪力与弯矩相对失衡较大值 / Larger relative reaction imbalance, every mesh|10⁻⁶|
|64 单元相对解析误差，挠度、应力 / Fine mesh relative errors against closed form, displacement and stress|10⁻⁵, 10⁻³|
|32 到 64 单元相对变化，以细网格为分母 / Last mesh changes relative to fine mesh, displacement and stress|10⁻⁵, 3×10⁻³|

解析值严格超过限值时返回 FAIL。否则，数值求解异常、未收敛、仅细网格超限、正载荷响应下溢为零、L/d₀ < 5 或 δ/L > 0.05 均为 UNVERIFIED。其余为模型内 PASS。长细比和挠度界是本例适用性筛查假设。实际材料许用值与安全系数需独立确认，`engineering_release` 始终为 false。

## Model and independent checks

The vertical solid circular probe has a clamped root and a free end with a transverse force. Circular symmetry permits a scalar resultant. Diameter varies linearly from d₀ to d₁. The bending inertia is πd⁴/64. The solver uses a static, small-deflection Euler–Bernoulli model. It omits shear deformation, self-weight, distributed inertia, stress concentrations, axial loads, torsion, compliance feedback and stress waves. Transient response, fatigue, fixture behavior and safety require separate checks.

On each of four meshes, assemble cubic Hermite bending elements with translation and element-length-scaled rotation. Four-point Gauss quadrature integrates the degree-six stiffness integrand exactly. Eliminate the two clamped degrees of freedom and solve by banded Cholesky factorization. Recover the support actions from the original two root rows. Expected reactions are −F and −FL. Unit-load checks precede scaling to physical force. The finest mesh supplies the reported displacement, peak stress, station and reactions. Zero load has no unique peak station. Each element contributes both endpoints and any interior stationary point of its quadratic outer-fiber stress E d κ/2.

Virtual work independently gives δ = 64FL³/(3πE d₀³d₁), reducing to FL³/(3EI) for a uniform beam. The change of variable is given above. The equilibrium stress magnitude is 32F(L−x)/(πd³), largest at x/L = 1−d₁/[2(d₀−d₁)] if 3d₁ < 2d₀ and at the root otherwise. At 25 N the analytical stress is 20.95868 MPa. Reactions are −25 N and −3000 N·mm.

An analytical limit violation yields FAIL. Otherwise a failed solve, failed mesh check, exceedance only on the fine mesh, response underflow, L/d₀ < 5 or δ/L > 0.05 yields UNVERIFIED. The last two thresholds are modeling assumptions. A PASS covers this calculation only. Confirm material allowables and safety factors separately. The flag `engineering_release` remains false.

用独立曲率积分和截面扫描再核对 / Run the independent curvature quadrature and section scan with `python -B -m unittest discover -s tests -p test_probe.py`.
