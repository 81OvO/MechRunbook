# 模块接口、整机节拍和维护空间 · Module interfaces, cycle time and service space

~~~sh
python -B -m mechrunbook system tools
python -B -m mechrunbook system review examples/system/review.json
python -B -m mechrunbook system review examples/system/review.json --expect-sha256 REVIEW_SHA256
python -B -S -m unittest tests.test_system
~~~

将 `REVIEW_SHA256` 替换为初次运行后独立留存的 `review_sha256`。命令也可由 `./MechRunbook.ps1 system review examples/system/review.json` 调用。两个示例审查均返回 UNVERIFIED，退出码 3。

Replace `REVIEW_SHA256` with the independently retained `review_sha256` from the first review. The PowerShell invocation above uses the same operation. Both reviews return UNVERIFIED with exit code 3.

~~~python
import json
from pathlib import Path
from mechrunbook.system import review

study = json.loads(Path("examples/system/review.json").read_bytes())
result = review(study)
print(result["baseline"]["pools"], result["baseline"]["performance"])
print(result["replacements"]["compact"]["service"])
review(study, expect_sha256=result["review_sha256"])
study["modules"]["First"]["ports"]["load"]["value"] = 80
print(review(study)["baseline"]["issues"])
~~~

## 中文

### 从功能到模块

外部 Agent 先确定整机功能、工况、整机基准、同时供给边界及维修范围，再划分模块。按[示例](review.json)填写 `schema=1` 及 `source`，写明额定值、需求、工时、可用率和包络的依据，标明假设。把本地基准转换到整机坐标，按图纸或原始资料核查。需要可编辑零件、装配和图纸时另用[设计交付](../design/README.md)。各次输入和证据独立留存，商业信息另行管理。

**接口与供给。** `modules` 逐项给出零部件组版次 `revision`、包络 `box_mm`、危险源 `hazards`、拆卸前置 `remove_after`、时间系数 `time_factor`、端口 `ports` 和模块内供给池 `pools`。每个端口恰好参加一条跨模块 `links`，整机连接图须连通。供方 `provide` 接需方 `require`。两端 `standard`、`version` 和 `unit` 须一致。区分接口版次和模块版次。以毫米坐标 `xyz_mm` 比较三维点距，以方向向量 `axis` 比较反向对准的角偏差。公差边界含等号。端口坐标可取外伸连接处。

- `value` 在供方表示额定上限，在需方表示所需下限。两者为正数。仅比较同单位的同种物理量。`pool` 在需方和独立供方填 `null`。共享供方填写本模块的供给池名。池用 `capacity` 和 `unit` 定义。全部所连负载同时相加，不按工序错峰减额。各端口和各池都要通过。禁止把不同单位混加。
- `replacements` 声明单模块替换。以 `module`、`base_revision` 核对原件，`patch` 逐字段覆盖，必须给新 `revision`。如改 `ports` 或 `pools`，完整提供该映射。替换不得删除既有隔离或拆卸依赖，不得解绑共享供给。每个候选独立从原机出发，重算接口、工序和维护。任一候选失败都保留 FAIL。组合替换另建整机输入。

**节拍和产能。** `tasks` 各有 `module`、`start_s`、`duration_s`、前序 `after` 和非空独占资源 `resources`。同一机构不能同时承担的动作应列同一个资源。任务起点固定，实际模型时长为基础时长乘模块时间系数。检查循环依赖、前序完成余量及同资源重叠，允许首尾相接。`critical_path` 给出只考虑前序的最长路径，`precedence_bound_s` 是对应下界。整机周期从 0 到最后完成，含等待时间。`performance` 同时规定周期上限、每周期产量、可用率和每小时最低产量。排程冲突时 `units_h` 只反映名义排程算术，不能据此认定达产。

**隔离和抽出。** `obstacles` 为固定障碍盒，可为空。`service` 中每个方案从完整整机出发。列出 `isolated`、最终 `target` 和逐次 `steps`。每步按指定轴平移 `module`，检查危险源隔离清单和 `remove_after` 先后，`shift_mm` 仅一个分量非零。行程至少等于本件该轴宽度，扫掠体取起止盒并包，覆盖整个直线运动。与其余未拆模块、固定障碍逐一检查。只有合格步骤才把该模块从后续场景移除。

- 负间隙、相交或间隙小于 `clearance_mm` 均不合格。要求零间隙时，只有起点接触且随即沿分离方向离开的接触可接受。记下接触、空间和隔离异常。`untested_removals` 列出未涉及的模块。
- 盒体只代表给定维护包络。实际拆出后移走、旋转、工具伸入、人员通道、线缆牵连、运行干涉、残余能量与现场隔离均需单独验证。工具不执行断能或安全确认。

### 示例和复算

示例是三模块合成数据。两个独立端口各可供 90、100 W，需求为 60、80 W。共享池 150 W 余 10 W。把第一负载改为 80 W 后两个端口仍合格，共享池过载 10 W。备选 `boost` 可供 160 W，该候选通过仍保留原机失败。独立备选 `compact` 的时间系数使第二作业从 1.5 s 缩至 1.2 s，前序下界为 2.7 s。复位仍从第 2 秒开始，周期保持 3 s。每周期一件，可用率 0.9，折合 1080 件/小时。维修先抽出两负载，后抽出供给模块，最小要求间隙 2 mm。

`baseline` 和每个 `replacements` 结果分别列 `issues`、接口、供给池、排程和步骤明细。`review_sha256` 覆盖规范化输入和完整 API 结果中除摘要本身外的内容，不含 CLI 命令名及运行版本。持有独立摘要时用同一输入和 `--expect-sha256` 重算比对。另行记录所用源码和运行环境。数值一致不代表现场性能或工程放行。

