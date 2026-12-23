# SOLIDWORKS 本地会话与离线联调

`sw live` 发送一次请求，服务端会话、文档监视和几何缓存可在多次调用间保留。每次调用用一条新管道连接。客户端不会启动或关闭 SOLIDWORKS。正式工作必须使用专门的隔离环境，人工明确授权后才能安装、加载或调用 Add-in。以下编译和离线测试不构成现场操作验收。宿主退出、应用异常、模型交付和普通客户端操作须单独核实。

[实现入口](Addin.cs) · [调度与会话](LiveServer.cs) · [传输格式](LiveWire.cs) · [外部 COM 对照](External.cs) · [Python 控制器](../../mechrunbook/sw/live.py) · [离线测试](../../tests/test_live_ipc.py)

## 不接触 CAD 的快速检查

在 Windows x64 仓库根目录运行。使用 Python 3.12 或更新版本、Windows PowerShell 5.1 或 PowerShell 7 和本机 .NET Framework 4.x x64 编译器。下面的自动测试在临时目录编译并运行独立的 `MechLiveFixture.exe`，覆盖真实命名管道、本机鉴权、重复请求、断连、主线程调度、排队、错误和超时。此测试程序没有任何 CAD 接口引用。

```powershell
python -B -m unittest discover -s tests -p test_live_ipc.py -v
```

手动检查可用两个同用户终端。在第一个终端中执行下面的命令，等它显示 `ready`。两个输出目录均须为新目录。

```powershell
.\native\addin\Build.ps1 -Out .\build-fixture
.\build-fixture\MechLiveFixture.exe .\private-fixture
```

在第二个终端中，从同一个仓库根目录执行下面的命令。

```powershell
'{"op":"echo","body":{"instance":"Hub-2"}}' | Set-Content -Encoding ascii -Path .\echo.json
.\MechRunbook.ps1 sw live .\echo.json --session .\private-fixture\session.json --timeout-ms 3000
```

重复调用应得到相同的 PID、启动时刻和执行线程，递增的 `result.sequence`，以及不同的 `request_id`。在第一个终端按回车即结束测试服务。该服务只接受 `echo`、`stats`、`reenter`、`delay`（`body.ms` 为 0 到 10000 的整数）和 `fail`。后两项用于模拟耗时与错误，所有结果均为 `mode=fixture` 和 `native_status=NOT_RUN`。

### 两组无 CAD 专项

在本机固定磁盘的短路径运行，分别指定全新的输出目录。换件用例检查文档身份、待保存标记和几何判据。诊断用例在独立控制台进程中使用合成卸载记录和真实 CLR 终结器，覆盖并发追加、分段 UTF-8、归属变化、损坏记录和超时。它仅为本次新建的模拟日志目录设置当前用户独占权限。用于强制并发读写的 `DRAIN_OFFLINE` 钩子只由测试脚本编入测试程序。

~~~powershell
.\native\addin\offline\RebindTest.ps1 -Out .\check-rebind
.\native\addin\offline\Offline.ps1 -Out .\check-drain
~~~

## 编译真实接口

将 `$interop` 设为目标安装提供的 `api\redist\SolidWorks.Interop.sldworks.dll` 的实际路径。脚本从同一目录读取 `swpublished` 和 `swconst` 并核对版本。输出目录须不存在。

```powershell
.\native\addin\Build.ps1 -Interop $interop -Out .\build-live
```

除测试程序外，还会生成实现 `ISwAddin` 的 `MechRunbook.Addin.dll` 与专用的 `MechLiveExternal.exe`。构建时按所选互操作程序集生成事件接口实现 `Sinks.g.cs` 和回调清单 `events.json`，核对应用、装配和零件所需的回调。构建过程不启动这些产物、不注册组件。请用目标版本的互操作程序集重新构建并确保现场加载时可解析同一套已许可的程序集。源码包不分发厂商文件。

## 经单独授权后的部署条件

以下信息供隔离测试环境管理员准备未来的实测。离线测试无需进行这些操作。

1. 使用专用测试账号、隔离虚拟机或独立受控本地测试机，并由独立监控记录进程和异常。不要使用有用户工作文档、其他 SOLIDWORKS 实例、后台自动化、未受信任的同账号进程或共享可写目录的环境。
2. 管理员核验构建和依赖后，可按 x64 .NET Framework COM 组件方式部署。将 DLL 固定在受保护位置，使用匹配的 x64 RegAsm 注册程序集并指定代码基路径。SOLIDWORKS 的 x64 `HKLM\SOFTWARE\SolidWorks\Addins\{0C9E68E3-D45F-43F3-881E-17B2273D87B7}` 对应 `MechRunbook.Live`。使用默认 DWORD 0、字符串 Title 和 Description，保持用户启动项禁用。在测试进程内由管理员手工加载。清理时先空闲卸载，再撤销该专用项和对应 COM 注册。本项目不含自动安装器。
3. 仅为新建的独占测试进程设置 `MECHRUNBOOK_LIVE_MODE=controlled-local` 与 `MECHRUNBOOK_LIVE_ROOT`。后者是受信本地固定磁盘上的全新绝对目录，父目录必须已存在且可信，路径少于 200 个字符，不允许符号链接和目录联接。不要将这两项写入系统或用户永久环境。插件连接时须为宿主 STA、当前进程 PID 匹配、唯一实例、零文档。连接成功后才会生成私有的 `session.json`。
4. 查询或临时选面可在该测试会话内手工打开受控文档后进行。复制、识别、编辑和比较作业开始前必须关闭所有文档。运行期间不要人工操作、加载其他插件作业、切换或关闭文档。卸载前确认没有进行中的作业，尤其不能在原生调用超时后直接假定作业已经结束。

