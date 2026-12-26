# 同一模型的整机复算 · Replaying an integrated machine

[合成计算图 · Graph](integrated.json) · [途中相交 · Collision](integrated-fail.json) · [带装配和图纸 · Design](integrated-design.json)

示例需要 [OCP](../../docs/solid.md)。从项目根目录运行并为每次写入选择新目录。使用首次独立留存的清单摘要替换下文的 HEX。

The examples require [OCP](../../docs/solid.md). Run in the repository root, use a fresh output directory and replace each HEX with the independently retained digest from that run.

~~~sh
python -B -m mechrunbook machine tools
python -B -m mechrunbook machine run examples/machine/integrated.json --out rotary
python -B -m mechrunbook machine verify rotary --expect-sha256 HEX
python -B -m mechrunbook machine run examples/machine/integrated-fail.json --previous rotary --expect-sha256 HEX --out low
python -B -m mechrunbook design tools
python -B -m mechrunbook design run examples/machine/integrated-design.json --out drawings
python -B -m mechrunbook design verify drawings --expect-sha256 HEX
python -B -m unittest tests.test_integrated_graph
~~~

## 中文

### 能复算什么

合成回转工位有四件，装机质量 4.859375 kg。独立末端载荷算例采用 3 kg 质点、96 mm 力臂，按转臂和工具的质心惯量加平行轴项，以 8 rad/s² 计算惯性转矩，结果约 0.270524 N·m。未计传动损失、冲击、制动和驱动器热限。空载转动与该载荷工况分开。

挡柱中心高 86 mm 时，0° 到 180° 的两个方向均通过名义长方体分离检查。把中心降至 42 mm 后，端点仍分离，途中有实体相交。请比较 `nodes.route.first_block` 与 `nodes.route.witness`。首个未证明区间比相交证据早。两份输入只改了挡柱高度。复验重建先前输入，当前修订只需重算 `plant` 和 `route`。

`nodes` 保留单项 Python API 的原结论。每个 `reviews` 条目另有 `raw_status`、`binding_status`、有效 `status`、`gaps` 和摘要。声明的实例子集之外列于 `outside_scope`。存在未绑定、过期或覆盖不足的证据时，即使原结果为 PASS，也会阻断依赖项。原始相交、疲劳超限及其他已知失败仍为 FAIL。宿主异常保留 ERROR，同时可读 `functional_status` 和 `host_status`。退出码依次为限定通过 0，失败 1，输入或宿主错误 2，待验 3。成功回放只表示重建一致。

### 模型、复核与装配

- `model` 的 `parts` 和 `nodes` 使用 [assembly](../assembly/README.md) 的零件配方和父子树。每个实例有唯一 ID，零件可重复。给出 `revision`、`units`（mm、deg、kg、s、N）和 `frame`。world 为外部世界系，其他基准必须给 `world_pose`，内含 `xyz_mm` 与三个右手正交列向量组成的 `basis`。各结果按该命名基准和零关节位移表达。质心惯量为沿基准轴的 3×3 矩阵，单位 kg·m²，保留非对角项。实际 STEP、BOM 和图纸由 design 生成。
- 保留旧图的 `sweep` 平面圆盘操作。新增 `sweep_review`、`structural`、`articulation` 和 `reopen`，各自 `args` 接受单项请求或图内引用。图的 `integration.model` 指向模型节点。用 `required` 数组列必需的操作名，`reviews` 按节点名列规则。每条规则的 `instances` 把全部受检对象逐一映射到不同的实体实例。需要整套实例时设 `require_all=true`。用 `expect` 把请求内指定路径与冻结条件或上游字段逐一核对。按规范化 JSON 精确比较，整数和浮点数的写法须一致。
- [连续扫掠](../sweep/README.md)由工具现场重算，通常无需外证摘要。规则指定 `mode`，path 和 domain 另列 `scope`。工具核对零角时的实体外界、长方体体积或包络包含、串联转轴、轴心及限位。安装例绑定零位几何。路径与角域复核的净空不能小于装配要求，允许贴合的实例对必须包含在装配许可内。design 的 `path_links` 要求所映射的装配采样段落在一条同向直线角路径段内，逆向须启用双向检查。多段合并、工件停放替代随动、超出比较预算均保留待验。`continuous_reviews` 仅覆盖点名对象、路径和状态。`assembly_continuous_check` 及旧 `continuous_check` 仍为 false，装配实体与装入顺序只做离散检查。
- [结构](../structural/README.md)由 `plan.geometry` 键映射实例，摘要来自 `instances.<id>.geometry_sha256`，即已解析实体配方的图摘要。核对版次、实例质量和内部求解绑定。将净载等工况列入 `context`，用 `expect` 检查数值相符。示例只有两个合成四面体材料点及简化模态证据，不能证明全场应力或实物精度。
- [转轴](../articulation/README.md)按 `links` 对应关节链。模型工作行程为每端 `work_deg` 减去 `home_deg`。示例复用合成止挡记录，刚体仅代表链接，槽爪和传动细节未建模，真人手拖仍待验。
- [复开](../reopen/README.md)按 `bodies` 键核对版本、体积、面数和质心。若给了原生位姿，另列 `peers` 将同级文件名对应到实体实例。图只审记录，不沿输入路径打开文件。未读本机包时 `package_status=NOT_RUN`。示例的文件摘要、进程记录均为合成。需要对本地清单复算时用独立的 `reopen review INPUT --package DIR`。若为 AP203 或 AP214，design 另用 `exchange_links` 比较同范围 STEP 字节摘要。即使一致，也不证明宿主已成功打开。
- design 的装配必须与模型的已解析 `parts`、`nodes` 完全相同，可分别引用 `$plant.parts` 与 `$plant.nodes`。图纸版次可引用 `$plant.revision`。这类技术核对并不授予制造、采购、运行或安全放行。

