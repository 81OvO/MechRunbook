# 在指定零件实例之间添加配合

已知零件位姿和独立运动目标时，可从[自动规划](planner/README.md)或[双输入装配示例](independent_axes/README.md)开始。已有回执可用[回读复核](readback/README.md)追踪变化。

从[关节搜索和修复示例](joints/README.md)开始，可按实例、几何和独立运动目标选择配合，生成新作业或准备受管装配副本。

一个配合指定两个实例、各自的局部几何面和约束类型。装配中的同一份零件可以出现多次。先确定每个实例承担的运动，再逐项约束。此目录中的命令都可离线运行。实际创建、保存和重开需要[独占原生宿主](../../../native/mates/README.md)及另行明确的实测授权。**rocker 已在 2023 SP5 验收构建中写入原生装配并异地重开。尚未验证客户端手拖。** 0.7.0 初次拖动在第三段超差。后续专属视口试验正反各转一圈以上，另存新姿态后重开并续拖，关闭时出现堆损坏。整体验收为 ERROR/2。其余机构在独立试验构建中的观察见[首页](../../../README.md)。本次更新仅离线验证了公开工具。

用[两级齿轮与凸轮](cam_train/README.md)试算偏心盘升程，或生成大型齿轮列。该例的 cam_follower 使用两个生成圆盘的外圆柱面，a 为凸轮，b 为直动从动件。支承与外切关系须在初姿成立。

用[交错轴双凸轮](radial_train/README.md)按节曲线半径生成径向型线。cam_path 选定单一外侧壁，worm_gear 约束正交且不相交的两个转轴。mate-train-cycle 同步检查各实例的理想位移。

可用[双齿条示例](transmission/README.md)试用装配坐标选面、轴毂锁转、齿轮齿条传动和独立诊断。0.9.0 新功能仅完成离线验证。

## 用一个配合开始

从工程根目录运行。输出目录应当尚未创建。第一条命令只检查 O 轴的一对面。第二条把该配合加到装配请求的副本中。此时摇杆和连杆仍未接入，返回的 `disconnected` 会列出它们。

~~~powershell
$mr = '.\MechRunbook.ps1'
$ex = '.\examples\sw\mates'
& $mr sw mate-resolve "$ex\discover.json" --mate "$ex\first.json" --catalog "$ex\catalog.json"
& $mr sw mate-add "$ex\discover.json" --mate "$ex\first.json" --out .\draft-one
~~~

[first.json](first.json) 将机座与曲柄上直径 4 mm 的孔设为同心。机座固定，圆柱面同心保留转动和轴向移动。加上 `O_seat` 使机座顶面与曲柄底面重合，才消除沿轴移动。客户端应仍能转动曲柄。

~~~json
{
  "id": "O_axis", "kind": "concentric", "alignment": "aligned",
  "a": {"instance": "Base", "surface": "cylinder", "point_mm": [5,5,0], "direction": [0,0,1], "radius_mm": 2},
  "b": {"instance": "Crank", "surface": "cylinder", "point_mm": [5,5,0], "direction": [0,0,1], "radius_mm": 2}
}
~~~

[discover.json](discover.json) 只含零件和实例。配套的 [catalog.json](catalog.json) 由 [fixture.py](fixture.py) 解析几何尺寸得到，包含四个实例共 32 个面。它专供离线测试，未从 SolidWorks 读取。相同的局部面键可以在多个实例上重复。取面时要同时核对 `instance`、`file`、局部几何和键。

## 组合完整的机构

[rocker.json](rocker.json) 中的机座、摇杆和连杆共用 `LongBar.SLDPRT`，孔距均为 80 mm。另一个零件 `ShortBar.SLDPRT` 是孔距 20 mm 的曲柄。起始曲柄沿 +Y，摇杆和连杆取圆交点的上支。四个转动副由真实孔的轴线和板面定位，省去单独的销、衬套和紧固件。示例只表达理想运动关系。

| 关节 | 两侧实例 | 配合 | 保留的运动 |
| --- | --- | --- | --- |
| O | Base、Crank | 同心、端面重合 | 曲柄绕固定轴转动 |
| D | Base、Rocker | 同心、端面重合 | 摇杆绕固定轴摆动 |
| A | Crank、Coupler | 同心、端面重合 | 连杆绕曲柄端点转动 |
| B | Rocker、Coupler | 仅同心 | 闭合两条运动链，轴向位置已由前三处确定 |

Python 可以从首个实例开始，逐件插入、逐个试配。以下代码只组装数据，输入对象保持不变。

