# 连续实体间隙与装拆寻路 · Solid clearance and access routes

从源码根目录运行。需要与 [solid](../../docs/solid.md) 相同的可选 OCP 8 绑定。示例均为合成数据。Windows 隔离启动器可读会话变量 `MECHRUNBOOK_OCP` 指定的可信绝对目录。

Run at the source root with the optional OCP 8 bindings used by [solid](../../docs/solid.md). The Windows launcher accepts a trusted absolute parent directory for OCP via `MECHRUNBOOK_OCP`. All examples are synthetic.

~~~sh
python -B -m mechrunbook tools
python -B -m mechrunbook contact tools
python -B -m mechrunbook contact review examples/contact/bore.json
python -B -m mechrunbook contact review examples/contact/arc.json
python -B -m mechrunbook contact review examples/contact/handoff.json
python -B -m mechrunbook contact review examples/contact/service.json
~~~

~~~python
from pathlib import Path
import json
from mechrunbook.contact import review

data = json.loads(Path("examples/contact/arc.json").read_bytes())
result = review(data)
print(result["reason"], result["witness"]["time_s"], result["witness"]["volume_mm3"])
~~~

| 输入 · Input | 预期 · Expected | 对照 · Control |
|---|---|---|
| [bore](bore.json) | PASS | 直径 6 mm 的销穿过直径 10 mm 的孔。Pin traverses a bored bush. The boxes overlap and the true minimum radial gap is 2 mm. |
| [clearance](clearance.json) | FAIL | 偏心 1.5 mm，实隙 0.5 mm，小于要求的 1 mm。The eccentric pin violates clearance without intersecting material. |
| [budget](budget.json) | UNVERIFIED | 同一穿孔问题只允许一次检查，区间待验。One pair check leaves cells unresolved. |
| [arc](arc.json) | FAIL | 平移并转动。0、2、4 s 都分离，1 s 实交体积 4π mm³。The combined slide and turn hits between three clear samples. |
| [domain](domain.json) | PASS | 一整圈与径向全行程的笛卡尔积。All combinations of angle and radial stroke. |
| [handoff](handoff.json) | PASS | 夹取、抬起、带件越障、落座、释放。Ten contact patch measurements at the specified vertices give 4π mm² each. |
| [jump](jump.json) | FAIL | 圆件交接中心不变但朝向跳变 90°。A rotation discontinuity blocks the transfer even with identical occupied geometry. |
| [install](install.json) · [remove](remove.json) | PASS | 直线受阻，沿侧向绕开。A part moves around the wall in either direction. |
| [service](service.json) | PASS | 工具和预留空间一起进退，绕至横向 10 mm。The socket and required access volume make a round trip. |
| [blocked](blocked.json) | FAIL | 横移网格止于 7 mm，工具或其维修空间受阻。Every exit across a cut in this grid has a witnessed violation. |

## 输入与坐标

- `schema` 固定为整数 1。写明修订 `revision`、世界坐标系标识 `world_frame`、非负净间隙 `clearance_mm` 和全局检查次数 `budget`。长度 mm、角度 deg、时间 s。所有下标从 0 开始，世界系为 frame 0，第 i 个关节产生 frame i，关节从 1 编号。
- `joints` 按父先子后排序。每项含唯一 `id`、父帧 `parent`、父系偏移 `offset_mm`、单位向量 `axis`。先偏移，再按 `limits_deg` 绕轴右手转动或按 `limits_mm` 沿轴平移，二选一。各构型向量按关节数组顺序给值。关节可分叉。
- `bodies` 每件含唯一 `id`、`role`、局部 [solid 配方](../../docs/solid.md) 和安装位姿。角色为 `fixture`、`part`、`payload`、`tool` 或 `access`。最后一项指必须腾空的实际预留体积，须与工具本体分开建模。所有列入的物体始终存在，逐对检查，包括固定件之间。需检查地面、护罩或其他工位时建出相应实体。
- 单一位姿用 `mount`。随工况换装时用 `mounts` 逐一列全本次 `states` 的不同状态名。每个位姿含 `frame` 和局部原点 `origin_mm`，可同时给 `axis` 与 `angle_deg` 使实体先绕自身原点转动再平移。交接时对同一实体比较两侧局部坐标架，旋转矩阵差的 Frobenius 范数限 10⁻⁹，原点误差加该范数乘最远点半径的上界限 10⁻⁶ mm。
- `contacts` 可选。每项用 `state`、`pair` 和相同顺序的 `faces` 指定允许接触的两外支承面。面名限各实体局部极值平面上的 `+x`、`-x`、`+y`、`-y`、`+z`、`-z`。仅相向法向残差不超过 10⁻⁹ 且全段不越过支承面时允许小于净隙，支承面计算容差 10⁻⁷ mm。实测正交集仍失败。允许接触本身不要求接触。要检查实际贴合时，补充路径或寻路顶点编号 `touch_at` 及 `minimum_area_mm2`，复算该状态下指定两组实体面的布尔公共面积。

