# 伺服丝杠模组的 Adams 与 Simulink 联仿

从同一套 SOLIDWORKS 工程保存重开后的 `results.json` 生成一自由度理想丝杠模型。Simulink 分别发送电机转矩和轴向外载。Adams Controls 经两个独立的力元求解平台运动，返回位置与两个有符号轴向力。每个工况使用独立进程和工作目录。生成输入、核对已有数据和单元测试均可离线完成。

## 机构和单位

| 重开读数 | 在模型中的作用 |
|---|---|
| `mechanism.assembly` 和每个零件实例的 `id`、`file`、`motion` | 标识同一机构。两只滑块分别计入，固定件不参与运动能量。 |
| 零件尺寸、密度、实体质量属性、轴线位姿 | 确认同轴，按体积和密度复核质量，按实体惯量核对 J。沿用设计密度，材料及电机参数待实物核定。 |
| 螺旋副的两端实例、直线限位、防转约束 | 约化到平台沿全局 Z 的有符号位移 x，逐样本检查可用行程。 |
| 重开的导程 p、初始及第一段重建位姿 | 用转角与螺母独立位移复核符号、单位及 `Δx = p × Δθ / 360°`。 |

p 以 mm/转计，传动系数 r = p × 0.001 / (2π)，单位 m/rad。转动件为 MotorShaft、Coupling 与 BallScrew，惯量 J 是三者绕 Z 的转动惯量之和。平动质量 m 来自 BallNut、Table 和两只 Slider。理想传动给出 x = rθ 和轴向驱动力 F = T/r。按动能等价，Adams 的平动质量 M = m + J/r²。模型中 PART/2 的转动自由度由 TRANSLATIONAL 完全锁定，IP 只用于填充被约束的自由度。丝杠的转动惯量已反映在 M 中。CSV 的角度和估计角速度均由位移映射而来。求解器中没有独立旋转体或三维接触。

`PINPUT/17` 的 31、32 依次为轴转矩 N·m、外载 N，`POUTPUT/23` 的 42、43、44 依次为位移 m、驱动轴向力 N、扰动轴向力 N。通过 AEI 的默认输出列表选项 `pout=0` 选择唯一的 23 号列表。SFORCE 的第 4 分量给出全局 Z 向有符号力。两个力元的参考标记位于 −2 m，在本例行程内作用方向保持一致。

## 试验设定

- 固定步长 h 为 1 ms 或 0.5 ms。20 ms 时目标从零变到 +3 mm，250 ms 时换向到 −2 mm。500 ms 起施加 −40 N，600 ms 卸载，900 ms 结束。每个步长都跑 `closed` 和 `cut` 两组。断控组在 500 ms 起将端电压置零，电枢仍存在反电动势和制动电流。
- 延迟一拍的位置为 x₁，再延迟一拍为 x₂，角速度估计 ω = (x₁ − x₂)/(h r)。电压请求为 2 × (目标 − x₁)/r − 0.018ω，电源限幅 ±12 V。等效直流电机采用 R = 2 Ω、L = 4 mH、Kt = 0.05 N·m/A、Ke = 0.05 V·s/rad。令 a = exp(−Rh/L)，每拍电流为 a × 上一拍电流 + (1 − a)(电压 − Ke ω)/R，T = Kt × 电流。
- GSTIFF/SI2 误差参数 1e−9，最大积分步长 50 µs。输入向量变化时，桥接器将上一拍转矩与负载保持到当前采样时刻前 h/100，再用本拍值推进最后 h/100，存在 10 µs 或 5 µs 提前作用窗口。反馈延迟与载荷提前窗口分别核对。
- 该模型用于控制算法和理想机构的接口验证。未建模丝杠柔性、滚道、摩擦、回差、驱动器电流保护、独立的电机转子内部构造和限位碰撞。行程只作为结果约束。不得据此放行实体设备或选定电机。

## 生成与执行

从源码根目录运行。先审阅 [AEI 接口与环境说明](../../../native/controls/README.md)，确认本机 Windows x64、许可、接口兼容性及进程监督条件。使用短的本地 ASCII 绝对路径，工作目录中不含空格。把 `$sw` 设置为已核准的完整 SW 结果文件，原始字节参与追溯。另行核对创建记录、原生文件摘要、重开结果和进程审计。