~~~python
import json
from pathlib import Path
from mechrunbook.sw import mate_add, mate_insert, mate_list, mate_resolve

folder = Path("examples/sw/mates")
def read(stem):
    return json.loads((folder / (stem + ".json")).read_bytes())

model, catalog = read("rocker"), read("catalog")
draft = dict(model, operation="discover", parts=model["parts"][:1],
             instances=model["instances"][:1], mates=[])
draft = mate_insert(draft, model["instances"][1], model["parts"][1])
for instance in model["instances"][2:]:
    draft = mate_insert(draft, instance)
for step in model["mates"]:
    pair = mate_resolve(draft, catalog, candidate=step)["bindings"][0]
    print(pair["id"], pair["a"]["instance"], pair["b"]["instance"])
    draft = mate_add(draft, step)["request"]
assert draft == model
assert len(mate_list(draft)["mates"]) == 7
~~~

CLI 中 `mate-add REQUEST --instance INSTANCE.json` 可插入另一实例。引入新零件时同时传入 `--part PART.json`。这两个文件分别保存 `instances`、`parts` 数组的一项。传 `--out NEW_DIR` 可把草稿另存为 `NEW_DIR/request.json`。后续命令直接读取该文件。涉及导入件时，另存的草稿会保留绝对本地源目录，分发前应移除此路径。草稿允许暂时不连通，`mate-prepare` 会拒绝尚有未接入实例的装配。

## 修改、诊断与选点

参见[完整命令](../../../GUIDE.md)。[变更单](extra/rocker-change.json) 的 `schema` 为 1，`remove` 填原 ID，`replace` 提供同 ID 的完整新配合，`add` 提供新 ID 及完整两端。三个列表都要有，未涉及的填空列表。同一 ID 只能出现一次。示例保留六项，将 A 轴端面止推换至 B 轴。导入实际装配时，[名称映射](extra/rocker-names.json)必须与实际组件 Name2 完全一致。`mate-edit` 返回 `PREPARED` 时只有工作副本和 job.json，原生配合尚未改写。

- [圆盘传动](extra/gear_pair.json)使用两圆盘和理想齿轮配合，目标角速比为 −2。没有建齿，不能据此校验啮合与强度。[轴轮](extra/hub.json)通过偏置孔和连接板限定相位，目标为轮、轴、连接板同速同向。轴轮示例的销轴关系由孔同心表达。`plate.profile` 为 `disk` 时宽高均填直径，圆心取宽高的一半，孔须完全处在圆内。省略 profile 表示矩形板。用 `python -B -S examples/sw/mates/extra.py new-examples` 可生成五份输入。
- [诊断说明](diagnostics/README.md)展示如何给每个输入、从动件和刚接组写独立判据。自由度为 1 仍可能错接机座、传动方向或速比。
- `sw mate-pick SPEC --instance ID [--states FILE] [--xy X Y] [--margin MM]` 使用装配 XY 毫米坐标，默认边界裕量为 0.25 mm。仅支持 Z 轴朝上的矩形板和圆盘，考虑通孔及等高或更高零件。FILE 可为完整实例数组或含 `instances`、`rebuilt` 数组的回读。缺省使用设计姿态。指定点受遮挡时，即便有其他候选点也返回 `FAIL/1`。候选点来自有限网格，不能证明可操作性或遮挡范围。每段开始前均应按最新姿态核对投影，再由实际客户端回读所选实例。工具不会发送点击，`selection_verified` 始终为假。

## 复跑和验收

以下命令不需要 CAD 或厂商程序集。编译预检器需要 64 位 Windows 和 .NET Framework 编译器。每个装配按设计保留一个瞬时自由度。返回的 `offline_checks` 包含内存替身和故障注入检查。

~~~powershell
& $mr sw mate-list "$ex\rocker.json"
& $mr sw mate-resolve "$ex\rocker.json" --catalog "$ex\catalog.json"
& .\native\mates\Build.ps1 -Out .\offline-mates
foreach ($case in 'rocker','guide','gear','laminated') {
    & $mr sw mate-prepare "$ex\$case.json" --out ".\job-$case"
    & $mr sw mate-validate ".\job-$case\job.json" --validator .\offline-mates\MateCheck.exe --expect-dof 1 --simulate
}
~~~