### 如何生成和复验证据

合成应力例的四面体坐标仅为单元局部算术示例，不提供实体网格定位。缺少关联参数只会挡住相应的验收，仍可执行的单项复核会保留相交、失败与异常。

先在真实求解或记录采集时调用下面的绑定函数。它涵盖操作、已解析请求、版次、坐标、单位、所选几何和上游安装链以及额外工况。修改几何或载荷后重新生成受影响的原始证据。单独刷新摘要无法证明数据来源。示例代码只核对现成记录，并展示改厚后的阻断。

~~~python
import json
from pathlib import Path
from mechrunbook import machine, design
from mechrunbook.machine.expressions import resolve

doc = json.loads(Path("examples/machine/integrated-design.json").read_bytes())
g = doc["calculation"]
env = dict(inputs=g["inputs"], requirements=g["requirements"])
plant = machine.model(resolve(g["nodes"]["plant"]["args"], env))
rule = g["integration"]["reviews"]["strength"]
pin = machine.review_binding("structural", g["inputs"]["strength"], plant,
                             rule["instances"], resolve(rule["context"], env))
assert pin == g["inputs"]["strength_binding"]
original = design.run(doc, out="nominal")
g["inputs"]["arm_mm"] = 24
changed = design.run(doc, previous="nominal", out="thick",
                     expect_sha256=original["manifest_sha256"])
assert changed["status"] == "UNVERIFIED"
assert changed["revision"]["bom_changed"]
assert changed["revision"]["parts"]["Arm"]["drawing_changed"]
assert design.verify("thick", expect_sha256=changed["manifest_sha256"])["verified"]
~~~

CLI 对应 `design run INPUT --previous DIR --expect-sha256 HEX --out NEW_DIR`。一次修订只允许改变 machine 的 `inputs` 或 design 的 `calculation.inputs`。复验会依次重建至多 32 组历史输入，检查整套文件、历史失败及清单摘要。单项请求写在 `reviews/request_<节点>.json`，design 在 `calculation/` 下包含同一套文件。用输出的 `reviews.<节点>.request_sha256` 核对这份规范化请求字节。单独的梁求解器也可用 `fea verify DIR --expect-sha256 HEX` 核对清单。

## English

### Interpreting the example

The four physical occurrences weigh 4.859375 kg. The torque screen uses a separate 3 kg tip load at 96 mm, the centroidal inertias of the arm and tool, the parallel-axis theorem and 8 rad/s². This yields approximately 0.270524 N·m before losses, impact, braking and thermal checks. The swept path is unloaded. Coordinates in the synthetic stress records are element-local and do not locate a mesh in the physical model. Missing binding inputs leave independently computable failures visible. The structural example has two synthetic tetrahedral material-point witnesses and a simplified modal check. Physical transmission and stop geometry are idealised. The simulated motion and file records cannot establish actual CAD, manual dragging, manufacturing, procurement or operational approval.

