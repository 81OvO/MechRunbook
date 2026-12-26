# 空间转动关节与双向止挡 · Spatial revolute joints and end stops

~~~sh
python -B -m mechrunbook articulation tools
python -B -m mechrunbook articulation review examples/articulation/indexer.json
python -B examples/articulation/indexer.py overshoot | python -B -m mechrunbook articulation review -
python -B -S -m unittest tests.test_articulation
~~~

~~~python
import json
from pathlib import Path
from mechrunbook.articulation import review

data = json.loads(Path("examples/articulation/indexer.json").read_bytes())
r = review(data)
print(r["functional_status"], r["host_status"], r["rank"], r["nominal_dof"])
print(r["trial_summary"][1])
~~~

## 中文

[双轴分度台](indexer.json) 是合成例。第一根轴从 −72° 经 0° 转到 110°，总工作范围 240°。第二根轴斜置且偏心，从 175° 越过 180° 到达 220°。第一轴动时第二轴可联动。四组试验共 35 个姿态，约束矩阵秩为 10，两个名义自由度，实测响应矩阵秩为 2。每侧工作限位比实体挡面提前 1.5°。示例通过数值核对，宿主状态为 `NOT_RUN`。原文件字节可用 `--expect-sha256 HEX` 对照独立留存的摘要。

用[正运动学生成器](indexer.py)替换上面的 `overshoot` 参数即可重放其他反例。

| 参数 | 预期结果 | 核对内容 |
| --- | --- | --- |
| `none` | PASS / 0 | 第二轴过推时拒绝四次，回读都保持在工作限位 |
| `overshoot` | FAIL / 1 | 实际变换继续跟随未截断的指令 |
| `phantom` | FAIL / 1 | 指令变化而位姿冻结，响应秩降至零 |
| `locked` | FAIL / 1 | 最终复开时同心配合锁转 |
| `one-sided` | UNVERIFIED / 3 | 少一侧试验，即使响应秩足够也缺证 |

### 输入约定

采用 `schema=1`，长度 mm，角度 °，弧槽与凸爪按理想圆环扇区建模。先独立保存设计、原始试验、装配版本和几何证据，再按示例转换。本工具只读一份 JSON，字段须与示例对应。标识符由 1 至 64 个英文字母、数字、点、下划线或连字符组成。

