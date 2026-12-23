# 合成小车的 Adams Controls 接线

2 kg 小车由静止开始沿 Z 轴滑动。输入 Drive 在 **20 ms** 从 0 变为 6 N，默认保持到 **100 ms**。输出按顺序为 AxisTravel（米）和 DriveEcho（牛顿）。后者取自求解器的 `SFORCE(1,0,1,0)`。`PINPUT/17` 引用 `VARIABLE/31`，唯一的 `POUTPUT/23` 列出 42、43。配置中 `pout=0` 保持 AEI 默认输出选择。

## 离线准备

从源码根目录运行 PowerShell。选择本地、无空格的短 ASCII 新目录。AEI 工作目录起初只能有经审核的 `cart_axis.adm`。配置、脚本和独算文件都放在目录外。

~~~powershell
$example = Join-Path $PWD 'examples\adams\controls'
$build = Join-Path $PWD 'work\controls-build'
$run = Join-Path $PWD 'work\cart-run'
.\native\controls\Build.ps1 -Out $build -Test
if (Test-Path -LiteralPath $run) { throw 'Choose a new working directory' }
New-Item -ItemType Directory -Path $run | Out-Null
Copy-Item -LiteralPath "$example\cart_axis.adm.in" -Destination "$run\cart_axis.adm"
python -B -m mechrunbook adams controls-check "$run\cart_axis.adm" "$example\config.json"
~~~

默认应见 `PREPARED`、`solver=NOT_RUN` 和 `expected_samples=51`。若此前已按[编译说明](../../../native/controls/README.md)构建本版 DLL，可跳过构建命令。仅对已审核的可信输入继续。

`run_cart_axis` 从同目录的 `config.json` 读取宏步长 h（`step_s`，秒）和 `steps`。默认 h 为 0.002 s，共 50 步，含零时刻共 51 点。调整为 0.001 s 时须同时将 `steps` 改为 100，此时共 101 点。加载、可选卸载和终点必须落在通信网格上，且总时长等于 100 ms。示例对不匹配的配置报错，防止工况随步长改变。

## 可选的 Simulink 实机调用

此步骤会请求许可并启动厂商求解器。按[宿主要求](../../../native/controls/README.md)检查安装、ABI 和进程隔离。每轮使用全新的 MATLAB 进程和全新的工作目录。从源码根目录调用，`installation` 设为本机实际安装根的绝对路径。运行期间仅在该进程内调整路径和求解器选择，函数退出时尝试恢复。

~~~matlab
addpath(fullfile(pwd,'examples','adams','controls'))
work = fullfile(pwd,'work','cart-run');
library = fullfile(pwd,'work','controls-build','MechRunbook.Controls.dll');
samples = run_cart_axis(installation, work, library, 200);
~~~

每轮只选一种调用，按需替换最后一行。

| 调用 | 工况与交换方式 |
| --- | --- |
| `run_cart_axis(installation, work, library)` | 保留三参数 `mr_adams_aei`，每个宏步交换一次，20 ms 加载后保持。 |
| `run_cart_axis(installation, work, library, 200)` | 使用 `mr_adams_aei_refined`，在加载边沿额外交换一次。第四参数 `edgeDivisions` 为 2 至 1024 的整数。 |
| `run_cart_axis(installation, work, library, 200, 0.060)` | 20 ms 加载，60 ms 卸载至 0 N。第五参数 `releaseTime` 以秒计，须大于 0.020 且不大于 0.100。两个 Step 块通过 Sum 相减，每个切换边沿各多交换一次。 |

细分模式在输入变化时先保持旧指令，推进到边沿前 h/N，再用新指令推进最后 h/N，N 为 `edgeDivisions`。h 为 2 ms 且 N 为 200 时，加载前的保持点为 19.99 ms，最后一小段为 10 µs。新载荷仍可能在这一小段内提前生效。该窗口不代表积分误差上限，也不保证精确瞬时切换。实际精度还受求解器设置和时间分辨率影响。

`samples` 的三列依次为 Simulink 时间（秒）、小车位移（米）和求解器反馈的力（牛顿）。仅保留每个宏步时刻的实际输出。示例用指令检查力反馈，不改写测量值或移动时间。关闭专属 MATLAB 进程并核实求解器退出后，在原 PowerShell 中复核 MSG。

~~~powershell
python -B -m mechrunbook adams controls-check "$run\cart_axis.adm" "$example\config.json" --msg "$run\cart_axis.msg"
~~~

出现 ERROR、FATAL 或 PINPUT/0 必须排查，即使已有完整采样。消息扫描不验证进程身份、数值物理意义或文件来源。逐时刻核对 REQ 中的位移和力，另查细分产生的旧载荷保持点。不能按文件行号直接对齐。

## 独立求解器对照

`cart_axis.acf.in` 对应 20 ms 加载后保持的工况。沿用上面的 `$example`，另建独算目录。

~~~powershell
$solo = Join-Path $PWD 'work\cart-solo'
if (Test-Path -LiteralPath $solo) { throw 'Choose a new working directory' }
New-Item -ItemType Directory -Path $solo | Out-Null
Copy-Item -LiteralPath "$example\cart_axis.adm.in" -Destination "$solo\cart_axis.adm"
Copy-Item -LiteralPath "$example\cart_axis.acf.in" -Destination "$solo\cart_axis.acf"
~~~

在该目录内用已获许可且兼容的 Adams 独立求解器运行 `cart_axis.acf`，确认 MSG 正常完成并检查 REQ。第一段以零力推进至 0.020 s，随后将 `VARIABLE/31` 改为 6 N，第二段推进至 0.100 s。两段默认分别输出 10 和 40 步。若与其他 h 对照，保持两个 END 时刻不变，将两段的 STEPS 分别设为 0.020/h 与 0.080/h。REQ 在 20 ms 可能同时记录换力前、后的状态，应保留两行，分别核对 0 N 和 6 N。与加载后的宏步对照时取换力后状态。

理想无摩擦条件下，受力时加速度为 3 m/s²。保持至 100 ms 的理论末位移为 9.600 mm。若在 60 ms 卸载，小车随后匀速运动，理论末位移为 7.200 mm。后一工况用于检查 Simulink 脉冲，随附的两段 ACF 只覆盖保持加载。理论值仅用于核对。