With the post at 86 mm, the nominal boxes separate through 0° to 180° in both directions. Moving its center to 42 mm leaves both sampled endpoints clear but produces an intersection. Read `nodes.route.first_block` separately from `nodes.route.witness`. The earliest unresolved interval precedes the overlap witness. Only `plant` and `route` need new computations for this revision.

Each raw Python result stays in `nodes`. Each `reviews` row separately reports `raw_status`, `binding_status`, effective `status`, `gaps`, digests and any instances `outside_scope`. A missing, stale or incomplete binding blocks downstream use. Known failures survive missing evidence. An abnormal host exit takes precedence while preserving both host and functional findings. Exit codes are 0 for scoped pass, 1 for failure, 2 for malformed input or host error, and 3 for unresolved evidence. A successful replay establishes consistency only.

### Preparing another case

1. Use [assembly](../assembly/README.md) part definitions and occurrence tree in the `model` node. Supply a revision and the exact length, angle, mass, time and force units shown in the example. Values use the named `frame` at zero joint displacement. A non-world frame requires a `world_pose` with `xyz_mm` and three right-handed orthonormal basis columns. The inertia tensor is centroidal in the datum axes, in kg·m². Repeated parts have distinct instance IDs.
2. The legacy `sweep` still uses planar discs. Give `sweep_review`, `structural`, `articulation` and `reopen` their native review inputs as `args`, inline or by reference. Name the physical model under `integration.model`. Freeze mandatory operation names in `required` and the node rules in `reviews`. Map every review entity to a distinct physical occurrence in `instances`. Set `require_all` for whole-model coverage. Use `expect` to compare review paths with explicit criteria or resolved upstream values. Canonical comparisons distinguish JSON integers and floats.
3. The [sweep](../sweep/README.md) rule declares `mode` and, except for installation, `scope`. The graph computes this review directly and checks zero-angle extents, box volume or envelope containment, serial hinge lines and limits. Installation uses zero-position geometry. A path or domain check must cover the assembly clearance. Every allowed seating pair in the applicable state must also be allowed by the assembly. In a design, `path_links` checks each mapped assembly sample segment against one signed straight segment, allowing reverse travel only when declared. Docked payloads cannot cover held motion. An uncovered segment or comparison budget overrun remains unresolved. `continuous_reviews` describes those individual scopes. The full assembly and assembly insertion checks remain sampled.
4. Use the Python pattern above when capturing fresh external evidence. `review_binding` covers the operation, resolved review, revision, frame, units, relevant part recipes, placements through the parent chain and extra `context`. Regenerate the underlying evidence after a change. Digest consistency cannot authenticate its provenance. [Structural](../structural/README.md) geometry keys map to occurrence recipe hashes from `instances.<id>.geometry_sha256`. The graph checks revision and per-instance mass in addition to the structural solver binding. Tie load values to upstream data with both `context` and `expect`. [Articulation](../articulation/README.md) maps the ordered links to hinges whose travel is `work_deg` minus `home_deg`.
5. [Reopen](../reopen/README.md) maps body IDs and compares revision, center, volume and face count. Supply a separate `peers` map from native filenames to occurrences when poses are present. The graph follows no recorded paths. Use standalone `reopen review INPUT --package DIR` to inspect a chosen package. Otherwise package verification remains NOT_RUN. For AP203 or AP214 records a design also checks a matching STEP digest in `exchange_links`.
6. In design, reference `$plant.parts`, `$plant.nodes` and `$plant.revision` to share recipes, placement and sheet revisions. Change only graph inputs in a revision. Both commands accept `--previous DIR --expect-sha256 HEX` with a fresh output directory. Verification rebuilds up to 32 prior input sets and compares the full file set. Reuse follows consumed values and model branches. File changes and the previous verdict appear in `revision`. Inspect the resolved requests under `reviews/request_<node>.json` or the design's `calculation/` subtree. Their `request_sha256` values pin the canonical bytes for standalone CLI replay. The separate beam solver also accepts `fea verify DIR --expect-sha256 HEX` for manifest verification.
