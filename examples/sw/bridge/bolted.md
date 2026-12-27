# 沉孔桥板、双行程限距与证据复核

**原生整体验收失败。** 曾出现宿主异常退出和重开后的原生图纸问题，已停机。保留失败原件，禁止重试。后续布局修订仅经离线编译及合成记录检验。下面的命令只处理本地数据，不会启动 SOLIDWORKS。编译和合成记录不能证明原生重建、实体装配、图纸可读性或安全。

~~~powershell
python -B -m unittest tests.test_bridge_native tests.test_bridge_bolted
python -B examples/sw/bridge/plan.py examples/sw/bridge/bolted
python -B examples/sw/bridge/plan.py examples/sw/bridge/short
python -B examples/sw/bridge/package.py examples/sw/bridge/bolted bench-index.json
~~~

[示例](bolted/bridge.json) 和[行程过短反例](short/bridge.json) 只有空载行程不同。计划的退出码为 3，状态 UNVERIFIED。反例返回 2。最后一条命令在新文件中生成数据清单，另存并独立审核其 SHA-256。目录只能含普通文件 bridge.json，使用规范本地路径。可用 Python 的 runpy.run_path 加载 [plan.py](plan.py)，调用 planning(Path) 或 inspect(Path, pin)，传入绝对路径。

## 从输入核算实际约束

- 采用 [schema 1](README.md) 的 mm、Z 向上、钢密度 7850 kg/m³ 及相同的基础字段。schema 2 增加 home_mm，表示压头工作端上止点相对支座底面的高度。bolt_y_mm 表示各排孔距 Y 原点的绝对值。X 孔位在左右支座中心。长宽、初始厚度、改后厚度、工件尺寸、导向套间隙与空载行程都必须从同一输入读取。
- 四个 Ø6.6 通孔，正面 Ø11 沉孔深 6.5。M6×25 用 Ø6 光杆和 Ø10 × 6 头简化。支座用 Ø6 螺纹包络深 16，下接 Ø5 底孔至深 20。实际螺牙、头部工具槽、预紧、扭矩和强度待核。设计示例限制啮合长度为 8 至 14 mm、底孔余厚至少 3 mm，孔边和导柱也须留出间隙。它们仅是本例设计约束。
- [预检](package.py) 和 [独立几何复算](bolted.py) 分别核初版和改厚方案。计划的 axial_mm 各项为局部坐标下的 X、Y、直径、最小 Z、最大 Z。按分段净体积和一阶矩复核质量、重心与孔深。初版总质量是完整构想的估算。原生作业只保留初版桥板、图和 PDF，完整装配只为改后版生成。
- 例中上止点 104 mm。板厚 18 改 21 mm，初触点 74 改 77 mm。带件允许行程 30 改 27 mm。空载行程固定 32 mm，止于 72 mm。反例 23 mm 止于 81 mm，够不到工件。下止点绝不允许刚体压入工件。无负载试验数据。
- Bed 内固定负 X 支座，其余七个实例按 17 个配合约束。每个紧固件用通孔同心、沉孔底面重合，装紧状态理想锁转。总装用固定的刚性 Bed，压头只留轴向行程。Press 有工件，四个跨级配合。PressDry 不装工件，只有导向和限距。不是切换到无约束状态。单独重开 Bed 时检查八件，再按父子实例、编号、配置、位姿和本级固定关系复核总装中的 11 或 10 件。此处加强引用验证，未执行换件。
- 采用可编辑通孔、基于上表面的盲切、方程 MR_Gauge 与原图刷新。检查原有厚度尺寸身份和 ±0.05 mm 公差，公差文字移到尺寸界线外。新增两组孔径与两组中心距关联尺寸，沉孔深度和中心对称要求为注记。总装剖视 B-B 通过压头，另设 C-C 通过螺钉。按关联零件找压头气泡，检查引线读数是否落在导套前露出的区域。核六行十件明细。原生显示、剖面及 PDF 仍须逐张审图。尚未闭合所有位置公差、工艺和检验条件，禁止据此加工。

## 分项复核与图纸修订

