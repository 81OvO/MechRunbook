# 从普通装配到隔离副本

插件在专用会话中制作副本，装配使用 SOLIDWORKS 原生配合。升级到 0.15.0 后，请先对实际输入重新执行 `inspect`，再按新面键生成并审核 `batch` 或 `edit` 请求。活动文档的临时选面使用本次 `query` 取得的令牌和面键。

**现场证据有明确边界。** 早期受控试验曾完成查询、选面、配合变更和换件后的静态重开，也有未加载本插件的独立进程完成程序驱动的原生拖动、保存和重开。两类试验都出现过间歇性退出异常。历史观测不能证明人工鼠标操作或任意装配的联动。0.15.0 仅复核了离线构建、通信、缓存和副本规则，未进行本版 SOLIDWORKS 现场验收，未核实 2024 SP4。

[编译、部署条件与通信](../../../native/addin/IPC.md) · [文档和选面](../../../native/addin/CAD.md) · [副本操作](../../../native/addin/COPY.md) · [配对请求生成器](pairs.py)

## 先做无 CAD 检查

在源码根目录使用 Windows x64、.NET Framework 4.x 和 Python 3.12。使用全新的输出目录。

~~~powershell
python -B -m mechrunbook sw tools
python -B -m unittest discover -s tests -p test_live_ipc.py -v
python -B -m unittest discover -s tests -p test_paired_review.py -v
.\native\addin\CadCheck.ps1 -Out .\work\contract-check
.\native\addin\offline\RebindTest.ps1 -Out .\work\rebind-check
.\native\addin\offline\Offline.ps1 -Out .\work\drain-check
~~~

第一组测试用独立进程收发真实命名管道消息。第二组只比较合成回执。后三条依次检查实例面键、重建调度和副本提交，换件时的文档归属与只读判据，以及默认关闭的终结器诊断。诊断测试使用本地短路径，在新输出目录下给合成日志设置当前用户独占权限。编译正式插件时指定目标安装的接口库，按[编译说明](../../../native/addin/IPC.md)运行。上述测试不安装或注册插件。

## 选择正确的请求

| 任务 | `op` | 会话与输入 | 复核要点 |
| --- | --- | --- | --- |
| 查活动零件或装配 | `query` | 已有专用会话，激活一个已保存的文档，`body` 为 `{}` | 检查配置、实例、特征、配合错误和几何目录。留存本次 `token` |
| 检查选面 | `select` | 当前快照的令牌和按顺序排列的实例面键 | 临时选中并逐面核对后清空。模型改变时重新查询 |
| 识别普通装配 | `inspect` | 专用会话内无打开文档。提交入口文件、全套文件摘要和新输出目录 | 对照副本中真实的实例和零件、配合名、几何和固定状态。原件保持只读 |
| 多项新增配合 | `batch` | 采用副本识别的键，提供有序的 add 动作与重建间隔 | 逐项读回实体、类型、方向与锁转状态，复核保存和迁移重开 |
| 局部修订 | `edit` | 显式列出删除、换件和新增动作。换件前须移除相关配合 | 核对替换范围、保留项、重建后及重开的约束和位姿 |

当前支持范围以[副本说明](../../../native/addin/COPY.md)为准。使用已知来源、平级、完整解析的装配和本地零件。避免多配置、子装配、虚拟件和外部依赖。增量写入限于已支持的面配合。不得用装配名称相似、面序号相同或独立零件的面键代替实例匹配。

实际查询或修改需要另行批准的独占空会话、受信任的构建与独立监控。先看 [IPC 说明](../../../native/addin/IPC.md)。调用时传入私有会话文件和经复核的原请求字节摘要。发现超时、管道中断、未知文档或清理异常，停止提交并核查现场与日志。保留失败回执、临时目录和源件。严禁自动重试。

## 同负载计时对照

