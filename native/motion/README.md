# 供 Agent 独立调用的配合预检与宿主库

`MatePreview.exe` 只读 Python 生成的配合计划并返回一份 JSON。它仅引用 .NET Framework，未引用或动态加载 CAD 接口库。`MotionMates.dll` 是可选的宿主库，包含实际的 SolidWorks 原生配合 API 调用。两个目标共享计划校验和配合指令生成代码。常规 CLI 不会加载此 DLL。

## 离线检查

在项目根目录执行。已有 plan JSON 时可跳过生成计划的命令。所有构建目录都要全新。PowerShell 5.1 直接重定向常写成 UTF-16，这里显式指定 UTF-8。

~~~powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ('mr-mates-' + [guid]::NewGuid().ToString('N'))
.\native\motion\Build.ps1 -SimulatorOnly -Out $work
python -B -m mechrunbook sw motion-plan examples/sw/motion/rack.json |
    Set-Content -LiteralPath "$work\plan.json" -Encoding utf8
& "$work\MatePreview.exe" --simulate "$work\plan.json"
python -B native/motion/verify.py "$work\MatePreview.exe"
~~~

- 入口接受本地固定磁盘的 UTF-8 JSON 文件，最大 1 MiB。用原始 Python 输出保留数值的文本形式。允许 UTF-8 BOM、缩进和键顺序变化。校验器按键名排序并保留数字原文复算 `plan_sha256`，因此中间程序将 `1.0` 重写为 `1` 需要重新生成计划。字段名与标识符仅接受计划约定的 ASCII 文字。
- 退出码 0 和 `SIMULATED` 表示通过设计检查并得到一组模拟指令，退出码 2 和 `ERROR` 表示拒绝。固定快照禁止送入可动装配模板。摘要不是授权凭证。
- 独立重建以机座和单一转动输入为根的配合树，检查实例唯一性、轴向、配合顺序、传动、刚接父级和设计自由度。机座直属件只允许刚接。齿条两端行程和 `abs(rate) × max(abs(lo), abs(hi)) > 2 × tolerance` 以十进制分数比较。数值速率用双精度重算，相对偏差限 10⁻¹²。
- `commands` 是按应用次序排列的配合指令。`samples` 给出相对初始位置的零位、下限、上限和回零代数值。角度用度，直线位移用 mm。刚接附属件随父组运动，不增加独立坐标。模拟不含实体、接触、求解器或拖动测量。几何绑定与宿主限制可能使设计计划无法原生应用。

## 仅供已审核的专属宿主

编译时将 `$interop` 指向获授权的 `api\redist\SolidWorks.Interop.sldworks.dll`。编译不会启动应用。不要随源码打包厂商库。

~~~powershell
.\native\motion\Build.ps1 -Interop $interop -Out "$work-sdk"
~~~

签名为 `MechRunbook.Motion.MotionMates.Apply(IModelDoc2 fresh, string json, string approvedPlanSha256, Action assertExclusiveNewAssembly, Func<string,IComponent2> resolveComponent, Func<MateCall,MateGeometry> bindReviewedEntities)`。不提供启动、发现、接管、保存、关闭或自动执行入口。真正执行须另行授权，当前只验证了离线编译及模拟。

宿主须在自有 x64 STA 线程中保持对象存活，提供本次新建、可写、活动、未保存且未加配合的单层装配。宿主负责传入独立审核的摘要。每次调用 `assertExclusiveNewAssembly` 都必须核实自建会话、进程和窗口身份、桌面和 Job、所选应用的运行版本、活动装配身份和独占性。失败直接抛出，禁止切换其他会话。宿主负责自有对象生命周期、异常收尾和独立退出审计。组件可能已经写入部分配合，失败后不得继续使用或保存该装配。

`resolveComponent` 依逻辑标识返回唯一的顶层、完整解析的零件实例。只固定机座，其余实例全部浮动。机座刚接附属件通过父级锁定取得约束。运动件刚接附属件保留与父级相同的运动。模板不创建驱动相位等式、绝对姿态锁定或额外的地面配合。

`bindReviewedEntities` 是只读回调。先在任何写入前检查全部几何，应用每个配合前重新取实体。回调需提供装配上下文中的 `ParentEntity`、`PartEntity`，以及所选轴线或面法向对应的世界单位向量 `ParentDirection`、`PartDirection`。库会复查归属、几何类别和已提供的方向。由宿主负责确证实际面、法向、轴线、尺寸原点和装配变换之间的对应关系。回调不得移动实例或改变选择。`AntiAligned` 和 `FlipDimension` 按真实几何方向审核设置。

| 配合指令 | 父件与子件几何 | 约束 |
| --- | --- | --- |
| `concentric` | 一对同轴圆柱面 | 转动副和导向副共用，关闭锁转 |
| `coincident` | 法向与轴平行的两止推平面 | 限制转动副轴向漂移 |
| `parallel` | 法向与轴垂直的两防转平面 | 防止滑动副转动，保留直线行程 |
| `lock` | 父组件与刚接附属组件 | 仅用于计划明确列出的刚接，无需几何回调 |
| `gear` | 传动父件和子件的平行圆柱轴 | 分子为传动比绝对值，分母为 1 |
| `rack_pinion` | 父轮圆柱面、子齿条直边 | 按每转行程设置，mm 转 m |
| `limit_angle` | 法向与转轴垂直的两参考平面 | 高级角度配合，度转弧度 |
| `limit_distance` | 法向与导向轴平行的两平面 | 高级距离配合，mm 转 m |

齿轮与齿条回调必须提供 `UnreversedSign`，即选定实体在 SW 反向选项关闭时相对于约定坐标的传动符号，取 1 或 −1。模板据此设置 `Reverse`，不具备已审核的方向约定时须拒绝。限位回调必须提供 `Initial`，即实测初始绝对角度或距离。计划的相对上下限分别加上该值，再写入高级限位。例如初始角度 90° 加相对范围 [−40°, 40°] 对应 [50°, 130°]。仅支持同一 0° 至 180° 区间内的角度和非负间距，其他范围显式拒绝。

每次配合后强制重建，检查原始位姿漂移、特征错误、配合类型与实例归属，回读锁转、传动参数和上下限。最终要求运动组仍欠约束，机座刚接组完全约束。运动组欠约束本身无法证明恰好一个自由度。返回值始终保留 `UNVERIFIED`、`motion_verified=false` 和 `engineering_release=false`。未来获准实测后仍须独立检查实体绑定、传动比符号、限位两端、非驱动方向漂移、转动自由度、回零、干涉及退出。
