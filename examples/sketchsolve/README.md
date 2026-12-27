# 草图求解与连续改版 · Sketch constraints and revisions

给点和圆初值，再以尺寸和几何关系求解。通过局部秩与间距检查的草图可以驱动 [featuretree](../featuretree/README.md) 重建实体。使用 Python 3.12 和 NumPy。建模及模型复算另需 [OCCT](../../docs/solid.md)。发现入口无需加载数值库或几何内核。

Give initial point and circle estimates, then constrain the geometry. The solver checks local rank and user-supplied margins before passing evaluated dimensions to an editable feature tree. Use Python 3.12 and NumPy. Building or replaying models also requires OCCT. Tool discovery loads neither dependency.

~~~sh
python -B -m mechrunbook sketchsolve tools
python -B -m mechrunbook sketchsolve solve examples/sketchsolve/link.json
python -B -m mechrunbook sketchsolve solve examples/sketchsolve/conflict.json
python -B -m mechrunbook sketchsolve solve examples/sketchsolve/singular.json
python -B -m mechrunbook sketchsolve build examples/sketchsolve/flange.json --out run-a
python -B -m mechrunbook sketchsolve verify run-a --expect-sha256 HASH
~~~

把 HASH 换成首次构建时独立保留的 `manifest_sha256`。每次构建写新目录。Python 返回的 `revisions` 按输入顺序排列。用户自定义名称区分大小写，若名称只差大小写，建议用 Python 的 `json` 读取。

Replace HASH with the original independently retained `manifest_sha256`. Build into a fresh directory each time. Python returns revisions in input order. Names are case sensitive. Use a case-sensitive JSON parser for keys that differ only by case.

~~~python
import json
from pathlib import Path
from mechrunbook import sketchsolve

job = json.loads(Path("examples/sketchsolve/flange.json").read_bytes())
job["revisions"].append({"id": "rotate", "set": {"phase": 35}})
answer = sketchsolve.solve(job)
for r in answer["revisions"]:
    print(r["id"], r["rank"], r["dof"], r.get("changed_features"))
built = sketchsolve.build(job, out="run-b")
again = sketchsolve.verify("run-b", expect_sha256=built["manifest_sha256"])
~~~

## 先读实例 · Reading the examples

- [相交圆心距](link.json)中 A、B 固定，相距 6 mm，P 至二者的距离均为 5 mm。初值选择上支解 (3, 4)。改变 P 的初值使纵坐标为负可得下支解。将跨度改至 10 mm 见[相切例](singular.json)，此时一阶自由度为 1，无法据此推断存在可运动分支。超过 10 mm 则两边之和小于第三边。另见[线性矛盾](conflict.json)。
- The two 5 mm distances in [link](link.json) meet at (3, ±4) with a 6 mm span. The initial guess selects a branch. At a [10 mm span](singular.json) the one-dimensional tangent null space gives no evidence of finite motion. A longer span violates the triangle inequality. [Conflicting coordinates](conflict.json) give a separate linear inconsistency witness.
- [合成法兰](flange.json)同时更换孔系规格、孔数和中心孔。M6、M8 对应的数字与最小间距均为本例假设，没有引用标准或校核螺接承载。新增 `rotate` 改版只更新孔组转角。体积相同也要核对孔位。
- The synthetic [flange](flange.json) edits the fastener row, count and centre bore together. Its size table and minimum gaps are example assumptions without standards or fastening qualification. The additional `rotate` edit moves only the mounting pattern. Compare hole centres even when volume stays constant.

| 修订 Revision | 孔数 Count | 通孔 / 沉孔 × 深度 Through / counterbore × depth (mm) | 分度圆 PCD (mm) | 外径 × 厚度 OD × stock (mm) | 体积 Volume (mm³) |
| --- | ---: | --- | ---: | --- | ---: |
| base · M6 | 4 | 6.6 / 11 × 6.5 | 68 | 93 × 12.5 | 75964.542886 |
| large · M8 | 6 | 9 / 15 × 8.5 | 84 | 113 × 14.5 | 122452.605753 |

## 输入 · Request

`schema="sketchsolve/1"`、`units="mm"` 和 `id` 必填。坐标是二维草图局部坐标。点名与圆名不可重复。标识符按 `[A-Za-z][A-Za-z0-9_]{0,47}`，数值须有限且绝对值不超过 10⁷。最多 96 个未知数、144 个约束对象、256 个参数、含基线 12 版，所有版本合计展开至多 512 个实体操作。规范化请求不超过 1 MiB。