比较目标是同一会话内的进程内执行与跨进程 COM 调用。两路使用相同的 C# 副本代码。对照程序需要该会话的独占使用权。普通对照程序与私有桌面专用程序需要[不同的部署条件](../../../native/addin/IPC.md)。旧外部宿主的启动和退出流程单独计时。

**准备。** 从一份已核对的 `inspect`、`batch` 或 `edit` 请求出发。离线生成两对独立的请求，每个请求只改变 `body.out`。将 `$request` 设为请求路径。脚本不会连接会话，也不替你批准各份请求。

~~~powershell
python -B examples/sw/live/pairs.py $request --pairs 2 --out work/trials
~~~

**执行条件。** 仅在获准实测后使用下面的示例。按 `work/trials/plan.json` 的顺序提交，首组先插件、后外部，第二组反过来。两次之间保持空文档、同一进程、同一接口版本、同一超时和相同监控条件。记录机器、版本、缓存预热和后台负载。每次运行前核对对应的输入、输出位置及摘要。不得将插件结果作为外部路径的下一份输入。

下面是第一对请求的调用形式。将 `$session`、`$trustedExe` 设为专属会话文件、受信任的外部对照程序。两个摘要变量分别取复核后的值。用新目录运行，已有回执应保留。后续各对使用各自路径和摘要。

~~~powershell
$t = 'work/trials'
$reply = python -B -m mechrunbook sw live "$t/01-addin.json" --session $session --controlled-local --sha256 $addinDigest --timeout-ms 60000
$code = $LASTEXITCODE
$reply | Out-File "$t/01-addin.reply.json" -Encoding utf8 -NoClobber
if ($code -ne 0) { throw 'Inspect the failed run before continuing' }
$reply = python -B -m mechrunbook sw live "$t/01-external.json" --session $session --controlled-local --sha256 $externalDigest --external $trustedExe --timeout-ms 60000
$code = $LASTEXITCODE
$reply | Out-File "$t/01-external.reply.json" -Encoding utf8 -NoClobber
if ($code -ne 0) { throw 'Inspect the failed run before continuing' }
~~~

**比较。** 在同一目录下运行离线工具。每个 `--pair` 固定先写插件请求与回执，再写外部请求与回执。可指定 1 到 32 对。也可将每组四个路径按相同顺序放入列表，调用 `mechrunbook.sw.compare_live(pairs)`。

~~~powershell
python -B -m mechrunbook sw live-compare --pair "$t/01-addin.json" "$t/01-addin.reply.json" "$t/01-external.json" "$t/01-external.reply.json" --pair "$t/02-addin.json" "$t/02-addin.reply.json" "$t/02-external.json" "$t/02-external.reply.json"
~~~

请求按原始字节摘要绑定，比较时仅排除新的输出路径。复核会话进程及创建时间、操作顺序、输出清单、实例位姿、特征、几何、配合、重建和打开次数。重新保存后的装配二进制可有不同摘要。位姿和几何采用精确比较，数值末位变化也可能阻止对照。两边完成不同工作、重用请求或输出、出现失败或结果不一致时，返回 `ERROR/2`。

| 字段 | 解释 |
| --- | --- |
| `controller_ms` | 单次控制器发起子进程到收取回执的时间，包含管道、排队和传输 |
| `operation_ms` | 执行端的副本作业总耗时，含文件处理和读回 |
| `stages_ms`、`calls`、`rebuilds` | 阶段计时、已埋点的关键接口调用次数、显式强制重建次数。SOLIDWORKS 内部自动求解次数不可见 |
| `median_paired_external_minus_addin_ms` | 先逐对计算外部减插件的毫秒差，再取中位数。保留负值和每次原始读数 |

正常比较仍为 `UNVERIFIED/3`。离线核对无法认证回执来源或证明实机提速。须保留独立监控与原始回执。普通客户端验收还需关闭制作会话，完整迁移，使用未安装插件的客户端重新打开并双向手拖，复核各级联动、限位、松手、重建及非零位保存重开。独立报告干涉、失效配合和退出情况。