复审的 component_checks 按 model、assembly、motion、drawings 给出 status、counts 和 issues。CONSISTENT 表示在同一份绑定证据中重算相符。装配引用缺失时，运动保留 UNVERIFIED。图纸失败仍可单看零件、装配和运动数据。原生签据需要所有分项、重建、监督记录、事件与退出均通过严格检查。任何分项的一致性均不能覆盖整体验收失败。

剖面读回必须包含四个 XYZ 端点，共 12 个有限数。B-B 过中心，C-C 过正 X 螺钉列，方向和视图比例也须吻合。侧视气泡逐级匹配完整 BOM 实例名，剖面气泡核对同一实例和 Press-1 根。螺钉须位于该剖切列，压头指引线须位于露出的工作端。基准 A 的关联边应在 Z=0，平行度和粗糙度的关联边应在改厚后的上表面，均核对两端坐标及悬空状态。

现有 A3 模板下，孔距尺寸线移到外轮廓右侧 8 mm，基准标签向侧视图靠拢。C-C 剖面向左移，让出右下题栏。压头气泡在最终重建时保留关联并锁定注记位置。以保存、重开后的实读点列为准，不能根据移动成功的返回值验收。先前实录中的孔距线与 A 重叠、C-C 越入题栏、压头引线穿过导套剖面仍应被拒收。模板边界只适用于此 A3 作业。更换模板、字体或视图布局须重新审图。

## 受控采集和只读复审

仅当原生验证另有授权并满足[专属宿主条件](../../../native/README.md)时，沿用[受控示例](../advanced/README.md)的隔离桌面、新进程、互斥、Job、独立副本、非 CAD 演练及单次执行方式。向该执行器追加与 schema 1 相同的参数 --axis bridge-issue --change-set INPUT_DIR --manifest INDEX --expect-sha256 PIN。超时、异常或结果不明立即停下，保留整个 RUN 目录，禁止自动重发。

每个目录要求六种零件、三个装配、两张原生图及对应 PDF，共 13 件。按原位、原位空载、异目录、异目录空载核对。Bed 每次开卷和再次强制重建均重取每条配合的两侧面。总装另在上下止点松手和重建后重查。将面映回对应零件、重解首次持久引用，再比较实测几何与实例。预期共 368 次配合面检查、144 帧程序拖动、12 次静态干涉检查。前 12 次步进必须收到肯定应答，0.2、1、3 mm 过推请求则须被拒且位姿不漂移。程序拖动未覆盖真人手拖、连续全程干涉和异机验证。

~~~powershell
python -B examples/sw/bridge/plan.py RUN --session --expect-sha256 CAPTURE_PIN
~~~

CAPTURE_PIN 为独立保存的 RUN/bridge-capture.json 文件摘要，区别于输入清单摘要。外层执行器保存已有监督器、工作进程、事件、输入、结果、设置和模块快照等文件的摘要，以及缺失和不可读项。操作异常时尽可能另存 lab/bridge-incomplete.json，退出观察后另存 lab/bridge-exit.json，分别绑定当时的事件前缀。超时另记 bridge-timeout.json。进程被终止或磁盘故障时可能缺少这些文件。失败复核返回 1，缺失、损坏或不匹配的输入也可能返回 2。旧会话没有外层清单时，可固定 lab/results.json，若该文件也缺失则固定 lab/events.jsonl，仅用于保留失败。完整一致的复核仍返回 3。分别查看 record_status、host_status、warnings 和 findings。独立检查原件及警告，不用一致性复核代替实机签收。

# Counterbored bridge and supervised readback

The commands above run offline. Native acceptance failed. Preserve all incidents, including a nonzero host exit and displaced annotations after reopening. The host is stopped. Do not retry. The revised layout has only been compiled and tested with offline fixtures. A plan or consistent record returns 3 (UNVERIFIED). The short-stroke input returns 2. Independent checks belong to a separate review. The package command creates a fresh input index. Keep its SHA-256 separately. For Python access, load [plan.py](plan.py) with runpy.run_path and call planning(Path) or inspect(Path, pin) with a canonical absolute path.

