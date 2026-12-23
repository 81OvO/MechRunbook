# 电机驱动滑台的闭环抗扰验证

Simulink 生成位置指令，计算直流电机端电压、电流和驱动力。Adams Controls 用这些力推进质量 2 kg 的直线滑台，把实际位置和有符号轴向力送回 Simulink。两次运行使用同一机构、初态和负载。打开控制时观察卸载后能否回到目标，关闭控制时检查变化是否确实来自反馈。

## 模型与对照

- 20 ms 时目标从 0 变为 10 mm。350 ms 加入 −4 N，450 ms 卸载，800 ms 结束。闭环组 `closed` 始终使能控制，`cut` 组从 350 ms 起把端电压置零。此时仍有反电动势与电磁制动，电机没有开路或脱离负载。
- 采样周期 h 默认 1 ms。显式延迟一拍取得反馈 x₁，再延迟一拍取得 x₂，速度估计 v = (x₁ − x₂) / h。控制器将 1000 × (目标 − x₁) − 30 × v 限幅至 ±8 V。所有方程采用 SI 单位。
- 电阻 R = 2 Ω，电感 L = 10 mH，力矩常数 Kt = 0.1 N·m/A，反电动势常数 Ke = 0.1 V·s/rad，带轮半径 r = 10 mm。令 a = exp(−hR/L)，电流为 a × 上一拍电流 + (1 − a) × (端电压 − Ke × v/r) / R。该离散化假设每拍内电压和估计转速恒定。驱动力为 Kt × 电流 / r。
- 使用本目录的 `cart_axis.adm.in`。端口 17 输入电机驱动力与扰动力之和，默认输出列表 23 依次返回位置和 `SFORCE(1,0,4,0)` 测得的全局 Z 向力。原有[阶跃示例](../controls/README.md)的第 1 分量只返回力的大小，无法区分驱动与反向制动。
- 积分器采用 GSTIFF/SI2，误差参数 1e−9，最大步长 50 µs。每当力改变，桥接器保持旧值至当前时刻前 h/100，再用新值推进最后 h/100。此处仍有 10 µs 或 5 µs 的提前作用窗口。反馈延迟与提前作用是两个不同效应。

本例验证软件间的离散闭环。电机采用理想传动，滑台无摩擦，未建模转子惯量、驱动器电流限制、齿隙、传感器噪声和硬件通信抖动。结果不能作为实体设备的稳定性或保护验证。

## 运行

按[适配器说明](../../../native/controls/README.md)先核对本机授权、AEI 接口、受信路径与专属进程监督条件。使用 Windows x64 和短的本地 ASCII 路径，模型工作目录不含空格。仅运行审核过的输入。以下命令从源码根目录执行。

~~~powershell
$demo = Join-Path $PWD 'examples/adams/servo'
$build = Join-Path $PWD 'work/servo-build'
$root = Join-Path $PWD 'work/servo-test'
.\native\controls\Build.ps1 -Out $build -Test
if (Test-Path -LiteralPath $root) { throw 'Choose a new run folder' }
foreach ($mode in 'closed','cut') {
    $run = Join-Path $root "$mode/model"
    New-Item -ItemType Directory -Path $run | Out-Null
    Copy-Item -LiteralPath "$demo/cart_axis.adm.in" -Destination "$run/cart_axis.adm"
    python -B -m mechrunbook adams controls-check "$run/cart_axis.adm" "$demo/config.json"
    if ($LASTEXITCODE -ne 0) { throw 'Review inputs' }
}
~~~

两组应各显示 `PREPARED` 和 801 个期望采样点。每组使用一个新启动的受监督 MATLAB 进程，指定超时、私有临时目录及偏好目录，记录 MATLAB 与求解器身份和退出状态。把 `installation` 设为本机兼容的 Adams 安装根绝对路径。先运行 `closed`，确认求解器和宿主均已退出，再在全新进程中把 `mode` 改为 `cut` 并运行同一段代码。示例会启动真实求解器并请求许可。

