# 平面机构交付核对 · Planar assembly delivery review

~~~sh
python -B -m mechrunbook delivery tools
python -B -m mechrunbook delivery check examples/delivery/check.json
python -B -S -m unittest tests.test_delivery
~~~

~~~python
import json
from pathlib import Path
from mechrunbook.delivery import check

s = json.loads(Path("examples/delivery/check.json").read_bytes())
r = check(s)
print(r["screening_status"], r["status"], r["changed_files"])
print(r["motion"]["input_rank"], r["motion"]["saved_travel_deg"])
s["reopen"]["bom"][1]["quantity"] = 1
print(check(s)["failed"])
~~~

## 中文

[双摆臂合成例](check.json) 有三件叶实例，其中两个摆臂共用同一零件。演示摘要和姿态均为合成数据。设计有两个角输入，四段正反向运动后左臂相对初位转过 7°。试改使厚度增加 0.5 mm、实体体积增加 162.5 mm³。所有结构与数值检查通过，整体保留 UNVERIFIED，退出码 3。将迁移后摆臂数量从 2 改成 1 将报告 reopen.quantity 和 migration.bill，退出码 1。

**准备自有记录**

- 采用 schema 1 和 model planar_delivery。basis 为 synthetic、reported 或 controlled。按实际来源填报。工具只读这份 JSON，路径按 Windows 规则比较，不访问其中列出的文件。完整包必须另行核实原始字节、记录真实性和发布图纸来源。
- intent 列出主装配、单张工程图、PDF 和可选辅助清单 auxiliary。主数据放在同一层目录，允许装配中有多层实例。辅助件只比对摘要。issue 和 reopen 分别提供签出和迁移记录，目录 root 不同且互不嵌套，进程 pid 和作业 job 均不同。files 是文件名到小写 SHA-256 的映射。每个实例、图纸和辅助文件必须在清单中，两次清单须完全相同。需要据实扫描文件时另用 `sw package-index` 和 `sw package-check`。
- instances 的键是完整实例路径，层级用 / 分隔。每项指向本轮根目录中的实际模型。叶件有角色 role，子装配填 null。视图名称唯一，必须可见、未陈旧且确切指向本轮主装配与配置。native_bom 须来自关联的仅零件明细表。每行 item 和 part 单独唯一，数量等于实例数，零件和角色逐实例一致。行顺序无关，重复、漏项和错用子装配均失败。
- intent.edit 指定目标件、特征和原定及试改厚度。edit 对应实际正向增材特征，尺寸名按 D1@特征名填写。samples 依次为原值、试改、复原、原目录重开和迁移重开。每项有重建状态、厚度 mm 与体积 mm3。试改必须超过位置公差，实体体积同向改变且变化大于原体积百万分之一。复原和两次重开应满足同一公差。只有前三或前四项时保留未验项。
- 声明一件固定叶件 ground、设计自由度 dof 和独立角输入 drivers。每个 pins 项把同心配合名关联到两件叶实例及其局部二维轴心。两轮 mates 均须完整、健康、未锁转且引用正确。同心为 concentric，轴向对齐为 coincident。该模型假定已由结构约束平面外运动，记录检查 Z 不漂移。其他配合、柔性变形与三维冗余另验。
- motion.method 区分 viewport 程序视口输入、manual 人工记录、api 拖动接口。各姿态均为叶实例到 [x_mm,y_mm,z_mm,deg] 的映射。相对共同坐标系，绕 +Z 逆时针为正。提供初态、每段松手重建后姿态、保存前姿态及两轮重开姿态。direction 为 +1 或 −1，单段角差按最短弧计，须达到 min_motion_deg 且小于 180°。每个输入均须双向动作，实测角变化矩阵要满列秩。末态保存须至少一个输入达到最小行程，并逐件保留位置和角度。

**解释结果**

逐姿态旋转平移局部孔心，检查同轴点距。对每个活动叶件取两个平移和一个转角列。下表给出孔心对速度的映射，按配对两端相减形成约束矩阵。位置残差、地件、角输入独立性及附加锁角行后的自由度均检查。此处锁角只用于数学秩校核。约束列按最大局部臂长归一，消元阈值 10⁻⁹，输入增量秩使用角公差。约束行冗余、锁角后奇异或行列式符号变化均不通过。有限个重建姿态不能证明中间连续轨迹或全姿态无奇异。

`failed` 列明冲突，`unresolved` 保留缺少的重开记录或非严格退出。无冲突且无未决时 screening_status=PASS。离线检查始终保留 native_status=NOT_RUN、manual_drag_verified=false 和 engineering_release=false。插件参与、同一会话冒充迁移及回到初位均失败。

## 计算与范围 · Calculations and limits

| 项目 · Item | 判据 · Rule |
| --- | --- |
| 世界孔心 · World pin center | p = (x,y) + R(θ) p_local |
| 速度映射 · Velocity rows | For (u,v) = R(θ) p_local, use [1,0,−v] and [0,1,u] |
| 平面自由度 · Planar mobility | 3 × moving leaves − rank(constraints) |
| 输入独立性 · Driver independence | Adding one angular row per driver must leave zero mobility |
| 容量 · Size | 2…24 leaves, up to 64 occurrences, 1…64 pins, 1…12 drivers, up to 128 segments |
| 位置与角度 · Tolerances | 10⁻⁹…1 mm and 10⁻⁹…1°, minimum travel 10⁻⁸…170° and above angular tolerance |
| 返回码 · Exit codes | 0 tools, 1 mismatch, 2 invalid request, 3 offline review or unresolved |