1. `basis` 区分 `synthetic` 合成、`api` 程序拖动、`viewport` 程序视口和 `manual` 人工记录。依次给出基座到末端的 `links` 和 1 至 32 个 `joints`，每个关节连接顺序相邻的两件。参考姿态下用共同装配坐标声明配合端面中心 `center_mm`、正向单位轴 `axis`、正交的零度单位方向 `radial` 和初角 `home_deg`。右手角 `work_deg` 和 `hard_deg` 各为递增的一对有符号端点，跨度小于 360°。初角离两个工作端点均须大于 0.01°。
2. `stop` 缺证时填 null。`slot_mm` 和 `key_mm` 依次为内半径、外半径、槽深或爪高。座面为零，深度沿负轴。`slot_deg` 给父件槽两侧的角度，`key_deg` 给关节在 0° 时子件爪两侧的角度。逐端相减得到硬挡角。提供参考姿态下父件、子件的 `vertices_mm` 顶点云及唯一选中的 `pins_mm` 两点。两侧壁各四角必须在对应点云中唯一匹配。两销在工作区间中点径向相反。
3. `sections` 录入独立几何测量。正负方向都要有工作端、硬挡端和刚过硬挡的虚拟几何截面，给出角度、两销距离、实交体积，前两种截面还需对应侧面的间隙和接触面积，其他位置这两项填 null。挡外检查取凸爪尚未越出挡壁的角度。模型按圆周计算落在槽外的爪扇区体积，同时核对槽底、径向间隙和硬挡接触面积。弦长平方为 `h² + (a−b)² + 4ab cos²((q−m)/2)`，其中 a、b 为两点半径，h 为轴向差，m 为最大弦长角。反解最小距离对应的两个端点，最大允许距离应超过峰值。
4. `stages` 按 `built`、`reopened`、`final` 提供 `fixed`、`poses`、`mates`、`limits`。仅基座固定。每对相邻件有健康且未锁转的同心、重合端面和高级距离限位，ID 与引用跨阶段一致。`added_limits` 保存初加时的独立读数。所有距离记录均含同一配合 ID、高级限位标志、最小、最大及当前距离。缺阶段或整组限位读数用空数组，缺静态位姿可填 null。
5. 每份 `poses` 用实例名映射到 12 个数。前三组三元向量是参考姿态的 X、Y、Z 单位轴在当前装配中的方向，最后三数为参考原点的平移。若原始位姿 T 把零件坐标变到装配坐标，先用列向量约定计算位移变换 `T(t) × inverse(T(home))`，按旋转矩阵的列依次填写。初姿为单位变换。回读逐对核对端面中心和轴线，按相邻件相对转动反算角度，取工作区间中点周围的一圈。连续采样步长须明显小于 180°。整圈漏记和采样之间的路径须另验。
6. 每轴两条 `trials`，`direction` 为 −1 或 +1。提供拖动开始、结束状态，完整布尔回执 `replies`，全组 `samples` 和重建后的 `limit` 读数。各样本的 `step` 是累计拖动次数，`command_deg` 是未截断的绝对指令。每次从参考姿态 `start` 开始。`held` 至少记录一次中途接近、准确触及工作限位和随后逐次加大的两次过推，最后一条虚拟请求越过硬挡角。随后 `release` 和 `rebuild` 沿用末条请求并各自回读全部位姿。只允许触限后的拒绝。上游须静止，下游须响应，其他关节允许在各自范围内联动。工作端的角位移向量用于求响应秩。以上均为离线模型证据要求，切勿据此向实物发送越程指令。
7. 无宿主记录用 `host=null`，真实来源缺宿主证据时总体至多 UNVERIFIED。有记录时按下面的结构给出真实退出码、工作进程码、事故事件 ID、关档、每次开档的错误和警告码、重建次数和失败情况。宿主异常保留 ERROR / 2。工作进程码 3、未知警告、缺开档或重建记录不足保留 UNVERIFIED。警告 32 要有重建记录，逐文件归属和迁移另用 `reopen review` 核查。

~~~json
{
  "exit_code": 0, "worker_exit_code": 0, "events": [], "documents_closed": true,
  "open_errors": [0], "open_warnings": [32], "rebuilds": 1, "rebuild_failed": false
}
~~~

`functional_status` 和 `host_status` 分开判，`failed` 列冲突，`unresolved` 列缺证，`findings` 最多给 96 个定位。`trial_summary` 逐次列出触限、过推、松开、重建的反算值。闭合及距离数值容差为 0.001 mm，跟踪为 0.001°，轴向量为 0.00001，响应秩主元阈值为 0.01°。这些只用于 CAD 数值比较。命令不启动宿主。原始记录真实性、配合面选取、完整实体拓扑、碰撞、撞停强度、制造公差、实机与安全仍须另核。

## English

The [synthetic indexer](indexer.json) has two offset, nonparallel axes. Pan travels from −72° through zero to 110° within a 240° interval. Tip can follow Pan and can independently cross 180° from 175° to 220°. Four trials and three assembly snapshots give 35 observed poses. Expect constraint rank 10, two nominal degrees of freedom, response rank 2 and 1.5° hard-stop reserve. The scoped result is PASS with no host run. Supply `--expect-sha256 HEX` to compare the original input bytes with an independently kept digest.

In the command above, [indexer.py](indexer.py) also accepts `none` for success, `phantom` for frozen transforms, `locked` for a locked final concentric mate and `one-sided` for missing reverse coverage. `overshoot` follows the unclipped commands. A failed criterion exits 1. Missing evidence exits 3. An input or host error exits 2. A false drag reply after reaching the limit can be valid when measured poses remain at the boundary.

