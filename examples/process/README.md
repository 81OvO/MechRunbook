# 工艺与装拆审查 / Manufacturing and service review

## 运行 / Run

在仓库根用带 OCP 的 Python。保留每次运行返回的清单摘要。失败目录也可复算。  
Use Python with OCP at the package root. Keep the original manifest digest for each run. Failed studies are replayable.

~~~console
python -B -m mechrunbook process tools
python -B -m mechrunbook process review examples/process/blocked.json --out before
python -B -m mechrunbook process review examples/process/revised.json --out after
python -B -m mechrunbook process verify after --expect-sha256 <digest>
~~~

~~~python
import json
from pathlib import Path
from mechrunbook import process

request = json.loads(Path("examples/process/revised.json").read_bytes())
audit = process.review(request)
study = process.build(request, out="first")
replay = process.verify("first", expect_sha256=study["manifest_sha256"])
assert replay["verified"] and replay["status"] == audit["status"]
~~~

`review` 省略 `--out` 时在标准输出显示全报告。输出目录须为新目录。`input.json`、`result.json`、`route.csv`、`inspection.csv`、`stacks.csv` 和 `manifest.json` 都要原样保留。`verify` 从原请求重建全部字节。无外部摘要时仅能核对目录内部的一致性。  
Omit `--out` for the full JSON report. Choose a fresh directory and preserve all six files. Verification rebuilds the report, routing sheet, inspection plan, tolerance table and manifest. Supply a trusted digest to identify the original issue.

| 代码 / Code | 含义 / Meaning |
|---|---|
| 0 | 指定检查通过或工具发现成功。The declared checks passed or tool discovery succeeded. |
| 1 | `FAIL` 保留每个可复现问题。A limit or geometric check failed. |
| 2 | `ERROR` 输入、依赖或证据无效。Invalid input, dependency or evidence. |
| 3 | `UNVERIFIED` 缺测、未证明或有开放要求。Missing data, incomplete proof or open requirement. |

## 如何读结果 / Read the evidence

`blocked.json` 与 `revised.json` 共享同一实体、图号、能力假设和硬要求。只有 `choices` 改动。第一次把定位点放在孔内，钻夹头和量具夹头都撞上防护件，检修工具与拆卸路径也受阻。改用支承面、足够的切削刃长、另一侧进给与检修、横向拆卸，并调整折弯半径和焊脚后，八项局部检查通过。装配直径间隙的极限范围为 0.17 至 0.23 mm。两个文件的 `requirements_sha256` 应相同，`choices_sha256` 应不同。

The two synthetic cases freeze the same physical model, revision, assumed capacity profile and requirements. The first fixture lands on a void. Both holders intersect a guard, service access and extraction are blocked, and bending and fillet checks fail. Moving the contact, changing entry side, reach, cutting length, inspection resolution, service approach, withdrawal path, bend radius and weld choices resolves these scoped checks. Both cases yield the same signed clearance range of 0.17 to 0.23 mm. Compare the requirement digest before attributing improvement to a change in choices.

## 输入 / Input contract

- `schema` 为整数 1。`model` 采用 `machine.model` 的原始输入。用同一实体重建后的 `model_sha256` 与 `revision` 固定几何。`frame` 为零位总成基准，`world_pose` 描述它在世界系的位置。长度 mm，角度 deg，粗糙度 Ra 用 μm，力 N，应力 MPa。实体几何尺寸在零件局部系读取。
- `profile` 给出 `source`、`basis` 和样例列出的能力界限。`assumed` 表示假设，`recorded` 表示输入方提供记录，`unknown` 保持待核。未取得的数值用 `null`，需要该数据时保持待核。`resolution_mm` 是该条件下可用的最小量具分辨力数值。
- `requirements` 包含净距、量具分辨力占公差比例、单路径距离求解预算、尺寸、封闭环、工序与 `pending`。开放要求使结论保持待核。`dimensions` 绑定实际实例、轴向外廓 `X/Y/Z` 或整圆柱直径 `C1.D` 等。编号与 `drawing` 的圆柱排序相同。公差用相对名义值的下、上偏差。`chains` 采用互异尺寸与正负号求独立极值。不含位置、偏心、热漂移和统计相关性。
- 工序按顺序排列，`after` 只能引用此前步骤。最终孔检验必须依赖对应的全部切削工序。前置失败时仍计算本地证据，记录 `local_status` 和受阻的 `status`。`choices` 的键必须逐项对应工序。`assembly` 自动纳入其余全部实例并要求 `obstacles` 为空。`bench` 仅纳入指定对象。孔加工和量检可在要求允许 `select` 时选择工位。拆卸和检修必须使用装配上下文。