## 模式与判读

1. `path` 需要构型数组 `path`、严格递增的非负 `time_s` 和每段一个 `states` 名。每两个节点间各关节按相同时间分数有符号线性插值，可跨多圈。反向轨迹和返回过程应明确列出。
2. `domain` 对每个不同的 `states` 名单独检查所有关节限位的闭区间乘积。这里只检给定安装关系，不推断状态切换可行。全域包含未必同步到达的组合。
3. `route` 指定 `operation` 为装入 `install`、拆下 `remove` 或维修 `service`。按顺序给 `waypoints` 和每程一个状态。每轴 `grid` 坐标严格递增、在限位内并包含相应路点。广度优先搜索相邻坐标，每条边只动一轴，全段复核通过后方可走。装拆每程须驱动零件或工件的关节，维修每程须驱动工具或所需空间的关节。并行带动、预装组以及换装通过父帧和安装关系指定。阻断只证明给定网格内无可走的边序列。增设坐标、联动多轴或改变工序可能得到其他结果。
4. `witness` 中的 `q` 和 `time_s` 是发现违规的构型与时刻。`cell`、`interval` 和 `time_interval_s` 表示受检区间。未定位首次接触，也不能把见证扩展到整段。`intersection` 对应正体积实交，`access_obstructed` 为占用预留空间，`clearance` 还可因正间隙不足而触发。看 `unresolved`、`pending_cells`、`earlier_unresolved` 和预算中断时的其余待验示例。寻路时另看 `cut_examples`、`unresolved_edges` 及 `representative`。
5. 仅 `PASS` 通过所列名义几何判据，`FAIL` 保留违反项，`UNVERIFIED` 必须阻断。退出码依次为 0、1、3，错误为 2。需锁定原始请求时给 `--expect-sha256 HEX`，CLI 输出 `request_sha256` 对应原字节，`input_sha256` 对应规范化 JSON。仅在相同环境复算。审核 `body_metrics`、工况、范围及未建模项后再判断工程意义。

## English contract

Use integer `schema=1`, a `revision`, a `world_frame` identifier, nonnegative `clearance_mm` and one global `budget`. Coordinates use millimetres, degrees and seconds. Frame 0 is world. Joint i, numbered from 1, creates frame i after its earlier `parent`. Translate by the parent-frame `offset_mm`, then turn right-handed about a unit `axis` with `limits_deg` or slide along it with `limits_mm`. Give each joint a unique `id`. Coordinate vectors follow array order. Branches are allowed. Vertex and segment indices start at zero.

Give each body a unique `id`, a `role`, a local [solid recipe](../../docs/solid.md) and a `mount`, or `mounts` keyed by exactly the distinct states in this request. In the specified `frame`, apply the optional `axis` and `angle_deg` about the part origin before shifting by `origin_mm`. Frame continuity at changes of state includes rotation, even on symmetrical parts. Limit the Frobenius norm of rotation change to 10⁻⁹. Translation error plus this norm times a radial bound must stay within 10⁻⁶ mm. All listed pairs remain in scope, including stationary ones. Model fixtures, parts, payloads, tools and disjoint required access volumes using `fixture`, `part`, `payload`, `tool` and `access`. Include physical floors and obstacles as solids.