Schema 2 keeps the millimetre units, upward Z and assumed 7850 kg/m³ steel density of [schema 1](README.md). home_mm is the upper position of the working end above the feet. bolt_y_mm locates the two symmetric rows. Columns fall on the support centres. Four Ø6.6 through holes have Ø11 counterbores 6.5 deep. Model each M6×25 fastener with a Ø6 shank and Ø10 × 6 head. Each support has a smooth Ø6 thread envelope to 16 over a Ø5 pilot to 20. The example checks engagement of 8 to 14 and at least 3 of pilot floor. Threads, sockets, preload, torque and capacity require separate work.

[The example](bolted/bridge.json) revises the plate from 18 to 21. The upper position stays at 104. First contact moves from 74 to 77, so loaded travel changes from 30 to 27. Empty travel remains 32. The [negative example](short/bridge.json) stops at 81, before contact. The plan computes masses, first moments and local cylinder records as X, Y, diameter, low Z and high Z. Initial assembly mass is an estimate. Only the initial plate, drawing and PDF are archived before editing the gauge equation. Both complete assemblies use the revised plate.

Bed fixes only the left support and constrains eight members with 17 mates. Each seated bolt uses a concentric mate with idealised spin restraint and a coincident seat. In Press, four mates cross the rigid Bed boundary. PressDry has no ring and uses the two slide mates. This arrangement tests the full empty stroke without pushing a rigid ram into a workpiece. Reopen the bed separately, then bind each direct member to its nested occurrence by ID, name, configuration and pose. Compare grounding in the appropriate scope. The job verifies references without replacing parts.

The linked drawing keeps its thickness dimension, moves the ±0.05 text beyond the witness lines and adds attached hole diameters and pitches. Pocket depth and pattern symmetry are notes. Inspect the axial section B-B, fastener section C-C, ram leader and six BOM rows covering ten instances. Identify the ram by its part reference even if its item number changes. Review each rendered PDF. These checks do not qualify a drawing for manufacture.

The session review reports model, assembly, motion and drawings separately under component_checks. Each entry includes status, counts and issues. CONSISTENT means that the corresponding observations agree within a single evidence set. Motion remains UNVERIFIED if assembly identities cannot be validated. A drawing or host failure still blocks the entire receipt.

The section lines require four XYZ points, checked at the correct parent scale. B-B cuts the centre and C-C cuts the positive X fastener column. Match complete BOM occurrence paths, including the Press-1 wrapper on section balloons. Check both endpoints of the datum edge at Z=0 and both ends of the parallelism and finish edges on the current upper face. For this A3 template the revised pitch line clears the outline by 8 mm and the C-C view moves left of the title block. The ram balloon stays linked and its note position is locked. Read the actual leader points from both reopened drawings. A successful positioning call cannot establish their final location. Previous clashes with datum A, the title block and the sleeve section remain failures. Review rendered output after any template, font or view change.

Only a separately authorised, [isolated host](../../../native/README.md) may use the [controlled runner](../advanced/README.md). Append the same bridge-issue arguments as for schema 1. Stop after an incident, timeout or ambiguous result. Preserve the whole run. Each original and relocated folder requires 13 files. The expected observations include 368 mate face checks using part-local persistent references, 144 API drag frames and 12 static interference checks. Each direction requires 12 accepted increments, three rejected overpushes at 0.2, 1 and 3 mm, release and rebuild. Human dragging, another machine, continuous clearance, load and safety remain unverified.

For the last command above, use a separately trusted SHA-256 of RUN/bridge-capture.json. This manifest binds available supervisor and worker files, input, event stream, observations and environment records. Missing or unreadable evidence remains visible. The operation failure and exit snapshots bind the event prefix at each stage. An interrupted capture can lack either snapshot. Inspect record_status, host_status, warnings and findings separately. A failed review returns 1. Invalid inputs may return 2. For a historical failure lacking the capture manifest, pin lab/results.json, or lab/events.jsonl if the result is absent. These historical records cannot qualify for acceptance.
