# Adams Controls 离散适配器

仅适用于受信的 Windows x64、.NET Framework、已获许可且兼容的 Adams Controls 安装与 MATLAB/Simulink 正常仿真模式。模板通过官方 AEI 选择 C++、批处理、自动初始化、离散协同仿真、本机管道、Simulink 先行、零阶保持及零输入初值。未调用原 MEX，也不改厂商安装。具体接线见 [合成小车示例](../../examples/adams/controls/README.md)。

## 独立编译与离线测试

在源码根目录运行。编译器来自 64 位 .NET Framework。构建不读取许可或加载厂商 DLL。

~~~powershell
$build = Join-Path $PWD 'work\controls-build'
.\native\controls\Build.ps1 -Out $build -Test
~~~

新目录内生成 MechRunbook.Controls.dll。加 -Test 会另外编译 Contract.exe，使用内部替身验证 JSON、端口与 ADM 的对应关系、调用顺序、重复时间、失步、边沿交换、子步异常清理和 51 点采样。SIMULATED 仅表示离线契约测试通过。不要发布构建目录。

## 宿主调用

- 先用 Python 的 controls-check 核对用户已审阅的 ADM 与配置。Definition.Load(configPath) 读取相同的 UTF-8 JSON。输入输出各支持 1 至 128 个通道。每个 VARIABLE 都要有唯一编号和紧邻的 adams_view_name。只支持单行声明和单行 VARIABLES 列表。pin 必须是正数，指向 PINPUT 列表。pout 为零时必须有唯一 POUTPUT，向 AEI 仍传零。非零值必须指向匹配的列表。变量编号和列表编号分开传递。
- 配置安装根和工作目录时使用本地固定磁盘上的绝对 ASCII 路径。工作目录不含空格，只放本次可信的同名 ADM。进程当前目录必须与之相同。宿主使用专属进程，提前配置本次进程所需的运行库、许可及 MSC_CONTROLS_SOLVER_SELECT=CXX。不要把不受信任的目录加入 DLL 搜索路径。检查安装的 controls/aei_inc/mdi_aei.h、ac_def.h 和 controls/examples/AEI/AEI_proto.c 与本实现的 ABI 相容。接口不兼容时停止。
- 在同一线程上调用 Session.Open(spec,installation,workingDirectory)，然后依次调用 Sample(t,u)。每次返回按 outputs 排列的新向量。时间从零到 steps × step_s，两端均采样。输入必须为有限实数，零时刻使用零输入。默认模式下每个宏步只调用一次 AEI_Outputs 和 AEI_Update。重复时间且输入相同才可读取缓存。拒绝改写已提交输入、跳步、回退及非有限数。闭环须在反馈路径使用显式延时以避免代数环。仅支持固定步长和一次运行，禁用 Fast Restart、并行实例、变步长和状态回放。
- 使用 finally 释放 Session。首次错误立即中止。结束时同时检查 Complete、求解器退出、MSG 与独立的数值对照。按官方 AEI_proto.c 示例把 AEI_Exception 非零当作异常。返回零但附带消息或收到非零 repartition 请求也会中止。个别诊断可能只出现在 MSG。日志和外部求解器的启动、退出与超时均由宿主监督。库内的同步原生调用无法自行打断阻塞的求解器。
- 使用 mr_adams_aei 时，先用 NET.addAssembly 加载上面构建的 DLL 并将本目录添加至本次 MATLAB 路径。Level-2 MATLAB S-Function 的三个不可调参数依次为配置文件、安装根、工作目录的完整路径。一个实数输入向量和一个实数输出向量按配置顺序排列。原生库保留到专属进程退出。

## 可选的输入切换细分

对于阶跃、脉冲等分段常值输入，可显式调用 `Session.OpenRefined(spec, installation, workingDirectory, edgeDivisions)`。保留原有的 `Sample(t,u)` 采样方式。整数 N 即 edgeDivisions，范围 2 至 1024。默认 `Session.Open` 仍然使用原有交换方式，无需改配置。Simulink 使用 `mr_adams_aei_refined` 时，在原有三项路径参数后增加第 4 项数值参数 N。

当任一输入通道相对上一个已提交向量发生变化，适配器先保持整个旧向量，令求解器推进到 `t_k - h/N`，再用新向量推进到 `t_k`。这里 h 为宏步长。每次切换只增加一次原生交换。每次交换都执行 AEI_Outputs、状态及输出检查、AEI_Update 与异常检查。只将宏步终点实际返回的输出交给宿主。相同时间、相同输入复读缓存。子步异常会终止会话，不允许在部分提交后重试。

- 这会把新载荷可能提前生效的时间限制在末段 h/N 内。该窗口大于零，仍要检查事件时刻、力和运动响应。N 无法替代积分器误差设置。更大的 N 可能受到浮点分辨率、求解器最小步长或 REQ 文本精度限制。
- 精确比较每个输入值，连续变化或带噪声的信号可能每帧都触发细分。此时应先验证零阶保持假设和计算成本。不支持从两个采样值推断任意的帧内切换时刻。
- 建议宿主记录 `EdgeDivisions`、`ChangedFrames`、`ExchangeCount` 和 `LastEdgeStart`。最后一项在尚未发生细分时为 NaN。完成一次细分仿真后，交换数应为 `steps + 1 + ChangedFrames`。核验逐点输出时，按时间匹配 REQ，额外检查旧输入保持点。不能把多出的行当作后续宏步。

在合成小车的本机 C# 试跑中，宏步长 2 ms，20 ms 切换到 6 N，100 ms 时理想位移 9.600 mm。默认模式实测 10.104 mm，N=20 时 9.62810625 mm，N=200 时 9.60244545 mm。N=200 的输入保持点在 19.99 ms，末段为 10 µs。另一次在 60 ms 卸载，实测末位移 7.20164532 mm，理想值 7.200 mm。空载位移保持为零。这些数值仅限该模型和运行条件，其他安装、输入和步长需要独立验证。