## 计算与限制 · Calculations and limits

| 项 · Item | 判据 · Rule |
| --- | --- |
| 端口 · Endpoints | `Module.port`, ‖p₁−p₂‖ ≤ `position_tol_mm`, atan2(‖a×b‖, −a·b) ≤ `angle_tol_deg` after conversion to degrees, tolerance 0…90°. |
| 供给 · Supply | Per-link margin = rating − demand. Pool margin = capacity − Σ demand. |
| 节拍 · Timing | Exclusive intervals [start, finish). Cycle = max(finish). Units/hour = 3600 × `units_per_cycle` × `availability` / cycle. |
| 包络 · Boxes | `[xmin,ymin,zmin,xmax,ymax,zmax]` in mm. Minimum distance = √Σ gapᵢ², with gapᵢ = max(0, lower₁−upper₂, lower₂−upper₁) for each swept-box axis. |
| 数值 · Numbers | Decimal rational comparisons for times, supply and squared distances. Floating-point angles. Positive magnitudes 10⁻⁹…10⁹, availability ≤ 1. |
| 输入 · Input | UTF-8 JSON file or `-`, raw and normalized up to 1 MiB. ASCII IDs starting with a letter, then letters, digits, underscore or hyphen. At most 48 characters, unique ignoring case. |
| 规模 · Size | 2…64 modules, up to 64 ports and 32 pools each. 1…256 links, 1…128 tasks, 1…16 alternative modules, 1…32 service jobs, up to 64 steps each and 64 fixed obstacles. |
| 维护计算量 · Service budget | Steps × (modules + obstacles) × (1 + alternatives) ≤ 100,000. |
| 退出码 · Exit | 0 tools, 1 failed review, 2 invalid request or stale digest, 3 model passes with field checks outstanding. |

## English

### Define the system boundary

The external agent establishes the function, operating cases, common frame, simultaneous loads and service scope before dividing the system into modules. Follow the [example](review.json) with schema 1. Use `source` to identify evidence and assumptions behind ratings, loads, times, availability and envelopes. Transform local datums into the common frame and check them against original data. Use the [design workflow](../design/README.md) for editable parts, assemblies and drawings. Retain each review and its evidence separately. Handle commercial records outside this study.

**Interfaces and shared supply.** Each entry in `modules` declares its `revision`, `box_mm`, `hazards`, removal prerequisites `remove_after`, `time_factor`, `ports` and local `pools`. Connect all modules in one network. Every port participates in exactly one cross-module link from `provide` to `require`. Match `standard`, interface `version` and `unit` exactly. Module revision and interface version are separate. Compare `xyz_mm` points in 3D and use `axis` vectors to measure deviation from opposite alignment. Limits include equality. Datums may lie outside the service box.

- `value` gives a positive provider rating or receiver demand. Compare like quantities in identical units. Receivers and dedicated providers use `pool=null`. A shared provider names a local pool defined by `capacity` and `unit`. Sum all attached loads simultaneously without scheduling discounts. Check individual links and totals. Never add incompatible units.
- Each `replacements` entry identifies a `module` and `base_revision`. A shallow `patch` must supply a new `revision`. Provide complete maps for any changed `ports` or `pools`. Preserve existing isolation and removal dependencies and shared supply bindings. Each substitution starts from the original system and reruns interfaces, schedule and maintenance. Any failed alternative fails the review. Check simultaneous changes in a separate input.

**Timing and capacity.** Each task specifies `module`, `start_s`, `duration_s`, predecessors `after` and nonempty exclusive `resources`. Assign a common resource whenever operations cannot share a mechanism. Starts are fixed. Multiply the base duration by the module time factor. Check dependency cycles, predecessor margins and resource overlaps. Adjacent tasks may share an endpoint. `critical_path` and `precedence_bound_s` describe the longest precedence-only chain. The cycle starts at zero and includes idle time. `performance` sets the cycle limit, units per cycle, availability and minimum hourly output. For infeasible schedules the rate is nominal arithmetic only.

**Isolation and withdrawal.** `obstacles` maps fixed boxes and may be empty. Each `service` plan starts with all modules installed. Declare `isolated` hazards, the final `target` and ordered `steps`. For each `module` check hazards and `remove_after`, then translate by `shift_mm` with exactly one nonzero component. Travel must at least clear the module's own width along that axis. The enclosing start and end boxes cover the entire linear sweep. Test every remaining module and fixed obstacle. Remove a module from later checks only after a successful step.

- Intersections and gaps below `clearance_mm` fail. With zero required clearance, the only permitted contact is initial contact followed by immediate separation along the motion axis. Inspect individual comparisons, isolation gaps and `untested_removals`.
- The boxes cover declared service envelopes only. Check subsequent handling, rotation, tool and personnel access, cables, operating interference, residual energy and physical isolation separately. The tool performs no energy isolation or safety release.

### Worked example and replay

The three synthetic modules have dedicated port ratings of 90 and 100 W against demands of 60 and 80 W. Their 150 W shared pool has 10 W remaining. Changing the first demand to 80 W still passes each port but overloads the pool by 10 W. The `boost` alternative supplies 160 W. Its success retains the failed baseline. Separately, `compact` shortens the second operation from 1.5 to 1.2 s, reducing the precedence bound to 2.7 s. Reset still starts at 2 s, leaving the cycle at 3 s. One unit per cycle at 0.9 availability yields 1,080 units/hour. Service removes both loads before the supply module with 2 mm required clearance.

Inspect `issues`, links, pools, timing and service steps in `baseline` and each replacement result. `review_sha256` covers the normalized inputs and full API result excluding the digest itself, CLI command name and runtime version. Rerun with the original request and an independently retained `--expect-sha256` digest. Record source code and environment separately. A match does not establish field performance or authorize release.
