# SOLIDWORKS 原生适配器

0.15.0 更新了[进程内 Add-in 与外部对照](../examples/sw/live/README.md)的事件订阅、队列唤醒、跨副本面定位和换件后文档核对。旧副本面键须重新执行 `inspect` 取得。用 [addin/Build.ps1](addin/Build.ps1) 单独构建。省略 `-Interop` 只编译无 CAD 依赖的通信测试程序。普通构建不带私有桌面控制器，旧宿主也不会自动加载插件。下文五路构建和外部执行规则保留。

**验收范围**　早期受控试验曾完成查询和选面、原生配合变更及换件后的保存重开，也曾在未加载本插件的独立进程验证程序驱动的原生拖动。宿主间歇出现退出异常，个别退出码为零的测试仍有系统故障事件。0.15.0 的复核限于离线构建与测试，未确认人工鼠标拖动、跨机器迁移、2024 SP4 或稳定退出。详见[部署条件和诊断边界](addin/IPC.md)。

创建活动装配或修改受管装配副本，请读 [装配宿主](mates/README.md)。下文的 SwLab 继续处理旧版单件和既有装配作业。两者都需要独占会话和单独授权。0.7.0 四杆首次拖动超差。后续试验完成双向整圈、另存和重开续拖，关闭时堆损坏，整体 ERROR/2。现场已停测，0.8.0 未实机验证。

曲柄滑块和上支四连杆使用[闭环装配模板](linkage/README.md)，配合意图和单点姿态均可通过[独立命令](../examples/sw/linkage/README.md)取得。闭环组件为单独编译的库，尚未实机验证。

固定轴传动使用[可动装配计划与手拖校核](../examples/sw/motion/README.md)。配合模板位于 `native/motion`，单独构建，在有授权的新建独占装配上才能绑定真实几何。普通的参数驱动作业不能用作手拖验收。

Agent 可以根据当前问题单独选择 `sw validate`、`sw isolation-test`、`sw audit` 或 `sw execute`。前三项都不会启动 CAD。只有最后一项允许原生执行，必须显式给出批准的环境、可执行文件和作业摘要。普通构建不会生成实验室启动器。原生执行的结果和适用范围需逐例查看验收证据，离线测试不能证明 CAD 建模、干涉或退出可靠性。

| 入口 | 能力 | 对外部软件的要求 |
| --- | --- | --- |
| `SwJob.exe` | 校验离线作业与文件摘要，独立复算孔板面积、体积和质心 | Windows x64 与 .NET Framework 4 系列，不加载 CAD 组件 |
| `SwWorker.dll` | 由受信任宿主传入自有空会话，在专属目录中调用 COM | 使用选定安装的 SOLIDWORKS 正式版接口库编译 |
| `SwLab.exe` | 额外构建的实验室宿主，管理进程、专用桌面与退出状态 | 优先使用专用可丢弃虚拟机，受控本机模式需单独风险授权和独立监测 |

## 在目标安装上一次检查五个构建入口

在 Windows x64 上使用 Python 3.12 及以上和 .NET Framework 4.8。从项目根目录运行。第一条仅查看候选，按输出中的 app 选择本地受信任的程序完整路径。

~~~powershell
.\MechRunbook.ps1 sw probe
$exe = Read-Host 'SLDWORKS.exe full path'
$dest = Join-Path ([IO.Path]::GetTempPath()) ('mr-build-' + [guid]::NewGuid().ToString('N'))
.\native\Test-SwBuild.ps1 -App $exe -Out $dest
~~~

[检查脚本](Test-SwBuild.ps1)读取所选程序及同目录下的接口库，逐项编译单件、隔离宿主、装配、传动和连杆组件。运行离线校验器、四杆模拟、[两级齿轮与偏心盘校验](../examples/sw/mates/cam_train/README.md)、[径向凸轮与交错轴校验](../examples/sw/mates/radial_train/build.py)、[交错轴双凸轮](../examples/sw/mates/radial_train/README.md)和[双齿条组合与模拟](../examples/sw/mates/transmission/README.md)。检查结果写入新目录中的 offline-build.json。脚本不会启动或连接 CAD。若只有接口库，可按下文单独构建，或使用 [Test-SwCompatibility.ps1](Test-SwCompatibility.ps1) 的 -Out 参数验证模拟身份数据。

推荐 2023 SP5 和 2024 SP4。其他正式版本也可尝试。上述配套检查要求 EXE 和接口库的年版与 SP 对应，完整四段版本不同时给出警告。运行宿主时还要核对进程路径、完整文件版本、会话报告的前三段修订号及专属进程身份。厂商全名、程序集名与公钥令牌属于元数据，不能证明文件签名或来源。即使编译成功，也要另行验证客户端行为、许可、模板、配合、跨目录重开和退出。