Supply `schema="sketchsolve/1"`, `units="mm"` and an `id`. Use distinct point and circle names in a planar frame, ASCII identifiers matching `[A-Za-z][A-Za-z0-9_]{0,47}`, and finite scalars up to 10⁷ in magnitude. Limits are 96 unknowns, 144 constraint records, 256 parameters, 12 revisions including the base, 512 expanded operations overall and a 1 MiB canonical request.

| 字段 Field | 约定 | Contract |
| --- | --- | --- |
| `points`, `circles` | `points` 按名称给 [x,y] 初值。可选圆用 `{"center":"P","radius":3}`。共享圆心复用点坐标。 | Provide initial [x,y] for each named point. Optional circles refer to a centre point and add a radius unknown. Guesses impose no dimensions. |
| `parameters`, `families` | 可选数值或依赖表达式。可选规格表用 `select` 选一行，`rows` 的每行列名相同，数值列与参数不可重名。 | Optional number or formula drivers. Each family selects one row of a numeric table with common columns. Exported names must be distinct. |
| `constraints` | 每项 `id`、`kind`、有序 `refs`，尺寸项另给 `value`。欠约束可用空列表测试。 | Give each equation an id, kind and ordered references. Only dimensions take a value. An empty list exposes free coordinates. |
| `checks` | 可选。逐项给 `id`、间距表达式 `value` 和最小值 `min`，单位 mm。可用有向差限定解支。 | Optional signed clearance checks in mm. Each id compares a solved value with a minimum derived from parameters. |
| `tree` | build 必填。用 `bindings` 将表达式映射成 59 的参数，`features` 为顺序特征。至少引用一个解出的坐标或半径。 | Required for build. Bind formulas to featuretree parameters and supply its ordered features. Bind at least one solved coordinate or radius. |
| `revisions` | 可选。基线名 `base`，后续每版给唯一 `id`，用 `set` 改独立数值或 `select` 按表换规格。禁止覆盖公式。 | Optional cumulative edits after base. Give each edit a unique id and change numeric drivers or family selections. Derived formulas stay intact. |

参数表达式沿用 featuretree 的受限算术。三角函数按弧度，`heading_deg`、`angle_deg` 输入按度。除长度、角度、计数外无自动量纲推断。可在间距的 `value` 和树的 `bindings` 引用 `x_P`、`y_P` 和 `r_K`，其他参数的定义不能反向引用求解结果。依赖见 `dependencies`。

Scalar formulas use featuretree arithmetic. Trigonometric functions use radians. Explicit heading and angle dimensions use degrees. Supply consistent dimensions and counts, as formula units are not inferred. Solved coordinates `x_P`, `y_P` and radii `r_K` are available to checks and tree bindings. Upstream parameters cannot depend on these unknowns. Inspect `dependencies` for direct references.

## 方程 · Equations

P、A、B、C、D 代表点，K、J 代表圆。线按有向端点顺序给出，直线条件作用于无限延长线。下表前四行需要 `value`。

P, A, B, C and D are points. K and J are circles. Ordered endpoints define a directed line. Incidence and tangency use its infinite extension. Only the first four rows below require a `value`.

| kind | refs | 含义 · Meaning |
| --- | --- | --- |
| x, y | P | 坐标 · coordinate |
| dx, dy, distance, heading_deg | A B | B−A 分量、长度或从 +x 逆时针方向角 · signed component, length or counterclockwise heading |
| radius, diameter | K | 半径、直径 · radius or diameter |
| angle_deg | A B C D | AB 至 CD 的有向转角 · signed turn from AB to CD |
| horizontal, vertical, coincident | A B | 水平、垂直或重合 · horizontal, vertical or coincident points |
| midpoint, on_line | P A B | P 是 AB 中点或在 AB 直线上 · midpoint or incidence |
| parallel, perpendicular, equal_length | A B C D | AB 与 CD 平行、正交、等长 · parallel, perpendicular or equal segment length |
| concentric, equal_radius, external_tangent | K J | 同心、等半径或外切 · shared centre, equal radii or external tangency |
| on_circle | P K | P 在 K 圆周 · point on circle |
| left_tangent | A B K | K 在 AB 左侧并相切，交换端点换侧 · tangent with centre to the left, reverse endpoints for the other side |

