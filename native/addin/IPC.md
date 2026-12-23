# SOLIDWORKS 本地会话与离线联调

`sw live` 发送一次请求，服务端会话、文档监视和几何缓存可在多次调用间保留。每次调用用一条新管道连接。客户端不会启动或关闭 SOLIDWORKS。正式工作必须使用专门的隔离环境，人工明确授权后才能安装、加载或调用 Add-in。本版本仅作离线编译与无 CAD 验证，未通过现场操作验收。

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

## 编译真实接口

将 `$interop` 设为目标安装提供的 `api\redist\SolidWorks.Interop.sldworks.dll` 的实际路径。脚本从同一目录读取 `swpublished` 和 `swconst` 并核对版本。输出目录须不存在。

```powershell
.\native\addin\Build.ps1 -Interop $interop -Out .\build-live
```

除测试程序外，还会生成实现 `ISwAddin` 的 `MechRunbook.Addin.dll` 与专用的 `MechLiveExternal.exe`。编译脚本只调用编译器，不启动这些产物、不注册组件。请用目标版本的互操作程序集重新构建并确保现场加载时可解析同一套已许可的程序集。源码包不分发厂商文件。

## 经单独授权后的部署条件

以下信息供隔离测试环境管理员准备未来的实测。离线测试无需进行这些操作。

1. 使用专用测试账号、隔离虚拟机或独立受控本地测试机，并由独立监控记录进程和异常。不要使用有用户工作文档、其他 SOLIDWORKS 实例、后台自动化、未受信任的同账号进程或共享可写目录的环境。
2. 管理员核验构建和依赖后，可按 x64 .NET Framework COM 组件方式部署。将 DLL 固定在受保护位置，使用匹配的 x64 RegAsm 注册程序集并指定代码基路径。SOLIDWORKS 的 x64 `HKLM\SOFTWARE\SolidWorks\Addins\{0C9E68E3-D45F-43F3-881E-17B2273D87B7}` 对应 `MechRunbook.Live`。使用默认 DWORD 0、字符串 Title 和 Description，保持用户启动项禁用。在测试进程内由管理员手工加载。清理时先空闲卸载，再撤销该专用项和对应 COM 注册。本项目不含自动安装器。
3. 仅为新建的独占测试进程设置 `MECHRUNBOOK_LIVE_MODE=controlled-local` 与 `MECHRUNBOOK_LIVE_ROOT`。后者是受信本地固定磁盘上的全新绝对目录，父目录必须已存在且可信，路径少于 200 个字符，不允许符号链接和目录联接。不要将这两项写入系统或用户永久环境。插件连接时须为宿主 STA、当前进程 PID 匹配、唯一实例、零文档。连接成功后才会生成私有的 `session.json`。
4. 查询或临时选面可在该测试会话内手工打开受控文档后进行。复制、识别、编辑和比较作业开始前必须关闭所有文档。运行期间不要人工操作、加载其他插件作业、切换或关闭文档。卸载前确认没有进行中的作业，尤其不能在原生调用超时后直接假定作业已经结束。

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

管道线程不使用 SW API。宿主 `OnIdleNotify` 每次至多分发一个未过期请求，拒绝非宿主线程及重入。每个连接结束后重新建立监听句柄。活动写入超时、文档清理失败、日志故障或外部租约异常会使会话停止受理新作业。与旧版外部宿主的启动、退出和审计流程相互独立。

比较时向上述命令增加 `--external $trustedExe`，其中 `$trustedExe` 必须指向本次核对过的 `MechLiveExternal.exe`。它只接受三个副本操作。获取独占租约后按 PID 和进程启动时间核验会话，从 ROT 精确匹配对应实例，在独立 STA 上复用相同副本与配合代码。插件在租约期间暂停分发，直到受控外部客户端确认文档已关闭。外部客户端失联会使会话隔离。

两路分别使用独立的新输出目录，除此以外保持输入与重建策略相同。保存两份请求和两份完整回执后，用 `sw live-compare --pair ADDIN_REQUEST ADDIN_REPLY COM_REQUEST COM_REPLY` 离线比较。可重复指定 `--pair` 并轮换运行顺序。相同工作量、相同状态下的真实耗时差异与普通客户端验收仍待实测。