## 可直接复跑的离线命令

从含 `native` 目录的项目根目录执行。三个构建目录都要全新。后两个用到的 `$interop` 指向已授权安装目录内 `api\redist\SolidWorks.Interop.sldworks.dll` 的完整路径。仅需校验时执行第一段即可。

~~~powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ('mr-' + [guid]::NewGuid().ToString('N'))
python -B -m mechrunbook sw part examples/sw/plate.json --out "$work\plate"
.\native\Build.ps1 -ValidatorOnly -Out "$work\check"
python -B -m mechrunbook sw validate "$work\plate\job.json" --validator "$work\check\SwJob.exe"
& "$work\check\SwJob.exe" --self-test
~~~

~~~powershell
.\native\Build.ps1 -Interop $interop -Out "$work\sdk"
.\native\BuildLab.ps1 -Interop $interop -Out "$work\lab"
& "$work\lab\SwLab.exe" --help
python -B -m mechrunbook sw isolation-test --lab "$work\lab\SwLab.exe" --out "$work\isolation"
~~~

`Build.ps1` 调用 Framework64 的 csc，将编译警告视为错误，并运行 7 个正例和 20 个拒绝例。`BuildLab.ps1` 只编译。接口类型由编译器按需嵌入。发布或分发前应复核相应许可，源码包不带运行库或厂商文件。

请只传入自己从已审查源码构建的受信任程序。文件名检查不能辨认同名程序的来源。Python 不搜索 PATH、不使用 shell，外部程序路径不能由作业 JSON 指定。隔离测试仅创建当前启动器自身的测试进程，测量新私有桌面、Windows Job 归属与继承、正常清空和有意清理仍在等待的测试进程。它不检查 CAD 许可证、窗口、事件或加载项。单次测试在全新目录生成 `ready.txt` 和 `isolation.json`。

### 作业契约

传入 Python 工具生成的 `job.json`。编码为 UTF-8，最大 1 MiB。文件名及字段名大小写严格匹配。校验器检查 schema 1、精确字段、重复字段、数值类型、几何和驱动范围。装配作业的 `model` 子目录必须只含清单内的平级文件，首条为唯一装配，其他为零件。最多 1024 份文件，非空，合计不超过 1 GiB。逐份核对小写 SHA-256。路径须为本机固定磁盘，文件和上级目录不可经过重解析点。请在专有、无人并发改写的目录操作。

- `--validate` 成功以退出码 0 返回 `VALIDATED`，含 `job_sha256` 和 `cad_verified=false`。无驱动的装配统计一个工位，零件工位数为零。输入或文件错误以 2 返回 `ERROR`。每次只输出一个 JSON。
- 校验范围不含 CAD 文件语义、草图可解性、引用是否真的完备或 DXF 内容。合成装配示例是字节清单测试夹具，不能用于原生打开。摘要只能检测改动。信任边界来自受控输入和复核记录。
- `--validate` 无启动功能。不要把验证回显的摘要自动传给实验室宿主作为批准凭证。

## 实验室接口与隔离条件

优先在经审查的**专用、可丢弃的 Windows 虚拟机**内使用独立用户配置、经过授权的干净安装及可信模型。应排除个人文档、共享目录、外部模型搜索路径及其他操作者，先完成基线快照和环境审查。宿主通过 WMI 检查若干常见虚拟机标识，不能证明设备已经隔离。私有桌面和 Job 也无法隔离注册表、加载项、系统错误报告或许可证服务。两种环境互斥，均无默认值。主进程和私有工作进程分别检查环境参数。`--isolated-vm` 要求 WMI 检查通过。只有在用户明确批准本机风险、已确认本机独占且外部核验工具就绪时，才可显式选 `--controlled-local`。本机模式省略虚拟机识别，仍要求私有桌面、受控 Job、既有会话排除、身份核对与批准的摘要。环境标记只记录操作者声明，无法代替实际隔离、授权或监测。风险包括加载项或设置漂移、外部引用和退出故障，有异常立即停止，禁止以本机模式自动回退。

~~~text
python -B -m mechrunbook sw execute <JOB_JSON> --lab <SWLAB_EXE> (--isolated-vm | --controlled-local) --sha256 <REVIEWED_HASH> --app <SLDWORKS_EXE> --out <NEW_DIR> [--template <BLANK_PRTDOT>]
SwLab.exe (--isolated-vm | --controlled-local) --job <JOB_JSON> --sha256 <REVIEWED_HASH> --app <SLDWORKS_EXE> --out <NEW_DIR> [--template <BLANK_PRTDOT>]
~~~

