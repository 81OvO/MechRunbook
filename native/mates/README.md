# 从零件实例到 SolidWorks 原生装配

[实例和配合](../../examples/sw/mates/README.md)说明如何插入、选面、试配和准备作业。独占宿主 MateLab 可创建新装配，或修改已审核的受管装配副本。只使用新会话，不接收外部回调。生成的装配依靠原生配合求解，无需宏或持续运行的驱动程序。

**0.6.0 历史结果**　 首次制件未能绘制矩形，退出情况未能确认，作业清理超时。改用逐边绘制并修订失败收尾后，经授权在 2023 SP5 上复测。使用额外带视口观测的验收构建，保存和迁移重开成功。打开装配时出现警告 32（NeedsRegen）。重建后四组同心和三组端面重合仍在，转动未锁，起始位置未检出干涉。专属视口过小，未发送鼠标事件。程序正常退出，未验证手拖或全行程。下列编译、离线试配和回执复核均可在不访问会话的情况下完成。不能据此断言真实装配一定能拖动。

**0.7.0 初次现场试验记录。** 四杆工作副本更换端面配合，迁移重开、重建、初始干涉复核均完成。验收构建加了独立视口观测。前两段拖动到达容差范围，第三段偏差 55.26°，停止后进程退出发生访问冲突。该次没有最终 result.json，重开警告明细未知。尚未验证普通客户端手拖、双向全行程及运动位保存。其余三个新作业仅预检。

**后续四杆试验**　独立验收构建在专属视口中测得正反转均超过一圈，另存新姿态并重开续拖，退出时堆损坏，整体 ERROR/2。现场已停测。0.8.0 的多版本兼容改动仅完成离线验证。

**0.10.0 新增。** [偏心盘示例](../../examples/sw/mates/cam_train/README.md)使用 cam_follower。只接受生成圆盘的单外圆面，核对实际外圆方向、面积和两端圆边。选择标记分别为 1 和 8，通过 ICamFollowerMateFeatureData 设置路径、滚子及最近对齐。创建和重开时检查顺序、实体身份和对齐。真实接口的返回顺序及对齐值尚待实测。离线校验要求初姿外切、轴向范围重叠、偏心及法向速度非零，滚子可绕自身轴空转。

**0.9.0 新增。** [组合示例](../../examples/sw/mates/transmission/README.md)从世界坐标选取轴、面和有限直边。齿轮齿条配合通过 IRackPinionMateFeatureData 创建，用节圆直径模式，输入 mm 转为 m。枚举时回读两侧实体和特征定义，核实角色、节圆直径及反向标志。新功能仅做编译和离线校验，原生调用与重开仍待实测。

## 选用工具

| 所需操作 | 入口 | 范围 |
| --- | --- | --- |
| 添加实例或两个实例之间的一项配合 | sw mate-add | 生成新草稿，允许尚未连通 |
| 查看设计、检查局部面与实例 | sw mate-list、sw mate-resolve | 已知目录可按一对引用独立试配，目录不替代现场重新选面 |
| 准备零件集 | sw mate-prepare | 导入已审核的 SLDPRT 副本或提供带孔板几何，允许混用 |
| 修改设计或准备已有装配的工作副本 | sw mate-patch、sw mate-edit | 先核对原设计和实际 Name2，再绑定文件摘要 |
| 核对从动关系或可见选点 | sw mate-diagnose、sw mate-pick | 瞬时运动和给定位姿的正投影，均为离线检查 |
| 校验已准备的作业 | sw mate-validate | 另用 C# 解析、查孔、验初始姿态、检查图连通和约束秩。全生成件可加 --simulate |
| 发现真实面 | discover 作业经 sw mate-execute | 实际插入，枚举平面、圆柱面和直边，生成目录，关闭未保存装配 |
| 写入装配并复核 | assemble 作业经 sw mate-execute | 实际创建配合、保存、关闭、迁移重开、重建、静态干涉和进程退出 |
| 审查实测回执 | sw mate-audit | 复核作业摘要、各阶段实例、几何键、配合、文件、监测和退出记录。不能独立证明数据来源 |

## 本地构建与离线预检