## 如何判读 · Interpretation

解析雅可比配合最小二乘牛顿步、回溯和阻尼。每个初值至多 80 步，残差仍超限时可从两个确定性扰动再试。线性残差用 mm，角偏差用 rad，平行和垂直用方向正弦或余弦。后两类乘 10 后与长度残差一起按 10⁻⁸ 阈值检查。行归一后的 SVD 相对秩阈值 10⁻⁷，保留奇异值最小与最大之比不高于 10⁻⁵ 时阻断。与两次偏离解的探针秩作比较。长度低于 10⁻⁵ mm 的退化方向或半径不能通过。局部秩无法证明全局唯一或两版之间全程可行。

A least-squares Newton iteration uses analytic derivatives, backtracking and damping. Each seed gets up to 80 steps. Two deterministic restarts are available after residual failure. Linear errors use mm, angular errors radians and parallelism or perpendicularity a sine or cosine. Multiply the last two kinds by 10 before comparing the maximum to 10⁻⁸. The row-normalized SVD uses a 10⁻⁷ relative rank threshold. A retained singular-value ratio at or below 10⁻⁵, rank loss against two off-solution probes, or a degenerate direction or radius below 10⁻⁵ mm blocks modeling. Local rank cannot establish global uniqueness or feasibility between revisions.

- `unknowns - rank = dof` 是当前点的一阶零空间维数。按 `independent_rows`、`dependent_rows` 对照 `residuals` 的零基行号。`dependent_constraints` 列出参与依赖的约束，未自动删除。冲突和未收敛时秩仅描述当前迭代点。
- `dof` is first-order nullity. The two row sets identify one independent basis and the remaining equations by zero-based residual index. `dependent_constraints` includes all implicated ids. An infeasible or unconverged iterate has only a local Jacobian diagnostic.
- `seed_from` 指上一个数值全约束解，即使它的间距检查失败。`changed_parameters` 和 `changed_dimensions` 对上一版，`changed_features` 对最近可建模的 `compared_with`，按展开后的数值操作比较，并逐版完整重建。
- `seed_from` names the preceding regular solution, including a solution that failed a margin check. Parameter and dimension changes compare consecutive edits. Feature changes compare expanded operations to the last eligible model named by `compared_with`. Each eligible model is rebuilt in full.

| 退出 Exit | 状态 Status | 解释 · Interpretation |
| --- | --- | --- |
| 0 | OK, SOLVED, BUILT | 所请求的离线计算完成 · requested offline calculation completed |
| 1 | FAIL | UNDERCONSTRAINED、REDUNDANT、CONFLICT 或 CHECK_FAILED。冲突给线性矛盾、固定距离或路径不等式证据 · insufficient, dependent, incompatible constraints or failed margin. Conflict reports a linear or distance witness. |
| 2 | ERROR | 输入、引用、几何构建或文件异常 · invalid request, reference, kernel construction or package |
| 3 | UNVERIFIED | SINGULAR 或 NO_CONVERGENCE。无充分矛盾证据时保留未决 · singular, ill-conditioned or unresolved nonlinear solve |

查看 `result.json` 和 `blocking_revisions`。失败版只保留诊断。合格的第 i 版有 `rNN/request.json`、`result.json`、`model.step`、`FeatureTree.cs` 及子清单。根清单覆盖原始输入、各版结果和子文件。verify 重新求解和重建，逐字节及目录核对。历史失败仍影响整包状态，即使后版修复。仅当所有版本通过时，verify 才返回 OK。跨数值库或内核版本的逐字节复现未验证。

Inspect `result.json` and `blocking_revisions`. Only eligible revisions have an `rNN` child package, numbered from zero. Its request, measurements, STEP, C# source and manifest are pinned alongside input and history. Verification recomputes the designs and checks every file and directory. A repaired successor preserves the historical failure. Cross-version byte reproducibility is unverified.

C# 构建器接收解算后的尺寸和几何。原草图关系保存在本模块输入中，不能据此认定它们已写入原生文档。未启动宿主、保存或异地重开。未作制造或安全放行。

The C# builder uses evaluated geometry. Constraint intent remains in the sketchsolve request. Native relation transfer, host execution, saving and reopening require separate evidence. Manufacturing and safety remain unapproved.
