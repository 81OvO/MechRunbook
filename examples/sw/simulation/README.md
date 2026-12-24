# SOLIDWORKS Simulation · 受控悬臂梁算例

[独立梁求解 / Independent solver](../../fea/README.md) · [受控入口 / Runner](../advanced/run.py) · [研究设置 / Studies](../../../native/swexamples/AxisSimulationSolve.cs)

只处理程序在新会话内创建的 20 × 10 × 300 mm 矩形实体。零件沿 +Z 延伸，Z = 0 整面固定。线弹性钢取 E = 210 GPa、ν = 0.3、ρ = 7800 kg/m³。假设与公开梁算例一致，三个研究分开建网求解。

This benchmark builds its own solid along +Z and clamps the entire Z = 0 face. It takes no user geometry. The three independent studies use the same idealised steel and geometry as the public beam example. The requested tetrahedral mesh size is 4 mm with 0.2 mm tolerance. Check actual mesh counts and returned units in each result.

| 研究 / Study | 条件 / Case | 提取 / Output |
|---|---|---|
| static | 自由端面沿 −Y 合力 100 N / transverse force | 节点应力与位移、反力 / nodal stresses, displacements and reactions |
| frequency | 无预载 / no preload | 前三阶频率与相对振型 / three frequencies and relative shapes |
| buckling | 自由端面向内 5 MPa，合力 1000 N / axial pressure | 前三阶载荷因子与相对形态 / three load factors and relative shapes |

## 环境与运行 / Running locally

仅在已获许可的 Windows 交互会话使用。需要本地 SOLIDWORKS、Simulation、两份匹配的 API interop、.NET Framework 4.x 和 Python 3.12。频率及屈曲还需要相应许可。先核对可信安装来源及空白模板，关闭自己的其他作业并确认没有外部实例。不要以管理员运行。没有许可、插件被禁用或求解报错时保留原始记录，排查后再决定是否继续。不要安装、激活或改变全局设置来绕过错误。

Use a licensed, non-elevated, attended Windows session. Confirm entitlement for each study, trusted local binaries and empty templates. Run with no existing CAD or solver process. The default build and isolation rehearsal do not launch SOLIDWORKS. The optional build below copies the local Simulation interop into the private build directory. Never redistribute the build, solver databases or machine logs. There is a known risk of access violations and timeouts on shutdown. Inspect every result before any subsequent operation. No automatic retry.

~~~powershell
# Set $interop to the local sldworks interop. Its cosworks sibling must match.
# $bin, $dry, $probe and $solve must be fresh paths under an existing short local directory.
& ./native/swexamples/Build.ps1 -Interop $interop -Out $bin -Simulation
$tool = Join-Path $bin ExampleLab.exe
python -B examples/sw/advanced/run.py --tool $tool --out $dry
~~~

确认隔离演练返回 0、监督记录已验证计划且 Job 清空后，再按需单独运行。以下两条命令分别启动真实实例。逐条审阅，禁止批量连续执行。探测只验证建模、加载、API 与研究管理器访问，不能证明全部许可。

The following commands launch real, separate sessions. Execute individually with explicit approval after reviewing the preceding evidence. Supply the trusted SLDWORKS executable and the three local template paths. Probe success only establishes API access.

~~~powershell
$params = @('--controlled-local','--tool',$tool,'--app',$app,'--part',$part,'--assembly',$assembly,'--drawing',$drawing)
python -B examples/sw/advanced/run.py @params --axis simulation-probe --out $probe
~~~

~~~powershell
python -B examples/sw/advanced/run.py @params --axis simulation-solve --out $solve
~~~

## 判读 / Interpretation

- 受控入口核对输入、进程身份、私有桌面、文档关闭、宿主退出、事件、设置快照及产物。工作进程的 UNVERIFIED/3 需外层复核。只有外层返回 0 并保有原始 checked.json 才有严格收据。异常退出、超时、研究失败或日志事件都要保留，切勿补写收据。
- Inspect before.json, simulation-inputs.json, lab/events.jsonl, lab/worker.json, lab/supervisor.json, execute.json and after.json. Only a successful outer run with its original checked.json is strict evidence. A study marked PASS alone covers only that calculation. A failed operation remains failed even when a different study succeeded. No host shutdown guarantee.
- lab/models contains the native part. lab/analysis holds per-study JSON, field CSVs, the raw nodal stress array and solver subdirectories. Retain the directory structure. A relocated part may require its study results to be relinked. Verify the persisted study count on reopen separately from interpreting numerical results.
- 位移为 mm，静力应力为 MPa，频率为 Hz。原生固支端局部 von Mises 峰值受夹持边界和网格影响，不能与梁的根部名义弯应力直接等同。模态和屈曲的振幅只表示相对形态。线性屈曲因子乘 1000 N 得理想临界力。未计缺陷、塑性、接触和安全系数。
- Compare section stresses away from the clamped face. A local von Mises maximum is mesh sensitive. Eigenvectors have arbitrary sign and scale. This benchmark does not qualify a design for fabrication or operation.

## 离线证据复核 / Evidence replay

~~~sh
python -I -B examples/sw/simulation/audit.py SITE
python -I -B examples/sw/simulation/audit.py SITE --functional
~~~

SITE 指完整的运行目录。默认要求正常退出与原始严格收据。只有显式指定第二种模式，才允许将完整操作、关文档、请求退出之后出现的 0xC0000005 分列为功能通过与退出告警。仍需核对进程身份、时序、事件、输入、设置、Job 清空和输出。两种模式都不改写原始记录，也不补造收据。工具只复查给定记录的一致性，请单独保留可信摘要。不能以复核退出码替代原生退出码。

Pass the complete captured run directory as SITE. The default requires the original strict receipt. Functional review separately flags an isolated late 0xC0000005 after completed operations, closed documents and a verified close request. All other failures remain errors. The audit uses recorded identities, inputs, traces, model and result hashes, settings, process and event checks. It cannot authenticate an untrusted record. Keep trusted digests separately. No evidence is written or repaired.

In a 2023 SP5 test the three studies returned solver code 0, and the saved part reopened with three studies. A late access violation prevented strict session acceptance. Earlier failed attempts included a shutdown timeout. Do not assume stable shutdown or readiness for unattended use.