~~~matlab
mode = 'closed';
addpath(fullfile(pwd,'examples','adams','servo'))
folder = fullfile(pwd,'work','servo-test',mode);
library = fullfile(pwd,'work','servo-build','MechRunbook.Controls.dll');
samples = run_servo(installation,fullfile(folder,'model'),library,mode);
writetable(samples,fullfile(folder,'samples.csv'))
~~~

函数在内存构建模型，结束后关闭并恢复搜索路径、工作目录和相关环境变量。CSV 含时间、目标、位置、延迟位置、速度估计、电压、电流、扭矩、驱动力、扰动力、总力、轴向力回读及使能，列名标明单位。REQ 另含旧指令保持点。

## 核验

回到原 PowerShell 窗口。检查 MSG 中的求解器 PID 与监督记录，审阅警告和执行日志。遇到进程状态不明、错误、PINPUT/0 或未完成的仿真即停止。数值核验与拒绝测试都只读取既有文件。

~~~powershell
foreach ($mode in 'closed','cut') {
    $run = Join-Path $root "$mode/model"
    python -B -m mechrunbook adams controls-check "$run/cart_axis.adm" "$demo/config.json" --msg "$run/cart_axis.msg"
    if ($LASTEXITCODE -ne 0) { throw 'Review MSG' }
}
$files = @("$root/closed/samples.csv", "$root/closed/model/cart_axis.req",
           "$root/cut/samples.csv", "$root/cut/model/cart_axis.req")
python -B "$demo/verify_servo.py" @files
if ($LASTEXITCODE -ne 0) { throw 'Review traces' }
python -B "$demo/check_rejections.py" @files
if ($LASTEXITCODE -ne 0) { throw 'Review regression checks' }
~~~

`verify_servo.py` 逐点核对两组扰动前的共同轨迹、传感器延迟、电机方程、力的正负和每个保持点。用每段恒定总力独立积分 2 kg 质点的运动，与 REQ 全部位移点比较，最大允许差为 0.002 mm。它只支持本例的 ASCII A.R3 单请求格式和六位有效数字。程序同时检查以下条件。

- 启动超调小于 5%，从 250 ms 至扰动前保持在 ±0.2 mm 内。
- 闭环从加载起的最大绝对偏差小于 1.5 mm，卸载后 200 ms 内回到 ±0.2 mm 并保持到结束，终点误差小于 0.05 mm。
- 断控组终点误差大于 5 mm，卸载后未恢复并保持在上述范围内。

通过时返回 `NUMERICAL_CHECKS_PASSED`。离线程序不启动求解器，无法证明数据来源。拒绝测试在临时目录中变更信号、符号、时序和请求记录，原始文件保留。需要半步复验时，在独立源码副本中把 `config.json` 的 `step_s` 与 `steps` 一起改为 0.0005 与 1600，使用全新运行目录执行相同流程。

## 本例实测

| 采样周期 | 每组 CSV / REQ 点数 | 闭环峰值扰动误差 | 卸载后恢复 | 闭环终点 | 断控终点 | 峰值电流 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 ms | 801 / 1582 | 0.770 mm | 41 ms | 9.999993 mm | 2.000066 mm | 3.205 A |
| 0.5 ms | 1601 / 3162 | 0.771 mm | 43 ms | 9.999995 mm | 2.000094 mm | 3.117 A |

两种采样周期下均达到 ±8 V 限幅中的正上限，未见启动超调。四轮 MATLAB 和 Adams Controls 求解器均返回 0。每轮 MSG 有两项警告，分别涉及未设置线程亲和性及未指定预热时间。宿主退出后有三个 MathWorks 辅助进程由专属作业在宽限期结束时回收，监督脚本记录返回码 2，最终作业内无活动进程。以上结果仅适用于该模型及对应运行条件。