### Preparing records

Use schema 1, millimetres and degrees. Keep the independent design, assembly revision, geometry and original logs. This command reads a single JSON object with the fields in the example. Use 1–64 letters from the ASCII alphabet, digits, dots, underscores or hyphens for identifiers.

1. Set `basis` to `synthetic`, `api`, `viewport` or `manual` according to the capture method. Order `links` from ground to tip. Each of the 1–32 `joints` connects the next adjacent pair. In the common home frame, provide the axial seat center, positive unit axis, perpendicular unit radial direction at zero and right-handed home angle. Working and hard intervals each have two increasing signed endpoints less than one turn apart. Home must be more than 0.01° inside both working endpoints.
2. Set `stop` to null if unavailable. Model a circular slot and key. Enter inner radius, outer radius and positive axial depth or height in `slot_mm` and `key_mm`. The sectors extend from the seat along the negative axis. Enter parent slot and zero-angle child key flank angles. Subtract corresponding angles to infer both hard stops. Provide parent and child vertex clouds at home and the two selected pins. The four corners of each flank and each pin must have unique matches. The pins face opposite radial directions at mid-travel.
3. Supply independent `sections` on both sides at the working limit, at hard contact and just beyond the hard stop in a virtual geometry check, within the key and wall widths. Include measured angle, chord and common volume. Give the matching flank gap and contact area at work and hard positions, otherwise set these two fields to null. The review integrates the sector outside the slot and checks radial and axial gaps. For radii a and b, axial separation h and peak angle m, squared distance is `h² + (a−b)² + 4ab cos²((q−m)/2)`. Both endpoints must follow from the measured minimum. The permitted maximum must clear the peak.
4. Provide `built`, `reopened`, then `final` stages. Only the base is fixed. Each pair requires healthy unlocked concentric, coincident seat and advanced distance limit mates with stable IDs and references. Include initial `added_limits`, readings at all stages and each rebuilt trial. Each reading contains the limit ID, advanced flag and minimum, maximum and actual distances. Use empty lists for unavailable groups of records and null for a missing static pose.
5. Each `poses` map holds a 12-number transform per link. Give home X, Y and Z axes in current assembly coordinates, then the translation of the home origin. For local-to-assembly transforms T with column vectors, first form `T(t) × inverse(T(home))` and list its three rotation columns in order. Home is identity. Each sample checks pivot coincidence and axis alignment. The relative rotation of neighboring links gives the angle on the one-turn branch centered at mid-travel. Sample well below 180° per increment. Missed full turns and motion between observations require separate proof.
6. Record both trial directions per joint. Include begin/end results, all drag replies, sampled poses and final limit readback. Each sample has a cumulative step count and unclipped absolute command. Start at home, capture at least one intermediate approach and an exact touch, then record every overpush step with at least two increasing requests ending beyond the hard-stop angle in the virtual test. Record release and rebuild separately with the last command. Upstream bodies stay fixed. Downstream bodies must respond and other joints may move within bounds. The response rank uses observed angular displacements at touch. Never send these virtual overtravel commands to physical equipment.
7. Set `host` to null for absent evidence. Non-synthetic cases with missing host data remain unverified or failed. The JSON fragment above shows host fields. Keep incident event IDs and per-open error and warning codes. Abnormal exit or incidents produce ERROR even with a functional pass. Worker code 3, unknown warnings, missing opens or insufficient rebuild records leave host status unverified. Warning 32 requires rebuild evidence. Check per-file details and relocation separately with `reopen review`.

Read `functional_status` and `host_status` separately. Consult `failed`, `unresolved` and up to 96 locations in `findings`. The trial summary includes actual angles at touch, overpush, release and rebuild. Numerical comparison tolerances are 0.001 mm for closure and distance, 0.001° for tracking and 0.00001 for axis vector error. The response rank uses a 0.01° pivot threshold. This offline review never starts CAD. Validate source authenticity, face selection, solid topology, collision clearance, impact strength, manufacturing tolerances and safety separately.