### 退出风险与可选诊断

**宿主退出仍有间歇异常。** 早期受控测试中，插件会话与未加载本插件的独立进程都出现过异常退出。部分进程退出码为零，但关闭应用阶段仍有故障事件。请求成功、监听器退出或进程返回零都不能替代完整验收。应核对进程身份和真实退出状态、系统事件观察窗口、作业清空、私有会话移除及受监测设置恢复。异常或证据不全时保留现场并停止。本版只做离线复核，不能确定故障根因。

常规运行请保持 `MECHRUNBOOK_DRAIN` 未设置。[终结器诊断](DrainProbe.cs)默认关闭，只有专门获准的隔离试验才可在新进程启动时临时指定 `MECHRUNBOOK_DRAIN=explicit-unload-v1`。不得写入用户或系统环境。试验还需要受信宿主的显式卸载协议和单独的私有日志目录。仅设置开关不会触发回收。

- 诊断路径 `MECHRUNBOOK_LIVE_DIAG` 应指向单独预建的 `Boot-` 加 32 个小写十六进制字符的本地目录。目录所有者和唯一完全访问主体均须为本用户，禁用权限继承并向文件、子目录传播本用户权限。会话路径采用同一父目录下的 `lab\session`。
- 插件须成功连接、停止监听、释放会话和撤销订阅。后台观察器核对 `lab\owner.json` 的 PID 与启动时刻，核对 `lab\events.jsonl` 末尾的 `unload`、`unload_return=0` 和 `preclose_settle` 记录。宿主显式卸载后须保持 6000 毫秒静置。自动退出、异常断开或缺少成功凭据都不能授权诊断。
- 仅在最初 1200 毫秒准入期，读到有界的事件日志追加或未写完的行时才等待完整记录。归属文件始终严格核对。正式复核与执行期间不重试。两轮完整回收及终结器等待均在后台发起，会影响整个进程。含准入在内的观察预算为 3000 毫秒，不能强制取消已发起的 CLR 操作。观察超时后不再发起后续步骤。
- 私有目录内的 `*-drain.jsonl` 若缺失、截断或未达到 `complete`，不可视为试验完成。`complete` 仅代表观察到两轮操作返回，不能证明退出可靠。该诊断不能作为常规退出修复。

## 请求与回执

请求是 UTF-8 文件，仅有 `op` 与对象 `body` 两个字段。以 `{"op":"query","body":{}}` 为例，它查询当前激活的文档。`select` 需要本会话当前的查询令牌与实例面键。`inspect`、`batch`、`edit` 分别用于普通已有装配的副本识别、批量添加及局部编辑。相关字段见 [CadSession.cs](CadSession.cs)、[CopyPlan.cs](CopyPlan.cs) 和 [CadContract.cs](CadContract.cs)。

生产会话的每次请求，包括只读查询，都需要 `--controlled-local` 和 `--sha256`。摘要为人工核对过的原请求文件全部字节（含 BOM 和行尾）的 64 位小写十六进制 SHA-256。不能由请求本身指定批准或切换后端。下列形式仅用于今后获准的实测。

```powershell
.\MechRunbook.ps1 sw live $request --session $session --controlled-local --sha256 $reviewedDigest --timeout-ms 60000
```

Python 入口为 `from mechrunbook.sw import live`，调用 `live(request_path, session_path, timeout_ms=60000, controlled_local=True, sha256=reviewed_digest)`。默认超时 30000 毫秒，可设 100 到 600000 毫秒。每次仅接受 1 MiB 以内的请求，消息正文为长度前缀（小端 32 位）加 UTF-8 JSON，封装后的请求上限 2 MiB，应答上限 32 MiB。