Each optional contact declares one `state`, a `pair` and corresponding local `faces`. Use exterior planar faces at coordinate extrema such as `+z` and `-z`. A plane allowance requires opposing normal residual at most 10⁻⁹ and separation across the entire cell within 10⁻⁷ mm of the supporting plane. Positive common volume still fails. To require actual mating at specified vertices, supply `touch_at` and `minimum_area_mm2`. This measures the common area of the named face sets in that state. With no area requirement the contact only permits reduced clearance. An area within max(10⁻⁸ mm², 10⁻⁸ times the threshold) of the minimum remains unresolved.

- For `path`, list configurations in `path`, increasing nonnegative times in `time_s` and one name in `states` per segment. All coordinates follow the same time fraction in signed linear interpolation. List any return travel explicitly.
- For `domain`, name every state once. Check the closed product of all joint limits separately for each mounting state. Handoffs require a separate path.
- For `route`, set `operation` to `install`, `remove` or `service`, give ordered `waypoints` and a state for each leg. The sorted, strictly increasing `grid` per joint must contain the waypoint coordinates within limits. A leg must drive a part or payload for installation or removal, a tool or access volume for service. Breadth-first search follows adjacent grid coordinates one joint at a time. Only fully checked edges are traversable. A rejected cut proves infeasibility only on this finite graph. An unresolved outgoing edge leaves the cut unverified.

## 计算方法与限制 · Method and limits

复用 [sweep](../sweep/README.md) 的坐标与分离轴计算。盒体由重建的实体自动提取。先查包络，间隙不足以证明安全时才进行 Open CASCADE 实体布尔交和距离计算。共同祖先的刚体运动可约去，剩余转轴按下游全伸长半径与半角域界定弦长，移动轴按半行程，逐项相加。用中点距离扣除该位移界和内核余量。不能证明的区域继续细分。结果中的 `clearance_lower_mm` 仅汇总未用接触豁免的已证区间，不能当作测得的最小间隙。安装、拆下和工具路径均按输入的几何范围复核，未包含现场公差、夹紧力、受力变形、控制器插补误差、制动距离、实机或安全放行。

Oriented boxes are derived from rebuilt solids. The [sweep](../sweep/README.md) separating-axis screen accepts a cell when a projected gap exceeds clearance plus point travel and padding. Remaining pairs use Open CASCADE solid distance and, where boxes can overlap, non-destructive Boolean common volume summed over all connected regions. Common ancestors cancel in the relative frame. For each remaining rotation a half-span θ in radians contributes at most 2 R sin(min(π, θ)/2) with R bounding the downstream reach at full extension. Each slide adds half its span. A midpoint distance less these travel bounds and padding must exceed clearance for separation. Padding is 2×10⁻⁶ mm plus four times the sum of both maximum topology tolerances. The support-plane test projects joint motion distal first while upstream axes retain their midpoint directions. Synchronized slide projections add with signs along a path and in absolute value over a domain.

Unresolved cells subdivide, using the largest travel contribution in a domain. `clearance_lower_mm` covers separation certificates only and excludes cells using the contact allowance. `projection_mm` is a screening value. Read sampled `q` and `time_s` in a `witness` separately from the enclosing `cell` or interval. A witness identifies one violation, with no earliest-time guarantee. Positive common volume gives `intersection` or, for a reserved volume, `access_obstructed`. A positive distance can still violate `clearance`. Inspect `unresolved`, `pending_cells`, `earlier_unresolved` and additional pending examples on interruption. For failed routes inspect the cut counts, representative and up to 12 cut examples. Counts include trials on rejected alternatives.

Use 1–16 joints, 2–64 bodies, up to 32 distinct states, 2,000 path segments or 32 route legs, and at most 100,000 grid vertices. One pair evaluation in a cell or a required face measurement consumes one check. The global budget is 1–1,000,000. Maximum subdivision depths are 28 for lines and 48 for domains. The pending queue is limited to 65,536 cells. Kernel uncertainty, exhaustion, unproved touching or threshold ambiguity block acceptance. Results rely on nominal B-reps and numerical kernel tolerances. They do not cover omitted geometry, physical fits, gripping force, deflection, controller interpolation, braking, machine operation or safety release.

Exit codes are 0 for discovery or scoped PASS, 1 for FAIL, 2 for errors and 3 for UNVERIFIED. Pin the original CLI request with `--expect-sha256 HEX`. Compare `request_sha256` against its original bytes, `input_sha256` against canonical JSON and `body_metrics` against the intended solids. Replay with the same kernel and source versions.

