# 平面闭环配合

Agent 可以直接把已生成的 `sw linkage-plan` 计划交给 `LinkagePreview.exe`。预检器只使用 .NET Framework，不引用 CAD 代码。可选的 `LinkageMates.dll` 供已有的专用宿主调用，两者共享同一份几何和配合定义。库没有可执行入口，不负责获取会话、装配创建、保存、关闭或拖动。

## 离线入口

在项目根目录执行。已有计划文件可直接使用 `--simulate`。

~~~powershell
$out = Join-Path ([IO.Path]::GetTempPath()) ('mr-link-' + [guid]::NewGuid().ToString('N'))
.\native\linkage\Build.ps1 -SimulatorOnly -Out $out
python -B -m mechrunbook sw linkage-plan examples/sw/linkage/slider.json |
    Set-Content -LiteralPath "$out\slider-plan.json" -Encoding utf8
& "$out\LinkagePreview.exe" --simulate "$out\slider-plan.json"
python -B native/linkage/verify.py "$out\LinkagePreview.exe"
~~~

输入是 Python 函数 `mechrunbook.sw.linkage.plan(request)` 的完整返回值。使用 `sw linkage-plan ... --out DIR` 时，应将 `DIR/linkage.json` 交给预检器。命令行另行回显的结果含有额外的工件路径。文件为本机固定磁盘的 UTF-8 JSON，最大 1 MiB。预检器复用 [Canonical.cs](../motion/Canonical.cs)，按字段排序并保留数字原文复算摘要。变更数字写法会影响摘要，应直接保存原始输出。键和名字采用约定的 ASCII 标识。拒绝重复字段、额外配合、快照、零自由度和伪造的验证状态。

成功返回 `SIMULATED` 和退出码 0，失败返回 `ERROR` 和退出码 2。两种机构都计算 0° 到 360° 的 361 个位置，默认每隔 45° 输出一条，可附加 `--series` 输出全部位置。每个构件的位姿为 `[x_mm, y_mm, angle_deg]`。输出中的 `maximum_closure_mm` 是解析杆端闭合误差。测试程序逐位置比对 C# 与 Python 位姿，并检查拒绝路径。此处没有使用真实模型、配合求解器或鼠标拖动。

## 几何与自由度

两个模板均使用世界 XY 平面、右手正 Z 轴和局部正 X 杆长方向。只固定 Base，Crank、Rod 和 Slider 或 Rocker 全部浮动。曲柄支点 O 位于原点，四杆输出支点 D 位于正 X 轴。曲柄滑块取曲柄销 A 右侧的滑块解，四连杆取 B 在 OD 上方的支路。

| 顺序 | 接头 | 施加约束 |
| --- | --- | --- |
| 1 | O | Base 与 Crank 圆柱同心，关闭锁转，再加轴向止推面重合 |
| 2 | A | Crank 与 Rod 圆柱同心，关闭锁转，再加轴向止推面重合 |
| 3 | Guide 或 D | Slider 与 Base 采用平行 X 的同心导向和防转平面平行配合。Rocker 与 Base 采用同心和轴向止推面重合 |
| 4 | B | Rod 末端与 Slider 或 Rocker 只作同心闭合，关闭锁转，轴向位置已由前三组配合给出 |

平面理想机构的设计自由度为 `3 × (4 − 1) − 2 × 4 = 1`。不增加 B 的重复止推面、固定角度、相位驱动或全局刚接。全周几何检查要求曲柄滑块连杆长于曲柄。四杆令 d、a、b、c 分别为机架、曲柄、连杆、摇杆，要求 `d − a > |b − c|` 且 `d + a < b + c`。两种机构都另留最大杆长的 10⁻⁹ 作为数值余量。设计自由度和离线闭合精度不能证明 CAD 求解器中的实际自由度。

## 已有宿主的调用边界

用已授权的 SOLIDWORKS 2023 SP5 接口库编译。将 `$interop` 指向本地 `api\redist\SolidWorks.Interop.sldworks.dll`。不随源码提供厂商库。

~~~powershell
.\native\linkage\Build.ps1 -Interop $interop -Out "$out-sdk"
~~~

库入口为 `MechRunbook.Linkage.LinkageMates.Apply(IModelDoc2 fresh, string json, string approvedPlanSha256, Action assertExclusiveNewAssembly, Func<string,IComponent2> resolveComponent, Func<Step,Faces> bindReviewedLocalFaces)`。

- 宿主必须在专用 x64 STA 线程中持有本次新建、活动、可写、未保存、无现有配合的四件单层装配。每次安全回调都须核实独占会话、窗口、桌面、Job、进程、版本 31.5.0 和文档身份。宿主负责独立审核摘要、对象生命周期与异常收尾。仅在另行获准的隔离环境实测。不能将该模板绑定到用户现有装配。
- 每个逻辑名称只映射一个实例。宿主须预置在所选支路上的有效初始位置。沿 Z 轴的层间偏移由实际零件厚度和止推面决定。模板读取所有变换，逐次重建并核对支路、平面位置和初始相位。位移变化限为请求公差与 0.00001 mm 的较小值，方向矩阵分量变化限为角度公差换算弧度后与 10⁻⁶ 的较小值。
- 只读几何回调按 `Step.Joint`、`Step.Kind`、`Step.First` 和 `Step.Second` 返回两张经审核的零件局部面 `Faces.First`、`Faces.Second`，并按真实朝向设置 `Faces.AntiAligned`。先校验全部实体，再在每次应用前重新查询并映射到对应装配实例。禁止按不稳定的面编号猜选。转轴圆柱中心位于局部 `(FirstXmm, 0)` 或 `(SecondXmm, 0)`，轴向止推面法向平行 Z。导向圆柱轴沿 X 且局部 y 为零，防转平面法向垂直 X。没有匹配实体时应拒绝，不自动替换配合。
- 任何特征警告、过约束、锁转、漂移、支路改变或错误都抛出异常，可能留有部分配合，须丢弃本次未保存装配。正常返回仅为 `UNVERIFIED`。欠约束状态不证明没有附加自由度。仍须在获准条件下独立核对真实装配的双向全周运动、干涉、重开及客户端视口手拖。本模块不生成鼠标输入，也不把 API 操作当作手拖证据。
