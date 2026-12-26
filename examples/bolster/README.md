# 承压孔板与两支块 · Loaded perforated plate and two supports

## 复算步骤

从源码根目录用 Python 3.12 运行。求解需 NumPy 与 SciPy。发现工具无需数值库。使用已核实的依赖，整组复算保持相同的版本、平台和单线程数值环境。

使用 Windows 入口时，将当前进程的 `MECHRUNBOOK_FEM3D` 设为含这两个包的可信绝对目录。多个目录用分号分隔。用 `.\MechRunbook.ps1` 替换下列命令中的 `python -B -m mechrunbook`。该入口使用隔离模式，不读取 `PYTHONPATH`。

For the Windows launcher, set `MECHRUNBOOK_FEM3D` in the current process to the trusted absolute directories containing NumPy and SciPy, separated by semicolons. Replace `python -B -m mechrunbook` with `.\MechRunbook.ps1`. Its isolated Python process ignores `PYTHONPATH`.

~~~sh
python -B -m mechrunbook bolster tools
python -B -m mechrunbook bolster solve examples/bolster/bridge.json --out study
python -B -m mechrunbook bolster verify study --expect-sha256 INPUT_HEX --expect-manifest-sha256 MANIFEST_HEX
python -B -m mechrunbook bolster solve examples/bolster/overload.json
~~~

`INPUT_HEX` 取自独立保管的原始请求字节摘要，`MANIFEST_HEX` 取自首次成功写入后妥存的清单摘要。求解可加 `--expect-sha256 INPUT_HEX`，输入可用 `-` 走标准输入。核验要求请求摘要，清单摘要可选。即使改写了清单，核验仍会从输入重新划分网格和求解，逐字节检查原始输入、摘要、全场和清单。输出目录必须是新路径。

合成正例 [bridge.json](bridge.json) 用不同材料、偏心合力和三层网格，预期 SOLVED。总压力 800 N，压力中心在 (2, −1) mm，关于世界原点力矩为 (800, 1600, 0) N·mm。最细网格预计最大位移约 0.00253 mm，孔带等效应力约 3.66 MPa。[超载例](overload.json) 只改变版次和载荷至 16,000 N，位移与孔带应力超限。两例均不代表工程材料或许用值。

| 退出码 | 解释 |
| --- | --- |
| 0 | 目录可用或限定计算 SOLVED |
| 1 | 有一层或多层超限 FAIL。保留失败与未决项 |
| 2 | 输入、网格、依赖、数值平衡或重放错误 |
| 3 | 无已知超限，但收敛、体积、线弹性小变形适用范围或锁死风险待核 UNVERIFIED |

## 坐标、参数与连接

输入字段按正例给全。单位为 mm、N、MPa、kg/m³、s。世界 Z 向上。长 L、宽 B、厚 t 的孔板平面中心在世界 XY 原点，下表面在 z = H。通孔直径为 `hole_diameter_mm`，沿 Z 贯通。两支块宽度都为 B，长度 w 为 `support_length_mm`，高度 H 为 `support_height_mm`，中心 x = ±(L − w)/2，底面 z = 0 全固支。三个实体分别离散，板与支块各用一组各向同性弹性参数。密度进入一致质量矩阵，求解忽略重力。材料中的 `elastic_MPa` 是该材料全部单元高斯点等效应力筛选线。输入应根据工程依据设定。

- 连接 `{"kind":"tied"}` 在匹配界面共用三向位移，自支块单元内力恢复施加到孔板上的反向节点力。
- 连接 `{"kind":"elastic","normal_N_mm3":6000,"shear_N_mm3":3000}` 以共位、独立的节点和无质量双向弹簧模拟等效薄层。一个节点每方向刚度为相应面积刚度乘分摊面积，两个切向共用剪切刚度。数值仅作示范。
- 在 `interfaces` 中，`force_on_plate_N` 的 Z 向分量等于 `compression_N - tension_N`。拉力、压缩力分别累加节点法向力的负、正部分。名义应力以每节点合力除以其分摊面积。世界力矩关于原点，`moment_about_patch_center_N_mm` 除外。拉力提示可能开离，仅靠贴合无法传递该负向反力。还需核实实际紧固、胶层、剪切传递与结构刚度。无预紧、摩擦、单边开离或螺栓实体模型。任何算例都保留 `joint_status=UNVERIFIED`。

