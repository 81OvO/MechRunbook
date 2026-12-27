# 分层装配与改型 / Assembly revisions

在源码根用 Python 3.12 运行。工具发现无需几何内核。构建和核验需要 [OCP](../../docs/solid.md)。所有命令都在本机离线运行。选新目录，将第一次构建返回的 `manifest_sha256` 单独保存，在核验命令中代入 `MANIFEST_HASH`。

Run from the source root. Discovery works without a geometry kernel. Install the [optional OCCT bindings](../../docs/solid.md) for build and verify. Use a new directory, retain the original manifest digest separately and substitute it for `MANIFEST_HASH`.

~~~sh
python -B -m mechrunbook assemblies tools
python -B -m mechrunbook assemblies build examples/assemblies/nest.json --out pair
python -B -m mechrunbook assemblies verify pair --expect-sha256 MANIFEST_HASH
python -B -m mechrunbook assemblies build examples/assemblies/wrong_axis.json --out fault
~~~

~~~python
import json
from pathlib import Path
from mechrunbook import assemblies

q = json.loads(Path("examples/assemblies/nest.json").read_bytes())
result = assemblies.build(q, out="study")
audit = assemblies.verify("study", expect_sha256=result["manifest_sha256"])
assert audit["verified"] and audit["status"] == "OK"
for rev in audit["rounds"]:
    print(rev["revision"], rev["instances"], rev["recompute"])
~~~

[双工装](nest.json)的两块板分别有一个 Ø8.2 通孔，配 Ø7.8 轴段。A 版中心距 46 mm，B 将中心距改成 48，C 选板厚 10 的配置，中心距恢复 46。B 仅重算第二组的两个定位、两项接口和一对布尔交集。[偏心换件](wrong_axis.json)的 B 版将第二组销的实体轴线偏移 0.1 mm。直径间隙 0.4 mm，故无干涉，但同轴要求失效。末版成功时 `last_status` 为 `OK`，整包仍返回 `FAIL`。

[Two nests](nest.json) use Ø7.8 pilots and Ø8.2 holes. Revision B changes the pitch from 46 to 48 mm. Only the second nest moves. C selects a 10 mm plate and returns to the standard pitch. In the [negative example](wrong_axis.json), a 0.1 mm eccentricity fits within the radial gap. The measured axes still disagree. Expect `WRONG_AXIS` and no interference. A successful final round leaves B in `failed_revisions`.

## 请求 / Request

- `schema=1`，`units="mm"`，`angle_unit="deg"`。`drivers` 定义独立数值和派生标量。用 `$pitch` 直接引用，`=$d+0.4` 计算，支持[受限表达式](../machine/graph.md)中的算术与函数。标量驱动可以用于尺寸、姿态、阵列、基准和接口限值。禁止环依赖。
- Use numeric independent drivers and scalar formulas. Each revision starts from the base, then applies its named `configuration` and its own changes. `drivers` overrides independent inputs, `suppress` lists occurrence paths and `replace` maps leaf paths to new part codes. Suppressions and substitutions from the two layers must have distinct targets. Only the revisions requested are analyzed. No state carries over as a design input.
- `parts` 的每项给出 `material` 标识、正值 `density_kg_m3`、单实体 [solid](../../docs/solid.md) 规范 `solid` 和可选的 `datums`。重量按提供的密度计算。`groups` 每项含 `children` 和可选的 `mates`。`root` 是根组名。名称使用字母开头的 ASCII 字母、数字和下划线，总长至多 64。每个子项指定 `id` 和一个 `part` 或 `group`，变换为先绕自身原点处的 `axis` 旋转 `deg` 度，再在父坐标系平移 `at_mm`，缺省为零转角、Z 轴、零平移。
- Each child may have `repeat` containing integer `count` and parent-frame `step_mm`. Generated names use `_1`, `_2` and so on. Instance paths use `/`, with no leading slash. An interface within a group refers to its descendants, as in `insert_2/pin.pilot`. Each repeated group gets its own copy of the contract. Suppressing a group also suppresses its children and internal checks. Suppressing one endpoint of an active check fails unless `optional` is explicitly true.
- 多轮 `revisions` 中的每个 `id` 唯一。每轮均依次应用基础输入、所选配置、本轮变更。`suppress` 列出要停用的路径，`replace` 将具体零件路径映射到替换件名。只允许改独立驱动量。配置及本轮不能重复指定同一抑制或替换目标。只有实际请求的轮次参与判定。

