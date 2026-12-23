# 合成小车的 Adams Controls 接线

cart_axis.adm.in 是公开演示用的合成模型。2 kg 小车沿 Z 轴滑动，输入 Drive 为牛顿，输出依次为 AxisTravel（米）和 DriveEcho（牛顿）。PINPUT/17 引用 VARIABLE/31。唯一的 POUTPUT/23 列出 42、43。配置中 pout=0 保持 AEI 默认输出选择。指令从零开始，在第 10 个步长处变为 6 N。采样间隔 0.002 s，50 步共 51 点。

## 离线准备

从源码根目录运行 PowerShell，选择本地、无空格的短 ASCII 新目录。纯文本模板复制后使用 .adm 扩展名。配置放在工作目录之外。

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

确认 PREPARED、solver=NOT_RUN、expected_samples=51。若此前已按[编译说明](../../../native/controls/README.md)成功构建，则跳过构建命令。仅对已审核的可信输入继续。

## 可选的实机调用

此步骤会请求许可并启动厂商求解器。按[宿主要求](../../../native/controls/README.md)检查安装、ABI 和进程隔离。在全新 MATLAB 进程内，从源码根目录调用。installation 由操作者设置为本机实际安装根。运行期间仅在该进程内调整路径和求解器选择，函数返回时尝试恢复。

~~~matlab
addpath(fullfile(pwd,'examples','adams','controls'))
work = fullfile(pwd,'work','cart-run');
library = fullfile(pwd,'work','controls-build','MechRunbook.Controls.dll');
samples = run_cart_axis(installation, work, library);
~~~

返回矩阵按时间、位移和力排列。检查零初值、加载帧、受力方向和后续运动，独立核对 REQ。关闭专属 MATLAB 进程并核实求解器退出后，在原 PowerShell 中复核 MSG。

~~~powershell
python -B -m mechrunbook adams controls-check "$run\cart_axis.adm" "$example\config.json" --msg "$run\cart_axis.msg"
~~~

出现 ERROR、FATAL 或 PINPUT/0 必须排查，即使已有完整采样。消息扫描不验证进程身份、数值物理意义或文件来源。此示例未在厂商软件中实跑。