Use integer schema 1 and raw `machine.model` arguments. Pin the model digest and revision. Local feature sizes use part coordinates. Positions, joint-zero obstacles and paths use the model datum. Keep world placement separate. Units are mm, deg, μm Ra, N and MPa.

The capability profile carries a basis and source. Use `assumed` for a scenario, `recorded` for a supplied record or `unknown` for unverified shop information. Set missing numerical capability to `null`. A missing applicable limit or an entry in `pending` prevents a passing conclusion. The assumed limits in these examples have no authority outside this exercise.

Requirements specify clearance, the maximum resolution fraction of the tolerance width, a per-path evaluation budget, dimensions, chains and ordered operations. Use local axis spans and full cylindrical diameter references in drawing order. Supply lower and upper deviations from nominal. Chains propagate independent worst-case limits with distinct signed terms. They exclude misalignment, eccentricity, thermal changes and statistical correlation.

Declare predecessor IDs with `after`. A final gauge explicitly depends on all scheduled cuts on its bore. `local_status` preserves each diagnostic even when a predecessor blocks completion. Every step has exactly one choice. On the bench, list any obstacles explicitly. In assembly, provide an empty list and the tool includes every other instance. Only boring and gauging may select a setup when the requirement permits it. Removal and service always use the assembly.

## 计算范围 / Computation scope

| 工序 | 复核与边界 / Checks and limits |
|---|---|
| `fixture` | 三二一基准点须在实体平面内。按接触法向和力臂求六自由度约束秩。Checks actual support points and rank of the normal constraints. Clamp forces, friction and stability are open. |
| `wall` | 沿声明的局部直线求全部材料区间，区间数或相切有疑问则待核。Intersects the specified lines with the solid and classifies intervening material. Global minimum wall thickness remains unknown. |
| `bore` | 校核钻或铰的孔深径比、直径、刃长、伸出与钻出量。Models coaxial tool and holder travel as two swept cylinders. Cutting forces, tool point profile, runout, stock allowance and coolant are outside scope. |
| `gauge` | 核下极限孔径处的探头余量、分辨力、全行程和夹持件。Checks probe fit, resolution and holder access. Calibration and measurement uncertainty remain open. |
| `service` | 核选定平面口与直线工具空间。Checks an explicit access point and axial tool envelope. Fastener engagement, torque, hands and body access require separate review. |
| `removal` | 逐段固定姿态平移。实体中点距离减半段长度给出净距下界。首段仅允许已声明接触沿单一分离轴退出。Uses a one-Lipschitz bound for continuous translation. Endpoints and midpoints provide collision witnesses. Inconclusive intervals or exhausted budgets remain unverified. |
| `bend` | 矩形毛坯单折。展开长度取两外腿长度和减两倍退距，再加中性层弧长。For bend angle θ in radians, setback equals (R + t) tan(θ/2) and allowance equals θ(R + Kt). Checks die support, stated minimum flange, radius ratio and length tolerance. Tooling details, force and springback remain open. |
| `weld` | 两互相垂直的外平面，给定直线角焊缝。按实体公共面积核两条焊脚带，沿焊缝连续核焊枪圆柱。For the supplied equal-leg direct-shear model, throat equals leg divided by √2 and effective length equals seam length less two legs. The calculation excludes bending, fatigue, distortion, qualification and weld procedure approval. |

`PASS` 只说明声明条件下的局部计算通过。`factory_status` 始终待核。无数控输出，无实物、制造、采购或安全放行。  
A scoped pass leaves factory qualification open. Confirm the actual materials, equipment, fixtures, measurement uncertainty, drawings, safety controls and production process separately. No machine commands or manufacturing approvals are issued.

