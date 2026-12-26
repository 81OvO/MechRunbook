# 三维实体有限元 / 3D solid finite elements

从含 `mechrunbook/` 的源码根运行。以下尺寸、材料、载荷、曲线与限值都是合成数据。先用解析例核对单位和趋势，再看失败与未验证项。只做离线筛查。

Run from the source directory containing `mechrunbook/`. All dimensions, properties, loads, curves and limits below are synthetic. Start with the analytical bar, then inspect the failed and unresolved cases. These are offline screens.

## 运行 / Run

Python 3.12，数值求解使用 [NumPy](https://numpy.org/) 和 [SciPy](https://scipy.org/)，STEP 和带孔块另用 [Gmsh](https://gmsh.info/)。本地测试版本依次为 2.3.5、1.18.1、5.0.0。它们各自的包元数据列出 BSD 许可、BSD 许可、AGPLv3+，含附带库的实际条款请核对所用分发包。本工具不分发这些依赖。只从可信来源使用依赖和几何文件。PowerShell 的隔离启动器需把依赖的绝对父目录用分号连接到进程环境变量 `MECHRUNBOOK_FEM3D`。普通 Python 入口直接用当前 Python 环境。

Python 3.12 with NumPy and SciPy. Gmsh is also needed for STEP and bored boxes. Local tests used 2.3.5, 1.18.1 and 5.0.0 respectively. Their package metadata identifies BSD, BSD and AGPLv3+ licenses. Check your distributions and bundled libraries. Dependencies are separate. Use trusted packages and geometry files. For the isolated PowerShell launcher set `MECHRUNBOOK_FEM3D` to the absolute dependency directories separated by semicolons. The Python commands use your current environment.

~~~sh
python -B -m mechrunbook fem3d tools
python -B -m mechrunbook fem3d solve examples/fem3d/axial.json --out bar-b
python -B -m mechrunbook fem3d solve examples/fem3d/thin.json --out bar-a
python -B -m mechrunbook fem3d solve examples/fem3d/stop.json
python -B -m mechrunbook fem3d solve examples/fem3d/wrench.json
python -B -m mechrunbook fem3d solve examples/fem3d/fatigue.json
python -B -m mechrunbook fem3d solve examples/fem3d/unrestrained.json
python -B -m mechrunbook fem3d solve examples/fem3d/inverted.json
python -B -m mechrunbook fem3d solve examples/fem3d/notch.json
python -B examples/fem3d/step_demo.py coupon
python -B -m mechrunbook fem3d solve coupon/step.json --step coupon/coupon.step --out bore
python -B -m unittest tests.test_fem3d tests.test_fem3d_mesh tests.test_fem3d_solver
~~~

| 工况 / Case | 预期 / Expected | 复算要点 / Cross-check |
| --- | --- | --- |
| [axial.json](axial.json) | SOLVED · 0 | 40 × 10 × 8 mm，800 N，ν = 0。轴向 / axial F/A = 10 MPa，FL/(EA) = 0.002 mm，0.02496 kg。 |
| [thin.json](thin.json) | FAIL · 1 | 厚度 / thickness 4 mm，20 MPa，0.004 mm。超出 / exceeds 12 MPa, 0.0025 mm。 |
| [stop.json](stop.json) | SOLVED · 0 | 800 N 闭合后端移 / closed end travel 0.0015 mm，止挡反力 / stop reaction −200 N。 |
| [wrench.json](wrench.json) | UNVERIFIED · 3 | 偏心三力三矩，反力 / eccentric wrench, reactions [−100, 12, −6] N。单网格 / only one mesh。 |
| [fatigue.json](fatigue.json) | FAIL · 1 | 100000 块 / blocks，Goodman 1.25，max_mean 1.953125。 |
| [unrestrained.json](unrestrained.json), [inverted.json](inverted.json) | ERROR · 2 | 零载欠约束、负体积 / free solid under zero load, negative volume。 |
| [notch.json](notch.json), [step_demo.py](step_demo.py) | FAIL · 1 | 孔边局部峰值超限 / bore stress exceeds 12 MPa。检查细化敏感性 / inspect sensitivity to refinement。 |

每次指定新目录。独立留存原始请求的 `request_sha256` 和导出时的 `manifest_sha256`。也可按下列命令从可信的原始输入算出摘要。复验失败设计时会再次返回 1。用 `compare` 比较两次重新计算后的最细网格，状态沿用新设计，原设计的错误或超限不会被抹去。只允许换版号、几何和网格，其余字段冻结。仅改尺寸书写、单元编号或 STEP 文件头不足以证明改件。比较单位密度下的几何体积、质心和质心惯性张量，归一化差值均不超过 10⁻⁹ 时拒绝自动比较。不同形状也可能同矩，需单独核对几何。

Use a new directory for each output. Keep the original `request_sha256` and exported `manifest_sha256` independently. The PowerShell example computes request digests from the trusted originals. Replaying a failed design still exits 1. The comparison reruns both designs, reports the change on the finest meshes and returns the new status, retaining the previous failures. Only the revision, geometry and meshes may change. Numeric spelling, element numbering or STEP headers alone cannot establish a revised shape. Compare volume, centroid and central inertia at unit density. If all normalized differences are at most 10⁻⁹, automatic comparison stops. Distinct shapes can have matching moments and need separate verification.

~~~powershell
$a = (Get-FileHash examples/fem3d/thin.json -Algorithm SHA256).Hash
$b = (Get-FileHash examples/fem3d/axial.json -Algorithm SHA256).Hash
python -B -m mechrunbook fem3d verify bar-b --expect-sha256 $b
python -B -m mechrunbook fem3d compare bar-a bar-b --old-sha256 $a --new-sha256 $b
~~~

`verify` 还支持 `--expect-manifest-sha256 HEX`。输出包保留 `input.json` 原字节、可选 `model.step`、`summary.json`、`fields.json` 与 `manifest.json`。读取原输入，从头划网、求解并逐字节比对。程序或依赖版本、线程或数值库、网格器、重根基底和浮点舍入变化都可能使严格复验失败。应在同一环境复现，必要时使用单线程。重新生成 STEP 时头部的时间戳也可能变化。

Use `--expect-manifest-sha256 HEX` for an additional pin. The directory holds the exact `input.json`, optional `model.step`, `summary.json`, `fields.json` and `manifest.json`. Verification rebuilds from the original inputs and checks every byte. Use the same source and environment, with single-threaded math when needed. Dependencies, thread count, mesher, repeated eigenvectors or roundoff can change bytes and block strict replay. Fresh STEP exports can also have different timestamps.

~~~python
from pathlib import Path
import json
from mechrunbook.fem3d import solve

spec = json.loads(Path("examples/fem3d/axial.json").read_bytes())
result = solve(spec)  # STEP input also requires step_bytes=Path(...).read_bytes()
print(result["status"], result["failed"], result["pending"])
print(result["levels"][-1]["values"])
print(result["fields"][-1]["solution"]["steps"][0]["stress_MPa"][0])
~~~

## 中文 · 输入与判据

- 以 `axial.json` 为模板，`schema=1`，`solver=scipy_tet4`。同一版、固定世界姿态、单一均质各向同性材料。几何用 mm，力 N，应力 MPa，时间 s，密度 kg/m³。每帧为独立准静态解。没有自动附加重力、体力、热载荷或动力放大。
- `geometry.kind=box` 用最小角 `origin_mm` 和三边 `size_mm`，每个 `meshes` 项给 `divisions=[nx,ny,nz]`。每格划分六个四面体，可用 `refine` 沿一轴细分与区间相交的整层。沿 z 通孔的 `holed_box` 用绝对孔心 `hole_xy_mm` 和 `radius_mm`。单实体 `step` 需提供文件字节的 `sha256`。两者用 Gmsh 的 `size_mm` 和可选球域 `refine`，详见孔板例。`tet4` 接受 `nodes_mm` 与从零计数的正向 `tets`，网格项为 `{}`。单层解只能给出未收敛或失败结论。
- STEP 只接收自包含 Part 21 文件，检查重复或断开的实体引用及长度单位上下文。实体编号和引用编号分别限 500000 个。每个形状表达须关联三维几何上下文，每个三维上下文只接受一个明确长度单位，跨上下文倍率须一致。支持常规 SI 长度及由直接 SI 长度定义的正数换算，几何内核转为 mm。每层的 `step_length_unit_mm` 记录每个 STEP 长度单位对应的毫米数。另行核对包围范围和体积，未做完整 EXPRESS 模式验证。
- `patch` 选取外表面上三个顶点都符合条件的三角形。用 `face` 选坐标极值面，如 `x_min`，或用 `axis` 和 `value_mm` 选绝对坐标平面。可加 `window_mm` 指定两个闭区间角点，跨界三角形不截取。核对实际面积与形心。支承的 `axes` 指定零位移分量。未指定自由度保持自由。
- `connections` 的 `k_N_mm` 是整个选面总刚度，按节点分摊面积分配。默认连地，`other_patch` 需与本面沿单位向量 `direction` 平移后一一同网格匹配。无间隙字段为双向弹簧。若 `gap_mm=g`，只有相对位移投影 δ 大于 g 时产生阻力 k(δ−g)。按活动集牛顿迭代及沿步长能量极小化求平衡。开离状态须独立稳定。输出轴向力及按分摊面积计算的牵引力密度，只在法向连接时可解释为该简化模型的接触压强。
- 每一帧为同一受力刚体 `body` 的每个 `interface` 各传一条 `loads`，时间 `time_s` 严格递增。世界系 `frame=world`，参考点 `point_m` 用 m，`force_N` 和绕该点的 `moment_Nm` 各三分量。用例中的单位对象必须保留。关于选面形心 C 的力矩为 M(P) + (P−C) × F，按常值加线性面力场积分为等效节点力，复核合力和绕 P 的合矩。不要把相反作用的两侧相加。运动记录含 `input_sha256` 时须传相同的顶层 `motion_input_sha256`。调用方须重算上游、检查选取帧与姿态。摘要只能检查绑定关系。不能将随体运动载荷直接当作固定世界姿态下的时程。
- 用线性四面体、工程剪应变、稀疏刚度和一致质量。张量分量为 xx、yy、zz、xy、yz、zx，剪应力为真剪应力。检查体积、平均比质量、约束刚度正定性、自由残差、合力与合矩、应变能和连接功。模态为无载开离侧，`modes=0` 跳过。检查质量归一化、正交性、特征残差与首阶下界。零间隙处的开离切线仅代表一个方向。
- `repeats=null` 仅做静力序列与可选模态。正整数表示重复整个首尾载荷和应力闭合的块。每个单元的固定材料点独立按[原疲劳法](../structural/README.md)做 14 个有符号投影闭合雨流。`sn` 各行为 [循环数, 零均值幅, 最大均值幅]，幅值单位 MPa。反转平台仅在识别时取小数点后 9 位，按原值计算幅值。Goodman 与最大均值法分别取最坏损伤上下界，给出控制单元、方向、循环和达到损伤 1 的块数区间。超表或无法界定上界时需另验。不同单元的峰值不可拼接成疲劳时程。
- `watch_mm` 用两个角点选固定区域，统计其中的单元重心。保留所有层的超限。最近两次细化的位移、全局与局部等效应力、各阶频率、损伤、连接牵引峰值和逐帧响应变化须满足 `relative_change`，单值以两层绝对值最大者归一，时程用两层跨帧最大绝对值归一。还要求局部单元数增加，选面面积相对变化不超过给定阈值与 2% 中的较小值。体积误差超过 2%、位移梯度 Frobenius 范数超过 0.05、ν 大于 0.45、非零载荷完全进入支承或缺少所需限值时保留未验。弹性限值或损伤 1 的下方相对 10⁻¹⁰ 以内也不直接通过。
- `FAIL` 优先，仍须读 `pending`。合格范围只覆盖列明的离散筛查。`SOLVED` 不证明真实材料、任意应力集中、网格无关性或寿命。未覆盖面面滑移与摩擦、大变形、塑性、预应力模态、屈曲、冲击或安全放行。每层至多 12000 节点、60000 单元，全程 1 至 6 层、最多 300000 单元帧，节点帧和连接帧各 1000000，最多 12 阶。显式网格另受重叠检测预算限制。输入文件各至多 64 MiB。

## English · Input and decisions

- Start with `axial.json`, schema 1 and solver `scipy_tet4`. One revision, fixed world pose and homogeneous isotropic material. Use mm, N, MPa, s and kg/m³. Each frame is quasi-static. Supply the required resultants explicitly. Gravity, body forces, thermal loading and dynamic amplification are outside the solve.
- A `box` uses the low corner `origin_mm`, three lengths `size_mm` and `divisions=[nx,ny,nz]` per mesh. Each cell gives six tetrahedra. Optional `refine` subdivides whole slabs intersecting an axis interval. A `holed_box` adds a through bore along z at absolute `hole_xy_mm` with `radius_mm`. A single-solid `step` requires the exact file `sha256`. Both take a Gmsh size and optional local ball as in the bore example. A `tet4` uses `nodes_mm`, positively oriented zero-based `tets` and one empty mesh object. A single level cannot establish convergence.
- Supply a self-contained STEP Part 21 file. Check duplicate or unresolved references and a length-unit context. Entity IDs and referenced IDs each have a 500000 count limit. Each shape representation must refer to a 3D geometry context. Require exactly one length unit in each 3D context and a common scale across contexts. The geometry kernel converts ordinary SI lengths and positive conversions from direct SI lengths into mm. Read `step_length_unit_mm` for the declared mm per STEP length unit. Check bounds and volume separately. Full EXPRESS validation is outside scope.
- A `patch` selects whole exterior triangles on an extreme `face` such as `x_min`, or a coordinate plane given by `axis` and `value_mm`. An optional two-corner `window_mm` must contain all three vertices. Check actual area and centroid. Support `axes` fix the listed displacement components to zero.
- A connection distributes the total `k_N_mm` by tributary area. The other end is ground or a matching translated mesh `other_patch` along the unit `direction`. Springs are bilateral unless `gap_mm=g` is present. Relative approach δ greater than g gives resistance k(δ−g). Active-set Newton steps use a directional energy minimum. The separated structure must be stable. Axial force per tributary area represents model pressure only for a normal connection.
- Each increasing `time_s` frame has exactly one action on the same recipient `body` for every configured `interface`. Use `frame=world`, `point_m`, three `force_N` components and three `moment_Nm` components about that point. Preserve the units object. Transfer M(P) + (P−C) × F to the patch centroid C, integrate constant plus linear traction and check resultant force and moment about P. Select only the receiving side. Pin every upstream `input_sha256` to the same `motion_input_sha256`. Recompute dynamics and verify sample coverage and reference pose independently. Digest agreement alone cannot verify the loads. Transform moving-body histories before using a fixed mesh.
- Linear tetrahedra use engineering shear strain, sparse stiffness and consistent mass. Stress order is xx, yy, zz, xy, yz, zx with tensor shear. Check volume, mean ratio, constrained positive definiteness, free equilibrium, force, moment, strain energy and connector work. Modes use the unloaded separated tangent, including the opening side at zero gap. Set `modes=0` to skip. Check mass normalization, orthogonality, residuals and the first eigenvalue lower bound.
- Use `repeats=null` to skip fatigue. A positive count repeats a whole load and stress block with a duplicated closing frame. Apply the [cyclic method](../structural/README.md) separately at every element, using 14 signed projections. Each `sn` row contains cycles, zero-mean amplitude and maximum-mean amplitude in MPa. Round to nine decimals for reversal detection only. Read both Goodman and maximum-mean damage bounds, governing elements, cycles and bounds on blocks to damage 1. A missing upper bound requires review. Never splice peak stresses across different points.
- `watch_mm` selects element centroids inside two fixed corners. Failures on any mesh persist. For the latest two refinements check relative changes in displacement, global and local equivalent stress, frequencies, damage bounds, connector traction and frame histories. Normalize by the larger absolute value or by the two-history peak magnitude. Require more local elements and patch area changes within the tighter of 2% and `relative_change`. Keep unresolved results for volume error above 2%, displacement gradient Frobenius norm above 0.05, ν above 0.45, loads entirely bypassing the solid or missing required limits. A result within 10⁻¹⁰ relative below the elastic or unit-damage boundary also needs review.
- `FAIL` takes priority. Inspect `pending` too. `SOLVED` covers only the stated discrete checks. Review material data, singularities, mesh independence and life separately. Sliding surfaces, friction, large deformation, plasticity, prestressed modes, buckling, impacts and any safety release are outside scope. Allow 1–6 levels with at most 12000 nodes and 60000 elements each. Study caps are 300000 element-frames, one million node-frames and link-frames each and 12 modes. Explicit meshes also have an overlap-check budget. Each input file is limited to 64 MiB.