Windows x64，Python 3.12 及以上，.NET Framework 4.8。项目根目录下运行。构建目录须为新目录。只构建离线校验器时省略 -Interop。完整构建使用本地授权安装的正式版接口库。推荐 2023 SP5 和 2024 SP4。2024 SP4 还需目标安装编译及实测。

~~~powershell
$mr = '.\MechRunbook.ps1'
$interop = Join-Path $swHome 'api\redist\SolidWorks.Interop.sldworks.dll'
& .\native\mates\Build.ps1 -Out .\mate-bin -Interop $interop
& $mr sw mate-prepare .\examples\sw\mates\rocker.json --out .\job-one
& $mr sw mate-validate .\job-one\job.json --validator .\mate-bin\MateCheck.exe --simulate --expect-dof 1
& $mr sw mate-execute --help
~~~

$swHome 指向本地安装目录。MateCheck 使用标准库，独立于 SolidWorks。MateLab 按本地互操作程序集编译，在受控执行时才访问应用。不要从未知位置调用可执行程序或模板。

## 受控执行的接口

实机执行须有明确授权。发生异常后整批停止，恢复需要明确的新授权。需有可丢弃的独占环境或另行批准的本机受控窗口。先核查无在用会话，确认模板、零件、输出目录和安装可信。选择一个短的本机新目录，确保其父目录已存在且与作业分离。禁止重试。任何错误、超时、事件异常、设置变化或会话冲突均须停止并保留所有记录。共用 [SwLab 隔离与监测边界](../README.md)。

- 必填参数为已经审核的 job.json、--sha256 原始文件摘要、--expect-dof 设计自由度、--validator MateCheck.exe、--lab MateLab.exe、--app 完整程序路径、--assembly-template 空白 ASMDOT、--out 新会话目录。含生成件时另传 --part-template 空白 PRTDOT。生成板件假定模板首个基准面为 XY，拉伸朝 +Z。只在获得对应授权后选择 --isolated-vm 或 --approved-local。discover 的预期值填 0，表示不求装配自由度。
- Python 接口为 mechrunbook.sw.mate_execute。它先离线核验内容与设计自由度，再采集事件与选定设置，调用自建宿主。宿主只启动自己的进程，校验所持进程句柄、Job、私有桌面、窗口、版本及 PID 对应的 ROT 条目。监测涵盖退出后至少 16 秒。设置摘要只覆盖列出的注册表项。它无法证明整个环境没有变化。Windows Job 在异常或超时时可能清理其专属子进程，请勿在存在其他工作的环境中试用。
- 每个作业最多 192 个零件定义、512 项配合和 192 个单配置、单实体的平铺零件实例。导入件不允许外链。单个作业不超过 1 MiB，导入件合计不超过 1 GiB。模型、模板和输出都必须在受信任的本地固定磁盘。会话下的 lab/results 及每个 part-零件名 子目录的完整路径最长 144 个 UTF-16 代码单元。建议选用短路径。
- 只操作新目录里的模型副本。检查模板为空、文档数和组件路径。第一次插入后按指定右手坐标系设初值，仅固定机座。普通同心保持可转，只有显式指定 concentric_locked 才锁转。装配无驱动方程，没有按帧移动实例的代码。原生打开只容许警告位 2 和 32，保存以及配合特征出现警告时中止。普通客户端操作不属于建立装配这一过程。

## 在受管装配副本上修改配合

只接受已知原设计、初始位姿、实例 Name2 和 `MR_` 配合特征的单层装配。编辑作业的 `operation` 仍为 `assemble`，`edit.before` 列出原配合，`edit.files` 绑定原装配与所有零件的字节，`edit.names` 绑定实际实例。`mates` 是目标表。板件尺寸供预检使用，所有文件从副本加载，无需零件模板。`--assembly-template` 仍是通用宿主的必填参数。

[SwAssemblyEdit.cs](SwAssemblyEdit.cs) 在独立目录只读预载零件，打开可写装配副本，逐一核对引用、固定状态、原始位姿、配合和面。先解析目标引用，再按原表倒序删除指定特征，接着逐项新建并回读。已有配合须唯一且没有依赖子特征。替换会删除再创建，同 ID 不保证原生特征身份不变。只保存工作副本的装配。`original.json`、`catalog.json`、`changes.json` 分别记录原始状态、面和删建清单。后续检查与新装配相同。任意第三方装配、嵌套装配、改过初始位姿又未更新设计表的模型均不在适用范围。

