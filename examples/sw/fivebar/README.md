# 双输入五杆的原生工程与复核

含驱动尺寸试改、非零位保存、关联工程图和原生明细表的新流程见[交付与迁移 / Issue and relocation](ISSUE.md)。下文保留早期的建模、制图和初始位置复核流程。

本例采用五个平面刚体。固定架两轴心相距 120 mm，下层两曲柄各 40 mm，顶层两开槽连杆各 100 mm。角度从 +X 朝 +Y 为正。初始角 30°、150°，取两圆上交点。五个转动副在平面内施加十个独立标量约束，正常构型下四个运动体的十二个坐标剩两个独立输入。刚性对照将两曲柄固定在子装配内，闭合后的连杆没有独立运动。接近奇异位时要单独判断约束秩和末端雅可比。

[解析计算与示例](KINEMATICS.md)可独立运行。原生试验按[受控运行条件](../advanced/README.md)准备本机已核对的程序、互操作程序集、空白零件、装配和第一角 A3 图纸模板。模板题栏使用代号、名称、比例和质量等中文属性。各次使用不同的全新本地目录，保留原始输入和失败现场，不得复用正在运行的实例。本例不安装加载项，也不使用丝杠导程参数。

## 创建原生对照

在源码根目录执行。调用者提供各路径，先按原生样例说明构建 ExampleLab.exe 并通过隔离演练。下列 PowerShell 参数表只适用于受控本机。

~~~powershell
$common = @('--controlled-local','--app',$app,'--tool',$tool,'--part',$part,'--assembly',$asm,'--drawing',$drawing)
python -B examples/sw/advanced/run.py @common --axis five-build --out $build
python -I -B examples/sw/fivebar/audit.py $build
~~~

新建五种零件和 FiveDrive.SLDASM，再保存刚性 FiveRigid.SLDASM。确认字节一致后在副本 FiveBar.SLDASM 切换嵌套实例的求解方式。两份顶层在同一运行内先后关闭重开。子装配内各有两对同心与端面重合配合，顶层两对跨层配合再加一个输出端同心配合。

## 出图和迁移

先审查构建返回、闭环误差和逐个模型来源。将已核对的八份模型原样复制到独立空目录。图纸和迁移各使用一份独立的接收副本。清单放在副本以外，对照上游的 results.json 中 sha256 逐项核验，再将独立确认的清单 SHA-256 赋给 $approved。清单只能标记文件内容，不能代替来源信任或审批。

~~~powershell
python -I -B examples/sw/fivebar/package.py five-draw $inputModels $index
python -B examples/sw/advanced/run.py @common --axis five-draw --change-set $inputModels --manifest $index --expect-sha256 $approved --out $drawingRun
python -I -B examples/sw/fivebar/audit.py $drawingRun
~~~

将制图输出中的八份模型、FiveBar.SLDDRW 和 FiveBar.pdf 整套复制到另一路径。重复前述审查并使用新清单和摘要。先解析图纸引用，再只读重开两种装配并重做程序视口试验。逐一对比上游、接收目录和实际读回的文件，所有字节须保持一致。

~~~powershell
python -I -B examples/sw/fivebar/package.py five-verify $package $newIndex
python -B examples/sw/advanced/run.py @common --axis five-verify --change-set $package --manifest $newIndex --expect-sha256 $newApproved --out $verify
python -I -B examples/sw/fivebar/audit.py $verify
~~~

## 判断范围

- 主试验从顶层连杆的实体材料处牵引，位置指令由选定的两角轨迹投影至受控视口。以实测的两角求上交点，同两连杆端坐标分别比较。控制光标位置不等于指定实测角度。两侧角度可能同时变化。
- 另设直接拖下层左曲柄的对照。程序在重建之前可能读到旧的上层位姿。该滞后必须单列，检查保持的原位姿和重建后的闭合，禁止把这些帧并入已闭合帧。原生实例的固定标记及求解状态均依赖上下文，整体自由度由图谱、位姿和两组独立输入共同判断。
- 每次运行后检查进程、设置、输入、事件、原始退出码和所有证据。发生异常先保全并审查，禁止自动重试。仅在操作完成、关档并请求退出之后出现 0xC0000005 且其余检查完整通过时，可另加 --functional 分列功能和退出告警。它不生成严格收据，不能作为普通 --source。其他退出异常不合格。
- 仅检查离散姿态与程序视口。解析拒绝不代表实际触发 CAD 求解器故障。人工手拖、连续干涉、紧固设计、物理性能、异机兼容性和制造均需另验。