直接调用 SwLab.exe 时参数顺序固定，文件和目录均为规范绝对路径。Python 命令接受相对路径并负责规范化。应用路径须指向核准的正式版程序。推荐 2023 SP5 和 2024 SP4，可尝试其他正式版。请使用同一安装的接口库编译，宿主检查程序路径、厂商、实际版本与运行会话的一致性。使用短输出路径，留出子目录及模型文件名长度。零件必须指定首参考平面为 XY、正向拉伸为 +Z 的空白模板。装配禁止指定模板。二进制模型和模板需至少 512 字节。占位文件粗筛接受经典 OLE 头 `D0-CF-11-E0-A1-B1-1A-E1`，也接受第 5 至第 8 字节为 `00-00-00-04` 的候选文件。后一种形式来自早期模板样本观察。这项粗筛可能误收或误拒，无法证明文件来源、模型有效性、具体格式或内容安全。

宿主拒绝已有同名 SW 进程。外层创建独立 Windows Job 和随机私有桌面，先以挂起状态建立工作进程，确认归属再恢复。工作进程在自己的桌面以 `/r /b /ForceSoftwareOGL` 创建新 SW 进程，核对 Job、保留句柄、PID、注册运行对象与窗口。只允许专有空会话。启动等待最多 90 秒，工作进程总时限 300 秒，正常关闭等待 30 秒，另给 Job 8 秒清空。异常或超时只清理本次 Job 中的进程，保留已写出的证据，禁止自动重试。不得以普通桌面、通用活动对象或手填 PID 替代。

| 退出码 | 结果 | 含义 |
| ---: | --- | --- |
| 0 | OK 或 PASS | 帮助或隔离自测完成。实际执行不返回 0 |
| 1 | INTERFERENCE | 取得干涉结果，至少一项命中，仍要复核退出后状态 |
| 2 | ERROR | 配置、调用或收尾异常，不能作工程结论 |
| 3 | UNVERIFIED | 组件执行完，进程退出码为零且 Job 已清空，事件和设置仍待独立核验 |

宿主写入 `worker.json`、`lab.json` 与子目录 `results`。错误时检查标准输出、`worker-error.json` 及已生成文件。任一证据缺失、日志异常、设置漂移或退出后故障均不能判整批通过。API 在判定干涉前会记录计算到的工位，后续错误优先返回 2。

## 脱机复核一份执行证据

`sw audit` 可以在另一台机器上单独运行。请保留完整的输入目录、由宿主创建的实验目录以及独立记录。正常完成时，实验目录仅含 `lab.json`、`worker.json` 和 `results` 子目录。监测日志和复核文件放在实验目录之外。正常结果中的 `worker.json` 记录 `sw_pid`、`sw_start`、`sw_exit` 和 `environment`，供独立核对进程、时间窗口和环境。初次复核取得整套证据的摘要后，可附加独立复核结果。

~~~powershell
python -B -m mechrunbook sw audit $job --results $labDir
python -B -m mechrunbook sw audit $job --results $labDir --review $reviewFile
~~~

审计会依据原作业推导应有文件、工位数与记录顺序，复查工作副本哈希、打开警告、孔板体积及质心、实例身份、刚体变换、回位、驱动值、干涉明细与宿主退出状态。结果中的 `hits` 仅在干涉作业时有数值。审计不会再次打开模型，也无法证明记录来源真实。对同一目录的任意额外文件、缺项、错误标志或记录矛盾都按 ERROR 处理。单条 JSON 证据上限为 16 MiB。驱动审计可比较姿态与工位读数，原始方程与回位读数的比对由组件在执行时完成。

复核 JSON 必须精确包含以下字段。两个摘要取自同一版本的审计结果，分别绑定作业和整套证据。示例中的占位文本要替换为实际值。

~~~json
{
  "schema": 1,
  "job_sha256": "<job_sha256>",
  "evidence_sha256": "<evidence_sha256>",
  "reviewer": "<独立复核人或工具>",
  "events": "CLEAN",
  "settings": "UNCHANGED"
}
~~~

复核人应检查完整观察窗口、应用程序错误及系统弹窗、进程退出与残留、加载项和相关设置前后快照。事件异常填 `ERROR`，设置改变填 `CHANGED`。资料不足时不要签发复核文件。审计不会验证填写人的身份，也不会读取系统事件。存在干涉返回 INTERFERENCE 和退出码 1，独立复核异常返回 FAIL 和退出码 1，输入或证据矛盾返回 ERROR 和退出码 2。其余情形均保留 UNVERIFIED 和退出码 3，即使复核人填报正常也不授予工程放行。`cad_started=false` 和 `native_status=NOT_RUN` 表示本次离线审计没有启动 CAD。

