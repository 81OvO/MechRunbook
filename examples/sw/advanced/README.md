# 双轴传动、螺旋副与关联图纸

这是一组尺寸固定的原生 SOLIDWORKS 示例。所有几何由 [C# 构建器](../../../native/swexamples/ExampleModels.cs) 在新目录中生成。它不读现有客户模型，也不要求接收者安装 MechRunbook 插件。

| 打开文件 | 可以检查的内容 |
| --- | --- |
| Transmission.SLDASM | 先展开固定的 Frame 子装配，再拖动小转子的偏心孔附近。主动与从动轮同心定位在子装配内的轴座上，端面重合，原生齿轮配合使大轮反向转动半角。 |
| Frame.SLDASM | 轴座固定，横梁通过原生锁定配合定位。 |
| ScrewSlide.SLDASM | 在独立示例中旋转小转子，原生螺旋配合按正向每转 1 mm 的导程移动。可从侧向观察轴向位移。 |
| Carrier.SLDPRT | 三个可编辑特征依次形成切角底板、两个轴座凸台和八个贯通孔。重开时比对特征健康度、单实体和独立几何体积。 |
| Carrier.SLDDRW 与 Carrier.pdf | A3 横向第一角法。主视、左视、俯视和等轴测四视图关联轴座模型。图上有孔位、外形和厚度文字说明。 |

搬运时完整保留 models 文件夹中的 9 个同级文件。两个轮子是节圆与轴颈的简化模型，偏心孔用作旋转标记。螺旋副演示的是约束关系，模型没有螺纹牙型。转子与孔使用名义尺寸，未校核装配间隙、干涉全行程、承载能力或寿命。草图可编辑，未完全尺寸约束。图中文字是本例公称值，修改几何后需重新核对。题栏沿用模板占位，材料、公差和签审未定，禁止据此加工。

## 离线检查

在源码包根目录下执行。第一条只用 Python 标准库，验证正常运动和若干反例。构建需要 Windows x64、.NET Framework 4.8 和本机可信 SOLIDWORKS Interop 文件。仅构建及默认演练均不会启动 SOLIDWORKS。演练运行私有桌面上的辅助进程，检查进程归属、退出及解析体积。

~~~powershell
python -B .\examples\sw\advanced\test_motion.py
$interop = Read-Host 'Full path to SolidWorks.Interop.sldworks.dll'
$base = Join-Path ([IO.Path]::GetTempPath()) ('mr-sw-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $base | Out-Null
$bin = Join-Path $base 'bin'
.\native\swexamples\Build.ps1 -Interop $interop -Out $bin
$tool = Join-Path $bin 'ExampleLab.exe'
python -B .\examples\sw\advanced\run.py --tool $tool --out (Join-Path $base 'dry')
~~~

## 单次受控实测

需要已授权、非提权的 Windows 专用会话，使用可信任的正式版程序和本地空白模板。关闭其他 SOLIDWORKS 实例，确保没有 MechRunbook 加载项注册和其他抓取任务。优先使用可丢弃的隔离测试机。仅在演练与前置检查通过、能够现场监测时执行下一段。每次都要使用新路径。界面需允许拖动零部件并提供足够大的视口。列表中没有文件迁移或自动改写引用的动作。

~~~powershell
$app = Read-Host 'Full path to SLDWORKS.exe'
$part = Read-Host 'Blank .prtdot'
$assembly = Read-Host 'Blank .asmdot'
$drawing = Read-Host 'A3 landscape .drwdot'
$dest = Join-Path $base 'trial'
python -B .\examples\sw\advanced\run.py --controlled-local --app $app --part $part --assembly $assembly --drawing $drawing --tool $tool --out $dest
if ($LASTEXITCODE -ne 0) { throw 'Inspect the retained evidence before another operation' }
python -B .\examples\sw\advanced\audit.py $dest
~~~

执行器在私有桌面上挂起创建自己的进程，核验 Windows Job、启动时间、映像和窗口归属，只通过指定 PID 的 ROT 项访问新会话。它临时调整该实例的视口和窗口尺寸，在只读重开的装配中核对命中的输入件，再向专属视口发送鼠标消息，结束后恢复窗口状态。不会向系统鼠标或前台窗口发送输入。视口拖动仅用于程序驱动验证。普通客户端的人手拖动与另机保存重开需另行检验。

每个可动装配取一个初态，正、反向各取四个按住点、释放点和强制重建点。用实际变换反算输入角和从动量，齿轮角度误差须小于 0.01°，螺旋副轴向误差须小于 0.0001 mm。两向行程各大于 20°，回到初始角附近 5° 内。鼠标轨迹的目标弧度受拾取阈值和像素离散影响，传动精度以实测输入角计算。

部分安装回读齿轮直径的顺序与创建时相反，脚本会保存原始读数并独立检查带符号的角位移。曾观察到 DragAsUI 调用返回成功但从动件未动，故仅以视口实际结果判运动。螺旋副样例明确限于 1 mm/转。测试过的其他导程存在写入值与回读值不符，不能据此推断任意导程可用。

## 证据和失败处理

- 查看 lab/events.jsonl 追溯建模、装配、视口拾取、拖动和退出步骤。lab/results.json 保存重开树、配合、几何、图纸引用、运动采样和文件摘要。
- 原生工作进程与监督进程独立确认宿主结束。原生返回码 3 表示仍须等待外层核验。取得常规收据需要正常退出、外层 Python 返回 0 和离线复核通过。离线复核检查证据内部一致性，不证明证据来源。
- 监测复用 [受控入口](../controlled.py) 和 [Windows 日志检查](../Observe.ps1)。监测的是部分选项、启动加载项、颜色及指定时段日志。私有桌面不能隔离整个用户配置。即使日志没有对应故障事件，仍需核对宿主退出码。
- 仅对使用 --axis 的[单次伺服模组操作](../axis/README.md#分项复算)，可执行 `python -B examples/sw/axis/audit.py $dest --functional`。功能复算、关闭文档和安全检查均完成后，宿主仅在退出阶段报 0xC0000005，可记录功能通过和退出告警。保留原始返回码 2 和全部记录，不补写收据，不能把告警轮用作 --source。本文的双轴示例沿用其原有审计。
- 若要中断，可在本轮 lab 目录创建空文件 abort.go。工作进程在检测到它后尝试关闭自有文档，监督进程设有独立硬时限。失败时保留现场，先核实退出、残留和所有输入，禁止自动重放。
