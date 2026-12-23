# 原生手拖与联动验收

**可动机构默认保留设计自由度。** 机座可以固定。紧固件、键连接件等在所属刚接组内保持相对位姿。转动副与移动副保留规定运动，设必要限位。交付的装配必须能在普通 SolidWorks 客户端原生手拖，不能拖散。禁止用整机固定、恒定角度或距离、宏播放和脚本强制纠偏来满足这项要求。

## 按需要选择工具

| 要回答的问题 | 工具 | 证据范围 |
| --- | --- | --- |
| 如何配合才能留下一个输入自由度 | `sw motion-plan REQUEST [--out NEW_DIR]` | [示例与约束](plan.md)。返回 `PLANNED`，除丝杠外，可将输出的 `motion.json` 交给 [C# 配合模板](../../../native/motion/README.md) |
| 两帧之间输入转了，从动件跟了吗 | `sw motion-pair REQUEST --frames PAIR` | 按实测输入角算刚体姿态、位移和限位，无法验证整段行程 |
| 放手、重建、换目录重开后还能正反拖动吗 | `sw drag-check REQUEST --trace TRACE` | 两次采集的逐帧交叉核验，含独立测点、姿态和配合状态 |

三个工具都可从 CLI、[PowerShell](../../../MechRunbook.ps1) 或 Python 使用。Python 可调用 `sw.motion_plan(request, out=None)`、`sw.motion_pair(request, frames)`、`sw.drag_check(request, trace)`。REQUEST 始终使用原始设计 JSON 或标准输入 `-`。PAIR 和 TRACE 读本地 UTF-8 JSON，最多 32 MiB。更换设计需重新采集。旧的 `sw drive` 可扫描变量，不能证明客户端原生手拖。静态快照只有明确选择 `mode=snapshot` 并使用单独的 `_snapshot` 名称才可规划，不能作为可动交付。

适用范围为单个转动输入、固定轴齿轮传动、齿条移动、[丝杠传动](screw.json)和刚接组构成的树。丝杠目前仅接入离线规划与姿态复核，不能直接给 native/motion 模板。原生模板只接受可绑定的几何，齿轮使用平行轴，限角需能映射到 0°～180° 内的绝对角，不跨界。完整凸轮轮廓接触、多输入、空间闭环等仍需专门的配合和验收关系。不能将不支持的运动改成固定配合。规划不会打开 CAD 或写入装配文件。

## 复跑合成示例

从工程根目录执行，使用新的文件和目录名。下列命令不接触 CAD。生成记录的 [fixture.py](fixture.py) 只接受给定的两个合成示例。

~~~powershell
python -B -m mechrunbook sw motion-plan examples/sw/motion/rack.json --out design
python -B examples/sw/motion/fixture.py examples/sw/motion/rack.json readings.json
python -B -m mechrunbook sw drag-check examples/sw/motion/rack.json --trace readings.json
~~~

最后一条预期返回 `UNVERIFIED` 和退出码 3。合成数据的 30 帧在限值内，只说明检查器得到了预期读数。`FAIL` / 1 表示测量矛盾或缺少必要动作。`ERROR` / 2 表示数据非法、设计不符或证据格式无法复核。离线工具不鉴别测量来源，任何结果均不签发工程放行。`by_part` 记录各零件最大姿态和位置差。`issues` 最多列出前 50 项，`violations` 是总数。

**把接口诊断与实物手拖分开。** `record_status=FAIL` 只指所给记录有异常，`WITHIN_LIMITS` 指所查数值未越界。两者都保留 `client_drag_status=UNVERIFIED`。即使 DragAsUI 只转动一件或释放后回跳，也要另查图形视口里真正按下、移动和松开的结果。验证命中的零件和视口归属，区分鼠标消息与人工操作。对纯转动件必须比较朝向，仅比较原点会漏掉转动。不同版本、配置、驱动件和测试途径的记录不得拼成一次验收。

平面曲柄滑块或上支四连杆可使用[闭环工具](../linkage/README.md)，不沿用齿轮树的行程限制。

## 实际采集要求

1. 使用独立、获准的测试会话和受控副本。核实全部活动配合、配置、实例身份、轴向及初始位置，检查自由度与未约束件。锁定只用于设计刚接组。沿初始参考姿态建立装配世界坐标，输入角从零计，右手为正。为每个部件选择同一个可复测的几何点，旋转件避开转轴。保持测点标识和采集顺序不变。
2. 在普通客户端直接拖输入，不运行宏或方程驱动。每个方向测多个工位。两端各给一次越过限位的请求，越量大于两倍角度公差，确认实际停在边界。在每步拖动中、松手后和强制重建后分别重新读取所有部件的变换、测点、约束和错误。记录测点应来自独立的几何测量，不要用同一变换正算来充当实测。高传动比时缩短步距，确保任一轴单步小于 180° 减两倍角公差，另留多圈或连续观察记录。
3. 原目录在非零工位保存，核对输出位姿。关闭文档后将完整装配及引用复制到另一独立目录，核对文件摘要。在原件不可被引用的条件下只打开迁移副本。检查全部引用落在新目录、配置相同、初始读数等于保存位姿。重新运行正反动作和限位测试，最后回零，核对每个零件。检查退出、事件及设置情况。异常即停。
4. 如遇输入已转而输出静止，分别查测量链和模型。核对读到的配置、活动实例、时间、矩阵方向、更新时机、重建返回值和独立测点。再检查刚接、配合抑制、锁转、轴向定位、防转导向、限位、过约束和几何引用。只看 API 返回成功、干涉为零或最后回原位会漏掉中间失败。

## 记录字段

- `poses` 按部件 ID 收集完整的 `IMathTransform.ArrayData`。前九项是按行排列的局部基向量在世界坐标中的分量，随后三项是米制平移，最后四项为 `[1,0,0,0]`。不允许缩放、镜像、遗漏或额外实例。`pivots_mm` 按每个转动件 ID 指定轴线上一点，单位 mm。轴向取自设计输入。刚接件位置和方位以初帧对父件的真实偏置计算。除世界位姿之外，检查器核对刚接件相对直接父件的位姿，以及中间传动轴的实测输入与下一级输出。两件各偏 0.008 mm 且方向相反，刚接相对偏移为 0.016 mm，在 0.01 mm 的公差下会拦截。
- PAIR 由 `schema=1`、`plan_sha256`、`pivots_mm`、`delta_deg`、`before`、`after` 构成。可另填与 TRACE 相同的 `source`，API 数据务必填 `drag_api`。省略时按 `two_frames` 做来源未知的端点诊断。前后两项直接使用 `poses` 字典，前帧为设计零位，`delta_deg` 是有符号请求转角，绝对值应小于 180°。超行程请求对照相应限位。两帧的从动轴只能比较折回角，无法还原整圈圈数。
- TRACE 含 `schema=1`、`plan_sha256`、`pivots_mm`、`source`、`corrections`、`macro_driven`、`original`、`save_ok`、`saved`、`closed`、`relocated`。`source` 可为合成 `synthetic`、普通客户端 `native_client` 或 API 拖动 `drag_api`。当来源是 `drag_api`，不论有无偏差，格式有效的报告均为 `UNVERIFIED` / 3，结论为“该接口未验证”。`corrections` 指外部强制校正，不能把原生求解器内部校正等同于外部修正。两项强制驱动标记须为假，保存及关闭须为真。`saved` 为保存帧。
- 两次会话均含 `path`、`configuration`、`bundle_sha256`、`local_references`、`initial`、`steps`。绝对路径指向名称与设计匹配的 SLDASM，两个目录不可相同或嵌套。摘要约定为保存后全套文件相对路径（正斜线）到小写 SHA-256 的字典，按键排序后用紧凑 UTF-8 JSON 求 SHA-256。检查器比较所填摘要、路径和引用状态，需在外部独立核验真实文件、链接、配置和目录。`initial` 是会话首帧。每组 3～2048 步。每步有相对设计零位的绝对请求 `command_deg`、布尔量 `end_ok` 与 `rebuild_ok` 及三帧 `held`、`released`、`rebuilt`。
- 每帧含 `poses`、`witness_mm`、`fixed`、`dof`、`mate_errors`、`free_components`。测点为每个 ID 的世界 XYZ 毫米坐标。固定列表只能有机座。`dof` 填独立核对的机构自由度，单输入模板为 1，不能用零件约束状态码或设计数直接充填。配合错误、过约束及多余的自由零件要如实记录到两个列表中。证据缺失时保留未验证状态。

本目录的运动计划尚未在普通客户端验证手拖或迁移重开。另见[真实零件配合样例](../mates/README.md)。原生宿主仍遵守[独占与异常停测条件](../../../native/README.md)。