~~~powershell
$demo = Join-Path $PWD 'examples/adams/axis'
$root = Join-Path $PWD 'work/axis-trial'
$build = Join-Path $PWD 'work/axis-bridge'
.\native\controls\Build.ps1 -Out $build -Test
python -B "$demo/test_axis.py"
if ($LASTEXITCODE -ne 0) { throw 'Inspect offline tests' }
python -B "$demo/axis_plant.py" $sw $root
if ($LASTEXITCODE -ne 0) { throw 'Inspect the CAD record and output path' }
foreach ($k in 'closed','cut','closedfine','cutfine') {
    python -B -m mechrunbook adams controls-check "$root/$k/model/screw_axis.adm" "$root/$k/config.json"
    if ($LASTEXITCODE -ne 0) { throw 'Review the deck' }
}
~~~

`axis_plant.py` 只创建新目录。每组的 `plant.json` 包含机构原始读数和等效参数，`config.json` 指定采样与端口顺序，`model` 子目录只含这一轮的 ADM。常规组 901 点，半步组 1801 点。输入备好后，先人工审查，再在专属受控 MATLAB 进程中调用下列函数。将 installation、sourceRoot、caseFolder、library 分别设为已核准的安装根目录、源码根目录、本次工况目录和刚生成的 MechRunbook.Controls.dll 的完整路径。此调用会启动真实求解器并占用许可。

~~~matlab
addpath(fullfile(sourceRoot,'examples','adams','axis'))
samples = run_axis(installation,caseFolder,library);
~~~

保存的 `mrScrewServo.slx` 可供检查控制框图。重新仿真时在全新的工况目录运行函数，它设置当前进程的 `MR_AXIS_ROOT` 和 `MR_AXIS_CASE`、加载适配器并重建模型。每次仅运行一组。保留 MATLAB 日志、CSV、ADM、REQ、MSG、软件及输入摘要、独立桌面与 Job 中的 PID 和退出码、退出后进程及事件检查。若超时、异常或状态不明，先保全证据并审阅。宿主和求解器必须正常结束。辅助进程被专属 Job 回收时单独记录。

## 复算与变型

~~~powershell
foreach ($k in 'closed','cut','closedfine','cutfine') {
    $d = Join-Path $root $k
    python -B -m mechrunbook adams controls-check "$d/model/screw_axis.adm" "$d/config.json" --msg "$d/model/screw_axis.msg"
    if ($LASTEXITCODE -ne 0) { throw 'Review solver messages' }
}
python -B "$demo/verify_slx.py" $sw $root
if ($LASTEXITCODE -ne 0) { throw 'Inspect the saved block diagrams' }
python -B "$demo/verify_axis.py" $sw $root
~~~

`verify_slx.py` 离线核对本例保存的模型结构，包括根系统、32 个模块、48 条端口连接、控制参数、桥接入口与固定步长。主要适用于 `blockDiagram.json` 和 `systems/system_root.xml` 的组合。旧的分离式 XML 结构仅作兼容解析，未经旧版本宿主复验。图检查不能判断任意模型是否可安全执行。

复算会重新生成全部输入进行逐字节比较，核对两组扰动前的共同轨迹、反馈延迟、限幅、电流递推、力方向和每次切换时的 REQ 保持点。按轴侧方程 (J + m r²) α = T + r F外载 对每段恒定转矩独立积分，要求所有 REQ 位移残差小于 2 µm。只接受本例的一请求、六位有效数字 ASCII A.R3 格式。

- 正向 200 至 250 ms 前、反向 450 至 500 ms 前的跟踪误差均须在 ±0.15 mm 内。
- 闭环加载后峰值误差小于 1 mm，卸载后 200 ms 内回到 ±0.05 mm 并保持，终点误差小于 0.02 mm。
- 断控组终点沿负向偏离超过 0.8 mm，卸载后未恢复并保持在 ±0.05 mm 内。
- 两步长公共时刻的最大位移差小于 0.2 mm，终点及峰值扰动误差的变化分别小于 0.03 mm。

导程变型使用新的 SW 证据和新目录重复上述实测。按下面的命令比较两套结果。校验包括导程绝对值、等效质量及各工况的扰动响应变化。输出差值按变型减基线计算。

~~~powershell
python -B "$demo/verify_axis.py" $sw $root --variant $variantSW $variantRoot
~~~

`NUMERICAL_CHECKS_PASSED` 仅说明已有数据通过计算检查。程序没有调用求解器，无法独自证明数据来源。离线测试使用合成输入，故障注入覆盖错误的配合、位姿、惯量、计数、控制信号、力方向、时序和文件内容。