### 失败后的离线审计

出现异常时停止后续执行，只运行 `sw audit` 读取留存证据。沿用相同的作业路径和 `--results` 根目录。工作进程尽可能留下 `worker-error.json`，外层宿主尽可能留下 `lab-error.json`。工作进程记录阶段 `stage`、异常类型和消息、HRESULT、观察时间、SW 的 PID 和启停时间、带符号退出码及十六进制形式、关闭消息是否已发送、是否超时和组件完成状态。宿主单独记录其观察到的工作进程身份、时间和退出码。未观察到的值保持 null，尤其不能用宿主返回的 2 代填 SW 退出码。工作进程被强制终止、启动失败或记录写入失败时，可能缺少部分或全部进程证据。

退出异常仍返回 `ERROR` 和退出码 2。即使有独立复核报告也不更改这一判定。若 `results/result.json` 和相应文件齐备，审计照常按原作业和文件摘要核对组件。此时 `component_complete=true` 仅说明组件证据齐全，`part_evidence` 内含 `saved`、`opened`、`created`、`reopened` 四组记录。若缺少组件完成回执，不能判定组件完成。旧版 `abnormal SW shutdown` 合并了超时和非零退出两种情况，离线审计保留 `shutdown=FAILED`，具体退出码、时间和超时标记无法从该消息还原。旧错误回执不含作业摘要，关联依据限于同目录的组件记录，来源仍需独立核实。

### 自有宿主

`MechRunbook.Native.SwWorker.Execute(ISldWorks owned, Process exclusive, Action assertIsolation, string jobPath, string approvedSha256, string templatePath, string freshOutput)` 在当前 x64 STA 线程执行，返回 JSON 字符串，异常向上抛出。传入的宿主必须自行完成同等级别的隔离、所有权与退出检查。回调需要在每次调用时核对真实进程、句柄、桌面、窗口及独占性，任何不一致立即抛出。组件不会查找会话或退出应用。输入作业须位于可信独占目录，输出须全新且在作业树以外。

## 操作范围

- `part` 按左下角原点、毫米坐标和指定孔径创建矩形草图与一项拉伸特征。参数来自作业文件。修改尺寸时重新生成，未提供原生尺寸表联动。保存前和只读重开后分别核对单实体、六向极值、圆柱面、体积、质心和特征状态。尺寸和质心容差 0.0001 mm，孔轴心与孔半径容差 0.00001 mm，相对体积容差 10⁻⁶。核对重开前后文件摘要。这些检测无法证明制造公差或草图完全定义。
- 装配操作先从清单制作第二份独占副本。检查本机依赖解析、只读打开、强制重建、实例文件路径、唯一名称、配置、约束状态、刚体变换及文件摘要。仅读取单层、完整解析、单实体零件装配，拒绝轻量、压缩、虚拟、封套或子装配。仅接受欠约束和完全约束两种状态，报告保留原码。欠约束能支持运动，也须工程师核对。打开仅允许只读和需重建警告 2 与 32，另外检查实际只读状态。保存要求无警告、无错误。
- `inspect` 与 `rebuild` 都在强制重建后读取快照。平移为 mm，旋转为 `IMathTransform.ArrayData` 的前九个分量。记录至 `sample-0000.json`。不保存装配。
- `drive` 按请求顺序设置**无量纲纯数值**全局变量，不允许表达式、外部链接、禁用方程和带单位的右端。标签 deg、mm 或 scalar 表示该模型的既有数值约定，不做二次单位转换。每站读回变量、校验方程状态、强制重建并记录实际变换。按[官方 Status 说明](https://help.solidworks.com/2023/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IEquationMgr~Status.html)，读取 Value[k] 后成功状态应为 k。回位时恢复原式并比较初始与返回位姿，平移分量差限 0.00001 mm，旋转分量差限 10⁻⁶。自由转动实例也执行严格比较。若回位不一致，应人工审查原因。
- `interference` 可使用同一驱动参数，也可仅测当前工位。计入隐藏体及被忽略的干涉，不把纯重合当作体积交叠。记录成员、疑似标志、忽略标志及 mm³ 体积，任何命中均拦截。明细数与 API 计数必须相同。选项在 finally 内恢复并读回。计数为零时数组为空或 null 的实际语义仍待实机验证。未调用干涉检查的工位写 `hits:null`。所有工位均为离散证据，不能证明连续全程无碰撞。

实测覆盖范围应分别确认零件保存和重开、只读引用、可回位的多工位驱动、无干涉样例、已知干涉反例、退出与事件记录，再评估更大作业。当前版本无工程放行能力。