## 网格、载荷与判据

1. `levels` 是 1 到 5 的严格递增整数列表。每级 n 为 16n 边孔和载荷多边形，孔到载荷内径、加载带、外过渡带分别 n、n、2n 层，板厚 n 层，每支块按 n × 4n × 2n 分块。八节点等参实体完全积分，采用 2 × 2 × 2 高斯点。检查挤出四边形各角点的正雅可比和最小质量 3/(‖J‖F ‖J⁻¹‖F) ≥ 0.05。薄板和接近不可压缩材料可能偏硬。
2. 顶面承压环与通孔同心，直径需严格位于孔与净跨、侧边之间。`down_N` 是向下合力的正值。`center_of_pressure_mm` 是世界 XY 压力中心，给 [0, 0] 表示均布。偏心时采用线性压力 p = a + bx + cy，在实际多边形上 2 × 2 面积分求解三个系数，精确保持输入合力与两项一阶矩。检查解析圆环和网格上的压应力符号。同时报告圆环名义均压和实际多边形面积误差。
3. 每级都核对节点平衡、分体和整组力矩、应变能与弹簧能、前两阶特征方程及质量正交性。振型按单位模态质量归一，采用未受载的双向连接。跨网格比较 32 个相同位置的顶面测点，模态置信准则 MAC 对角至少为 0.9。第一阶另以移位刚度正定性检查其下界。
4. 任一级最大节点位移或孔带最大等效应力高于限值、材料高斯点应力达到弹性筛选线、第一阶频率低于下限均报 FAIL。孔带指从孔壁到承压环内径的全部板厚，`hole_stress_MPa` 为该带内高斯点最大 von Mises 应力。`hole_rms_MPa` 是同带按体积加权的均方根。`load_displacement_mm` 为外力与位移内积除以向下合力。另列各体峰值与位置。尖角、界面边缘和结点名义拉压峰值可能随网格改变，不作为已收敛的局部强度上界。
5. 末两次细化都稳定才通过收敛筛选。比较 `values` 中所有指标的差值除以两级较大绝对值。每侧传力差向量的模按总载荷一半归一，拉力差除以相邻拉力和半载中的最大值。均不得超过 `relative_change`（最大 0.25），并核对模态 MAC 和细网格受压面积误差不超过 2% 与该相对限值中较小者。逐级变化是离散敏感性检查，不能当作连续解的误差界。

无温升、疲劳、冲击、屈曲、塑性或实物验证。SOLVED 只描述上述数值筛选。不得据此投产或安全放行。

## Python API and evidence layout

~~~python
import json
from pathlib import Path
from mechrunbook.bolster import solve

request = json.loads(Path("examples/bolster/bridge.json").read_bytes())
result = solve(request)
print(result["status"], result["levels"][-1]["values"])
print(result["levels"][-1]["interfaces"], result["convergence"])
~~~

Run the commands above from the source root using Python 3.12, NumPy and SciPy. Supply the original input-byte digest to `verify`, preferably with the separately retained manifest digest. Use a new directory for each solve. Replaying rebuilds the mesh and all numerical evidence, comparing the exact file set and bytes. Pin platform, code, numerical libraries and thread counts for byte replay. A digest supplied by the same party as a modified study cannot establish its origin. Without `--out` the CLI prints the summary only. The Python API returns the full fields in memory. Exit codes are 0 for tools or SOLVED, 1 for FAIL, 2 for errors and 3 for UNVERIFIED. Verification preserves the original analysis status.