## 原生流程和记录

[Recipe.cs](Recipe.cs) 解码并复查每个输入文件。[Geometry.cs](Geometry.cs) 在装配坐标系构造约束速度矩阵。平面法向、圆柱轴向及线位置分别给出角速度和点速度约束。稀疏消元只统计独立约束。限距在行程内部保留移动自由度并检查限位方向可动。齿轮关系使用名义比例，实际正反向和转速比需实测。瞬时秩受位姿、奇异性和数值条件影响，不能证明整周运动、传动方向或所有零件都会随动。每个可动件在原生回读中仍应允许运动。已经完全约束到机座的多件固定组不在本版范围内。

[SwAssembly.cs](SwAssembly.cs) 和 [SwAssemblyMates.cs](SwAssemblyMates.cs) 在实际零件上枚举几何，把面和直边映射到正确组件，反查局部持久引用，按实例号、名称、文件和配置区分同件多实例。面键来自首扫持久标识的摘要，重开后还要通过 SolidWorks 的持久引用接口复核。配合创建使用 CreateMateData 和 CreateMate，随后遍历 MateGroup 和组件的 GetMates。核对两端的实体、类型、朝向、转动锁、尺寸、限距或传动比。任何歧义、丢引用或与请求不符的锁转均报错。直边须由两个端点唯一定位，排除周期曲面接缝。齿轮齿条仅支持固定轴和直线导轨，不包含任意基准轴、接触求解或嵌套子装配。

[AssemblyRun.cs](AssemblyRun.cs) 对每项配合重建并回读已有配合，到保存和重开时再重新匹配几何。插入后、配合后、保存后、异地重开后、再次重建后的记录分别为 inserted、assembled、saved、reopened 和 rebuilt。各文件均为 JSON。位置公差 0.00001 mm，旋转矩阵元素公差 0.000001。每次都要核对旋转和平移。

[MateWorker.cs](MateWorker.cs) 生成或复制零件，保存后关闭所有自有文档，校验并复制完整模型集。把本轮新建的首次保存目录改名为 package，排除旧绝对路径的影响。只读重开 relocated，检查每个加载路径、配合以及闭合后的摘要。装配和引用文件必须成套保留。发现模式只输出 catalog.json 和 model 目录中的零件。装配模式才会生成 SLDASM。interference.json 只记录起始位姿在保存前和重开后的静态干涉计数。成功时在 result.json 的 open_warnings 记录打开警告。新版失败时会尝试在 failure.json 保留当时已收集的警告，历史记录缺失时保持未知。

若需用 Python 对接，参数名与 CLI 对应。mate_execute(job, validator, lab=..., app=..., assembly_template=..., part_template=..., sha256=..., out=..., expect_dof=..., approved_local=..., isolated_vm=...) 要求两种运行授权仅有一个为真。两项默认均为假。授权状态不能从作业 JSON 中指定。原生入口接受的 --sha256 须来自独立审核的 job.json。不要把自动读取新摘要再立即运行当成审批。

用以下离线命令审查既有会话。$session 指向包含 before.json、after.json 和 lab 目录的会话根目录。

~~~powershell
& $mr sw mate-audit .\job-one\job.json --results $session
~~~

退出码 0 表示指定离线步骤通过，1 表示干涉或明确失败，2 表示错误，3 表示范围内未发现异常但客户端运动仍未验证。遇到异常优先检查 worker-error.json、lab-error.json、results/failure.json 以及前后监测。不得用保存成功覆盖退出失败。

## 实机验收

获得授权后先验证一套新零件。关闭创建宿主，在普通客户端用整套模型操作。确认只固定应固定的实例，拖动输入并独立量取每个从动件的角度和位移。慢速正反经过全行程、端点及反向间隙，在若干非零位置松手、重建、保存并关闭。换目录重开后重复，检查刚接件相位、导向防转、轴向窜动、干涉、重复回零漂移、配合错误及正常退出。对 API、视口消息和真实手拖分别记录。只有 DragAsUI 失败时保留异常并注明该接口未验证。单次成功、零干涉或静止状态的矩阵相同均不足以放行。