- 顶层 `mode` 区分 `addin`、`external` 和 `fixture`。`status=OK` 表示本次操作返回成功。生产会话仍标记 `native_status=UNVERIFIED`，`cad_started=false` 表示客户端没有启动 CAD。原有审计、真实退出、无插件客户端迁移重开和手拖联动需要另外验收。
- `elapsed_ms` 覆盖控制器发起子进程、IPC、排队及接收结果等时间。`queue_ms` 记录服务端解析和等待调度的时间。`result.metrics` 保留工作阶段耗时、计数与重建数。`result.steps` 保留逐项结果。不要将离线往返耗时换算成 CAD 提速。
- 审查本地的 `server.jsonl`、`controller-<request_id>.jsonl` 及调用方保存的完整 JSON。时间戳、请求 ID 与字节摘要可用于关联两个进程的事件。会话描述含随机令牌，不能外发。不要上传日志、路径、源文件、回执或模型。
- 可控副本失败后检查 `committed`、`pending` 和 `cleanup_error`。超时、管道中断或控制器异常时总体按错误处理，`outcome=unknown` 时须核对现场和输出目录。禁止直接重发。原生 COM 调用可能已经进入执行甚至完成。控制器只停止本次受监控的客户端子进程，不会强中断宿主或保证回滚。

## 调度、隔离与外部对照

服务端只开放本机同用户命名管道，显式拒绝网络身份。客户端在发送前核对进程 PID 和创建时刻，服务端检查会话描述、令牌、请求摘要、绝对单调时限及唯一 ID。最多 8 条并发管道，4 个排队任务，每个会话最多接收 65536 个独立请求。初始管道帧限时 5 秒。协议假设同账号进程和部署目录可信，不能抵御已控制相同账号的程序。

管道线程不使用 SW API。主线程通过专用消息窗口和宿主 `OnIdleNotify` 进入同一调度入口，每次至多分发一个未过期请求，拒绝非宿主线程及重入。窗口只接收一次性唤醒信号，命令仍须通过管道校验。断开前拒绝执行中操作和未归还的租约。断开时停止接收，取消未完成的管道读写，在共享的 4 秒限额内等待所有监听线程退出。超时按失败处理。每个连接结束后重新建立监听句柄。活动写入超时、文档清理失败、日志故障或外部租约异常会使会话停止受理新作业。与旧版外部宿主的启动、退出和审计流程相互独立。

默认对照控制器需与受控应用位于能看见同一 ROT 项的桌面。它不接受私有桌面参数，进程中若设置了 `MECHRUNBOOK_EXTERNAL_LAB` 也会拒绝执行。比较时向上述命令增加 `--external $trustedExe`，其中 `$trustedExe` 必须指向本次核对过的 `MechLiveExternal.exe`。它只接受三个副本操作。获取独占租约后按 PID 和进程启动时间核验会话，从 ROT 精确匹配对应实例，在独立 STA 上复用相同副本与配合代码。插件在租约期间暂停分发，直到受控外部客户端确认文档已关闭。外部客户端失联会使会话隔离。

两路分别使用独立的新输出目录，除此以外保持输入与重建策略相同。保存两份请求和两份完整回执后，用 `sw live-compare --pair ADDIN_REQUEST ADDIN_REPLY COM_REQUEST COM_REPLY` 离线比较。可重复指定 `--pair` 并轮换运行顺序。现场必须单独核实工作量、宿主退出和普通客户端操作。控制器端到端时间与模型内阶段耗时分别报告。

### 可选的独立桌面对照

若隔离宿主在单独的 Windows 桌面运行，普通控制器可能看不到目标 ROT 项。仅在宿主能提供下述归属证据时，可在新的输出目录构建附加入口。

```powershell
.\native\addin\Build.ps1 -Interop $interop -Out .\build-lab -LabExternal
```

常规产物仍在输出目录根部。额外的 `lab\MechLiveExternal.exe` 只接受经审核的副本请求。将 `--external` 指向该文件，并仅在本次外部调用的进程环境内设置 `MECHRUNBOOK_EXTERNAL_LAB` 为本轮宿主记录所在的本地绝对目录。此目录需由可信账号控制，不能使用重解析点。它须由隔离宿主预先生成以下记录，控制器不创建 CAD 进程、应用桌面或这些凭据。

| 文件 | 必要内容 |
| --- | --- |
| `owner.json` | 本轮应用的 `pid`、`started_utc_ticks`、`job` 和 `dry_run=false`。作业和私有桌面同名，名称为 `MR_` 后接 32 位小写十六进制随机串 |
| `ready.json` | `stage=ready`、`dry_run=false`、相同的 `sw_pid` 和 `session` 绝对路径 |
| `modules-loaded.json` | `phase=loaded`、相同的 `pid` 与 `started_utc_ticks`、原窗口句柄 `frame` 及其 `window_thread_id` |
| `session\session.json` | 本轮插件发布的私有会话描述，须与请求中的描述完全对应 |

[独立桌面入口](lab/External.cs)及[归属检查](lab/PrivateDesktop.cs)会在原私有桌面启动受监督的 STA 控制器，核对窗口、进程、启动时刻和作业。该控制器单独置于关闭即清理的作业中。它不能切换用户的输入桌面。若证据不符，停止本次操作，不回退到其他实例或普通入口。控制器另记 `external-*.jsonl` 阶段、异常类型和错误码，不记录令牌。该附加启动成本计入外层 `elapsed_ms`。