- `input.json` contains the original bytes. `summary.json` records canonical object and raw byte digests separately, body ranges, reactions, transfer, energy, convergence and screening results. `manifest.json` binds these files and `fields.json`.
- `fields.json` contains one entry per level with zero-based connectivity and indices. Element nodes run counterclockwise from the local (−,−,−) corner on the lower face and repeat on the upper face. Gauss points follow the same signs at ±1/√3. Stress order is xx, yy, zz, xy, yz, zx in MPa. Each field includes coordinates, pressure faces, applied nodal forces, fixed reactions, matched interface pairs, support and plate nodes, displacements, two mode shapes and 32 landmark node IDs. Single and double precision environments are not interchangeable for exact replay.
- The 800 N [positive example](bridge.json) has a (2, −1) mm center of pressure, giving a moment of (800, 1600, 0) N·mm. Expect SOLVED, about 0.00253 mm maximum deflection and 3.66 MPa sampled bore-band stress. The 16,000 N [overload](overload.json) fails the deflection and bore stress limits. Material data and thresholds are synthetic.

## Model and limits

Use world coordinates with +Z up, mm, N, MPa, kg/m³ and s. A rectangular plate of length L along X, width B along Y and thickness t is centered on the Z axis with its lower face at Z = H. The circular bore and annular loaded patch are concentric. Full-width blocks of length w and height H sit at X = ±(L − w)/2. Both bases at Z = 0 are clamped. Specify separate isotropic material records for the plate and blocks. Each has its own `elastic_MPa` screen. Density enters the consistent mass matrix. Gravity is omitted.

Matching nodes are tied, or connected by three bilateral springs as in the elastic example above. Multiply the layer stiffness in N/mm³ by the nodal tributary area for N/mm. The layer has zero mass. The support action on the plate has positive Z in compression. Inspect tension and compression separately. Nodal traction is the resultant divided by its attributed area. All moments refer to the world origin except the explicit patch-center moment. A positive tension demand requires a tensile load path. An unrestrained bearing seat may lift off. Both models assume the interface sustains tension and shear. Neither measures preload, joint strength or actual slip. `joint_status` always remains UNVERIFIED.

Pass strictly increasing integer levels from 1 through 5. Level n uses a 16n-sided hole, radial counts n, n and 2n through the bore band, loaded band and outer transition, n plate layers and n × 4n × 2n elements per block. Full 2 × 2 × 2 integration is used for HEX8 stiffness and mass. Check corner Jacobians and the minimum scaled reciprocal condition 3/(‖J‖F ‖J⁻¹‖F) ≥ 0.05. Thin or nearly incompressible solids can lock. The pressure patch must clear the bore, supports and side edges. Enter a positive downward force and an XY pressure center. At [0, 0] the pressure is uniform. For eccentric loads an affine pressure is integrated over the mesh using 2 × 2 face quadrature. Three moment equations preserve the total force and its line of action. Both exact and polygonal pressures must remain compressive.

The solver checks body and assembly equilibrium, spring and solid strain energy, eigenpair residuals, mass orthogonality and a shifted positive-definite first-frequency bound. Each level must satisfy the displacement limit, peak bore-band stress limit, material elastic screens and minimum first frequency. The bore band spans the full thickness from bore to load inner edge. Its stresses are the maximum and volume-weighted RMS of Gauss-point von Mises stress. Load displacement is applied force dotted with displacement divided by total downward force.

Both final refinements must pass. Compare each value using its absolute difference divided by the larger magnitude. Normalize each support force change by half the load and its tension change by the largest adjacent tension or half-load. Use `relative_change` up to 0.25, limit pressure area error to the smaller of that tolerance and 2%, and require at least 0.9 diagonal modal assurance criterion on the same top-face landmarks. These checks do not bound continuum error, sharp-corner peaks or edge tractions. Unloaded modes retain both bilateral joints. No opening contact, friction, plasticity, stability, thermal, fatigue, impact, manufacturing or safety qualification is provided.