| 输入 | 应核对的设计 | 后续实机观察 |
| --- | --- | --- |
| [rocker.json](rocker.json) | 4 个实例、7 项配合 | 正反转曲柄，连杆闭合，摇杆往复，三块运动板保持轴向位置 |
| [laminated.json](laminated.json) | 3 个实例、5 项配合。以两孔紧固的双层摇臂为例。加厚板与摇臂用孔同心、贴面重合和侧面平行确定相对相位，省略紧固件 | 拖动任意一层，两层应始终同步转动，层间无轴向分离和角度滑移。删除 Index 后自由度应增至 2 |
| [guide.json](guide.json) | 2 个实例、3 项配合。底面定位及侧面对齐只留 X 平移 | 从 X = 20 mm 沿 X 双向拖动，核对 5 和 90 mm 两端，观察有无侧移或转动。侧面对齐表达理想导向 |
| [gear.json](gear.json) | 3 个实例、5 项配合。两根指示臂各有转动支承，齿轮配合参数为 2 与 1 | 量测两臂的实际角位移、方向和比例。指示臂没有齿形，无法用于齿面接触或强度判断 |

反例可以把上述 `--expect-dof 1` 改成 `2`，预期 `ERROR` 和退出码 2。将初始 O 轴配合中的 `radius_mm` 改为 `2.1` 会在准备阶段因选不到指定孔而拒绝。运行 `python -B -S -m unittest tests.test_mates` 可复查错面、同件不同实例、歧义、锁转、丢件、重复配合、限位和摘要不符等输入。

瞬时自由度只描述当前位置附近的约束。检查全行程、松手和重建保持、迁移重开、再次拖动、干涉及正常退出需要独立的客户端记录。

## 输入约定

- 顶层包含 `schema=1`、`operation`、`name`、`base`、`parts`、`instances`、`mates`。装配名不带后缀。唯一固定实例由 `base` 指定。标识符使用 ASCII 字母开头的字母、数字或下划线，最多 48 字符，排除 Windows 保留名。各类标识符按不区分大小写去重，引用时精确匹配。
- `discover` 允许 1 至 192 个实例且 `mates=[]`。受控执行后从 `lab/results/catalog.json` 取面目录。换成 `assemble` 后要有 2 至 192 个实例和 1 至 512 个配合，所有零件都须使用。请求不超过 1 MiB。每个实例通过支承配合连到机座，齿轮、齿轮齿条及凸轮关系不承担支承。
- 生成件填写 `file` 和 `plate`，板从局部原点沿 +X、+Y 展开，向 +Z 拉伸，孔沿 Z 贯通。导入件填写 `file` 和小写十六进制 `sha256`，顶层另给 `source_dir`，相对路径以请求文件所在目录为准。导入件与生成件可以混用。平铺文件名采用 `标识符.SLDPRT`。只用独立、可信、无外链的单配置单实体零件。
- `mate-prepare` 核对指定导入件的摘要，向新目录的 `model` 复制并复查，总大小最多 1 GiB，最后写入 `job.json`。生成件只保存尺寸，实机执行时才由空白模板建立。`--simulate` 要求所有零件均有板件参数，包括带完整几何描述的编辑作业。
- 实例包含 `id`、`file`、`origin_mm`、`rotation`。九个旋转数依次给出局部 X、Y、Z 轴在装配坐标中的三个方向，须构成右手正交单位基。初始位姿须已满足各配合的几何关系。每一侧均用零件局部坐标选面。
- 平面用 `surface=plane`、平面上一点和有向外法线。圆柱面用 `surface=cylinder`、轴线上一点、单位轴向和正半径 `radius_mm`。轴线查找允许方向反号。可用 `area_mm2` 进一步区分同轴或共面区域。匹配容差为长度 0.00001 mm、方向叉积模 0.000001、面积相对 0.0000001 或绝对 0.00001 mm²，面积取较宽者。无匹配或多匹配均拒绝。
- `mate-list` 返回设计请求。`mate-resolve` 只按提供的目录试配，`--mate` 可单独检查候选项。目录中保存的摘要指向发现任务，添加配合后任务摘要会变。原生装配时会在实际零件上重新找面和校验实例。
- 除 `gear`、`worm_gear`、`rack_pinion` 和 `cam_follower` 外均须指定 `alignment` 为 `aligned` 或 `opposed`。`concentric` 用两圆柱面并保留转动。显式锁转用 concentric_locked。rack_pinion 的 a 为有限直边，b 为圆柱面，另需 pitch_diameter_mm 和 reverse。`coincident`、`parallel`、`distance` 和 `limit_distance` 用两平面。后两项指定正的 `distance_mm` 和 `flip`，限距另需 `min_mm` 与 `max_mm`。`gear` 用两个运动件的平行异轴圆柱面，指定正的 `numerator`、`denominator` 和 `reverse`。`flip`、`reverse` 取整数 0 或 1，实际方向与实体顺序须实测核实。