## 几何接口 / Interfaces

- `shaft` 和 `bore` 基准按零件局部坐标中的轴段中点 `center_mm`、`axis`、`diameter_mm` 选择一个完整、未开缺口的内或外圆柱面。模型核对真实曲面、方向、尺寸、面积和轴向范围。`plane` 用面内点 `point_mm` 和外法向 `normal` 选择有限平面。点不可落在孔内或边上。找不到唯一匹配则失败。
- A `fit` checks shaft `a` against bore `b`. `clearance_mm` is an inclusive two-element band on **diametral** clearance. `engagement_mm` is the required minimum axial overlap. Opposite axis signs are allowed. A `contact` checks opposing planar faces, separation and a shared patch over 1e-8 mm². Position and size comparisons use 1e-6 mm and unit-direction differences use 1e-8. These are numerical thresholds for nominal geometry.
- `fit` 检查 `a` 轴与 `b` 孔，同轴、直径间隙区间和最小轴向啮合长度分别判定。`contact` 要求两面法向相反、间距满足 1e-6 mm 数值阈值、接触交面大于 1e-8 mm²。换件保持原安装变换，逐项复核原接口。至少一个接口须参与实际校核。未参与配合的原基准须仍能在替换件的同名面上按原选择条件找到。检查范围仅覆盖声明的基准和配合。
- Replacement preserves the placement. Original and new datum names and types must agree for every original reference. The declared active contracts control mated faces. An unused original datum must still select its corresponding surface on the replacement. `reference_parts` records displaced originals no longer in the active BOM. `without_mates` identifies occurrences with no active contracts. No automatic constraint solving or inference of unlisted interfaces is performed.

## 复算与边界 / Replay and scope

`r001.step` 等为具名 STEP 装配。`r001.json` 中 `occurrences` 与 `readback.occurrences` 以 `/` 为根。右手坐标系的 3×4 矩阵将局部列向量映射到父级或世界坐标，末列为 mm。`r001-bom.csv` 按直接父装配列数，`bom.flat` 为总用量。层级质量含全部下级，不能把各层重复相加。`parts` 给出解析后的特征、实体 B-rep 摘要、实测基准和质量。每轮重新导出并读回 STEP，核对装配树、产品、实例名和全局位姿，对每一产品核对实体数、体积、重心、包围盒、交集体积和基准。

The STEP file includes a product hierarchy. Variant subassemblies share a definition only when all ordered child names, products and placements agree. Read `r001.json` for local and world 3×4 transforms, measurements, STEP readback, driver dependencies, occurrence changes and checks. `r001-bom.csv` groups direct children by parent. Use `bom.flat` for total part counts. The component mass includes descendants. `geometry_sha256` binds placements and actual local B-reps. `step_sha256` binds the exchanged bytes. The input hash covers canonical `input.json`.

`build` 只在同次调用的相邻轮次间，凭完整解析参数、真实几何摘要、位姿与配合合同构成的分项内容键复用内存结果。每轮重新遍历全体实例对，三轴包围盒存在正重叠时查实体布尔交集，大于 1e-7 mm³ 为干涉。`work` 列出重算、复用及移除的对象。`verify` 不使用上一轮的计算结果，逐轮全算并逐字节复核文件清单和全部产物。

Reuse is local to adjacent rounds in one build. There is no trusted external cache. Every pair is screened again by world bounds. Positive box overlap on all axes needs a solid intersection test. Common volume above 1e-7 mm³ fails. `verify` computes every result again, including hits in the original reuse plan. It checks the retained manifest pin, version, exact inventory and every byte. `verified=true` means faithful reproduction, including reproduced failures. Keep the same package and kernel versions.

单次请求最多 16 轮、32 个配置、128 个零件定义、128 个组定义。每轮展开至多 768 个节点、512 个启用零件、4096 项接口。规范请求至多 1 MiB。退出码 0 为限定计算完成，1 为至少一轮失败，2 为调用、输入、依赖或证据有误。静态名义模型未验证运动、载荷、真实配合公差、宿主配合、现场制造和安全。

Limits are 16 rounds, 32 configurations, 128 part definitions, 128 group definitions, 768 expanded nodes, 512 active parts, 4096 interfaces per round and 1 MiB canonical input. Exit 0 covers the requested static calculation. Exit 1 preserves any failed round. Exit 2 signals an invalid call, input, dependency or evidence. Motion, tolerances, loads, native mates, manufacturing and safety remain outside this calculation.