## English

The [synthetic example](check.json) has three leaf occurrences. Two levers share a part file. The digests and poses illustrate the format. Four strokes exercise two independent angular inputs in both directions and leave the first lever 7° from home. A thickness increase of 0.5 mm adds 162.5 mm³. The screen passes and the overall result remains UNVERIFIED with exit code 3. Changing the relocated lever quantity from two to one reports reopen.quantity and migration.bill with exit code 1.

**Prepare your records**

- Use schema 1 and model planar_delivery. Report the source as synthetic, reported or controlled. The tool reads only this JSON and compares recorded paths using Windows rules. Verify original file bytes, source authenticity and publication lineage separately.
- In intent specify the assembly, one drawing and PDF, and optional auxiliary files. The documents occupy a flat folder. Occurrences may nest. Auxiliary files receive digest checks only. Give issue and reopen different non-overlapping root directories, process IDs and job identities. Each files map associates file names with lowercase SHA-256 digests. Both inventories must agree and account for every model, drawing and auxiliary file. For direct CAD file scans use `sw package-index` and `sw package-check` separately.
- Key instances by full occurrence name using / between levels. Supply the actual model path in the current root and a role for each leaf. Set assembly roles to null. Views need unique names, current visible state and references to the correct assembly and configuration. Set native_bom from the linked parts-only table. Require one row per part, distinct item numbers, exact quantities and matching occurrence paths and roles. Row order is immaterial. Duplicate, missing and non-leaf occurrences fail.
- Under intent.edit specify the part, feature, nominal thickness and trial target. Use edit for an additive feature with a dimension name such as D1@Pad. Record samples in nominal, trial, restored, local reopen and relocated reopen order. Each gives rebuild status, depth in mm and volume in mm³. Trial depth must change beyond tolerance and volume must change in the same direction by more than one millionth of the nominal volume. Apply the same tolerances to restoration and both reopens. Three or four samples leave reopening unresolved.
- Give one fixed leaf ground, desired dof and independent angular drivers. Each pins entry identifies a concentric mate, two leaf occurrences and their local pin coordinates. Both mate inventories must agree, be healthy and permit rotation. Use concentric for pins and coincident for axial alignment. The planar model assumes out-of-plane support and checks Z retention. Inspect other mate types, flexibility and 3D redundancy separately.
- Set motion.method to viewport for programmatic viewport input, manual for a human record or api for drag API records. Each pose maps every leaf to [x_mm,y_mm,z_mm,deg] in a common frame with positive rotation counterclockwise about +Z. Record the initial pose, each released and rebuilt segment, the pose before saving and both reopened poses. Use direction +1 or −1. Shortest-arc driver changes must reach min_motion_deg and stay below 180°. Exercise each driver both ways and require independent measured changes. At least one axis must retain the specified displacement from home. Check every leaf against the saved pose.

**Read the result**

At each pose, transform local pin points and check closure. Form the constraint matrix from differences of paired velocity rows in the table. Fixed ground contributes no columns. Scale angular terms by the largest local lever length with a 1 mm floor. Use a 10⁻⁹ pivot threshold for mobility and the angular tolerance for measured increments. Adding analytical driver rows tests independent control. Redundant equations, singularity with the inputs held, or determinant sign reversal fail. Rebuilt poses provide discrete evidence only. Review intervening paths and singularities separately.

Read failed for conflicts and unresolved for incomplete reopening evidence or a non-strict exit. The screen passes only when both lists are empty. Offline checks always keep native_status=NOT_RUN, manual_drag_verified=false and engineering_release=false. Plugin participation, reuse of the same session or return to the home pose fail the screen.

## 五杆记录转换 · Five-bar capture adapter

~~~sh
python -I -B -S examples/delivery/from_five.py ISSUE_ROOT REOPEN_ROOT
~~~

仅使用[原生五杆样例](../sw/fivebar/README.md)的两轮受控完整目录。转换器调用原生审计核对签出记录并连同签出目录复审迁移记录。核实事件、配合、BOM 与姿态后将单个请求写至标准输出，供 `delivery check -` 读取，建议用 Python 捕获字节并分别核对退出码。成功为 0，错误为 2。该脚本不启动宿主。默认严格审计。仅在需要分列已有退出告警时显式传 `--functional`，仍须满足原生审计的全部条件，保留 strict=false。不得为退出告警重试或补造收据。记录含私有路径与参数，只在本地保留。

Supply two complete controlled directories from the [native five-bar example](../sw/fivebar/README.md). The adapter calls the native offline audit on the issue and then replays the issue as parent of the relocated run. After checking events, mates, BOM and poses it writes one request to stdout for `delivery check -`. Capture bytes and check both exit codes separately. Conversion returns 0 on success and 2 on error. It starts no host. Strict audit is the default. Use `--functional` only to retain a separately audited exit warning under the native audit rules. The affected record keeps strict=false. Do not retry for an exit warning or synthesize a receipt. Keep recorded paths and parameters private.
