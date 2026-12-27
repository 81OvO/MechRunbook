# MechRunbook · 更新日志 / Changelog

## v0.68.0 预发行版 / Pre-release · 整机模型与改版核验 / Machine geometry and revision audit

[modelcheck](examples/modelcheck/README.md) · 跨版核对零件、装配几何、接口与改动范围。使用实际交换文件复核声明和应保留的几何关系。

Compare components, assembly geometry, interfaces and the scope of a revision. Verify declared changes and retained relationships using actual exchange files.

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## v0.67.0 预发行版 / Pre-release · 图纸与实体复核 / Drawing checks against solid geometry

[shopprints](examples/shopprints/README.md) · 从实体读取几何，对照图纸尺寸、剖面、基准与明细。变更后复核关联和图面冲突。标注要求由设计者提供。

Read geometry from solids to check dimensions, sections, datums and parts lists. Recheck references and layout after an edit. The designer supplies the requirements.

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## v0.66.0 预发行版 / Pre-release · 装配层级与配置 / Assembly hierarchy and configurations

[assemblies](examples/assemblies/README.md) · 用实例层级管理机械装配，检查配置、变更范围、材料清单与实体干涉。按同一输入重建核对。

Organize instances in an assembly hierarchy and check configuration changes, affected parts, the bill of materials and geometric clashes.

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## v0.65.0 预发行版 / Pre-release · 既有实体识别与修订 / Imported solids and revisions

[remodel](examples/remodel/README.md) · 从已有 STEP 识别可用几何引用。遇到多解先消歧，再核对改动前后的实体差异，保留原件。

Locate references on an existing STEP solid. Resolve ambiguous selections and compare the revised shape with the retained original.

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## v0.64.0 预发行版 / Pre-release · 板件展开与框架 / Sheet development and frames

[fabrication](examples/fabrication/README.md) · 从板厚、折弯和构件位置生成设计实体、展开或下料清单。对照设计假设复核长度与干涉风险。

Build the formed geometry and inspect the flat pattern or frame cut list. Review cut lengths and interference risks under the stated assumptions.

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## v0.63.0 预发行版 / Pre-release · 两级斜齿传动与箱体 / Two-stage helical gearing and housing

[gearbox](examples/gearbox/README.md) · 由传动参数和安装方式驱动两级斜齿减速器。检查轴距、传动比、支承、壳体和零件清单。

Drive a two-stage helical reducer from gear data and mounting geometry. Review centres, ratios, supports, housing and the bill of materials.

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## v0.62.0 预发行版 / Pre-release · 传动件与轴系模型 / Gears and shaft components

[driveparts](examples/driveparts/README.md) · 生成有几何约束的传动部件，检查装配基准与齿形。先选建模精度，再核对轴向尺度和几何假设。

Generate drive components, inspect mounting references and check tooth geometry. Choose the appropriate detail level and review axial dimensions and assumptions.

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## v0.61.0 预发行版 / Pre-release · 多实体与截面建模 / Multiple bodies and section geometry

[shapeops](examples/shapeops/README.md) · 用多个截面、路径与实体运算建立复杂部件。重建后核对形体、关键截面和交换文件。

Build components from multiple sections, paths and solid operations. Check the derived geometry, critical sections and exchange files.

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## v0.60.0 预发行版 / Pre-release · 几何约束与尺寸驱动 / Sketch constraints and dimensions

[sketchsolve](examples/sketchsolve/README.md) · 用几何关系和尺寸求解草图，检查局部秩与残差。修改约束或参数后，再对照关联特征树重建。

Solve geometric and dimensional constraints. Review the local rank and residuals before rebuilding linked features after an edit.

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## v0.59.0 预发行版 / Pre-release · 参数特征树与基准 / Parametric part features

[featuretree](examples/featuretree/README.md) · 按构造顺序定义带基准的机械零件，对照逐步几何、交换实体与原生构建代码。复核发生变更的特征和实体读回。

Build a mechanical part in feature order, inspect each step and compare the exported solid with the design. Check the generated native construction code separately.

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## v0.58.0 预发行版 / Pre-release · 螺接工装、接触和多站运动 / Bolted fixtures, contact and transfer

- [seat](examples/seat/README.md) 联改沉孔、支座、装配 STEP、物料与加工图。按读回孔轴、图纸引用和选定净距检查，按来源核准工位载荷。
- [transferline](examples/transferline/README.md) 联算四站连续运动、带件分流、制停包络和驱动负荷。[connection](examples/connection/README.md) 增加三维单向接触、摩擦、预紧和循环疲劳筛查。
- [原生示例](examples/sw/bridge/README.md) 增加分层配合引用检查、螺栓连接和空载限距，保留异常签据。历史宿主非零退出与验收失败仍有效。离线结果不能放行实机、制造或安全。

Rebuild a bolted assembly and its drawings from the same input. Audit selected annotations and geometry, screen four concurrent stations and transfer the load to a preloaded HEX8 contact model. The native example separates empty travel from loaded travel and checks mate references after rebuilding. Historical nonzero host exits remain failures. The release scope is offline software. Factory validation and safety approval are excluded.

[预发行版与源码校验值 / Pre-releases and checksums](https://github.com/81OvO/MechRunbook/releases) · [Agent](.agents/skills/mechrunbook/SKILL.md) · [Guide](GUIDE.md)

## v0.57.0 预发行版 / Pre-release · 承压工装、联改和传载 / Fixture revisions and load transfer

- [bridge](examples/bridge/README.md) 从孔板尺寸生成剖面、质量和余量。与[原生实验](examples/sw/bridge/README.md)分开复核。新增板厚方程、导架与限距、关联视图及明细的受控作业。离线检查不启动 CAD，不证明本机操作、异机重开或制造条件。
- [pressline](examples/pressline/README.md) 按夹持、移送、施力、分流和停机阶段检查连续路径与工位接口。传载保留版次、几何与偏心。
- [bolster](examples/bolster/README.md) 求解带孔桥板和两支座的三维静力、界面力及前两阶模态。检查网格变化，双向连接不能代表无拉力接触。
- Generate a plate section and BOM, review a pinned native observation set, and transfer screened station loads. The optional supervised example adds a guided assembly, a driven thickness and associated drawings. Host results and field readiness require separate evidence.
- Check both routing paths and stopping branches. Solve three connected solids under annular pressure, compare interface assumptions and track mesh convergence. Limits are explicit in the linked examples.

## v0.56.0 预发行版 / Pre-release · 整机分度、检测分流和停机核查 / Indexed stations, inspection and stop checks

用 [cell](examples/cell/README.md) 复算并发工位、占用冲突和逐件流转。检查力与位置窗口、逐件分流、在制品隔离、停机估算、排空换型和复位。计数节点须与各批件数对账。安全回路和制动能力需另行实证。

Use [cell](examples/cell/README.md) to recompute concurrent operations and track each item. Audit resource conflicts, measurement windows, routing, stop estimates, quarantine and changeovers. Reconcile item counts with each lot. Actual stopping and protective functions require separate validation.

## v0.55.0 预发行版 / Pre-release · 目录件、替代与到厂成本 / Components, substitutions and delivered cost

以 [supply](examples/supply/README.md) 追溯型号、版本、条件和报价。在符合技术约束的方案中比较接口、交期和有效到厂成本，分别标明过期、缺项和不兼容。课设模式排除价格。

Use [supply](examples/supply/README.md) to trace source editions, operating conditions and quotes. Check technical constraints before considering compatibility, lead time and delivered cost. Preserve expired offers and missing evidence. Course mode excludes prices.

## v0.54.0 预发行版 / Pre-release · 加工、检验与检修 / Machining, inspection and service

用 [process](examples/process/README.md) 核验三二一定位、刀具和量具接近、截线壁厚、折弯与焊接、装拆与维修通道、极限尺寸链。固定零件、工厂能力假设和要求，比较改变工序前后的相交与缺项。

Use [process](examples/process/README.md) for locating constraints, tool and gauge sweeps, wall sections, bend and weld checks, assembly and maintenance access, and tolerance stack-ups. Compare routes with fixed requirements. A local pass does not qualify a shop or its procedures.

## v0.53.0 预发行版 / Pre-release · 同版实体的剖面、尺寸与明细 / Sections, dimensions and bills tied to a model

用 [sheets](examples/sheets/README.md) 从同版模型选方向、生成零件图、剖面与局部详图、装配图和明细，检查基准、几何公差、粗糙度、尺寸和图面冲突。重算后逐张检查渲染效果。缺项仍须工程确认。

Use [sheets](examples/sheets/README.md) to regenerate part views, sections, details, an assembly drawing and bill. Review feature links, dimensions, datum references, controls and graphical conflicts. Inspect the rendered sheets and resolve missing information before any manufacturing review.

## v0.52.0 预发行版 / Pre-release · 受限回转副的换件与复开 / Replacing and reopening a rotary joint

用 [rotary](examples/rotary/README.md) 复算可编辑摆臂、实体止挡和限距。普通命令只读输入，计划不证明执行。仅在受控宿主中另行核验建模、重建、换件、配合修复、异目录重开和双向程序拖动。请分别报告功能、退出和宿主证据。

[rotary](examples/rotary/README.md) checks nominal stops and distance limits. An optional isolated native run can test feature edits, mate repair, replacement, relocated reopening and bidirectional programmatic overpush. The normal command only reads local data. Inspect function, exit and host status separately.

## v0.51.0 预发行版 / Pre-release · 连续实体检查与维修路径 / Continuous solid checks and service paths

用 [contact](examples/contact/README.md) 对照刚体路径、关节角域、装夹交接和工具进出路线。先检查外包，再复算名义实体间隙或相交体积。核对最早未决区间、相交见证、接触范围和预算。离散搜索无路只能说明给定网格无路。

Use [contact](examples/contact/README.md) for rigid paths, coordinate ranges, handoffs and service access. Broad-phase separation and solid checks identify unresolved intervals, collision witnesses, face contacts and budget limits. A failed route search is limited to the specified grid.

## v0.50.0 预发行版 / Pre-release · 三维实体分析 / 3D solid analysis

新增 [fem3d](examples/fem3d/README.md)。从参数实体或 STEP 生成四面体，映射力与力矩，求解静力、弹性间隙接触和无载振型。逐单元核算变幅损伤，检查局部细化并复算设计修订。保留原有梁求解与结构复核命令。

[fem3d](examples/fem3d/README.md) adds meshing, distributed wrench transfer, sparse solid statics, compliant gap contact, unloaded modes, variable-amplitude fatigue, refinement checks and revision replay. Existing beam and evidence tools remain available.

## 0.49.0 多刚体动力学与选型 / Multibody dynamics and drive sizing

按空间运动请求重算反力与驱动力，比较电机和减速器的峰值、持续、保持、转速与惯量约束。逐帧输出受体、界面、参考点、力和力矩。

Recompute motion, reactions and joint efforts. Screen motor and reducer combinations for peak, RMS, holding torque, speed and inertia. Export each interface load with its recipient, reference point, force and moment.

[输入与判读 / Input and interpretation](examples/multibody/README.md) · `mechrunbook.multibody.solve(request)`

~~~sh
python -B -m mechrunbook multibody tools
python -B -m mechrunbook multibody solve examples/multibody/good.json
python -B -m mechrunbook multibody solve examples/multibody/bad.json
~~~

## 0.48.0 空间机构运动学 / Spatial kinematics

用串联关节树和闭环约束求空间位姿，跟踪轨迹分支、约束秩、冗余、奇异裕量与限位。局部求解失败须保留未确定性。

Solve for spatial poses on a joint tree with loop closures. Track branches, rank, redundancy, singularity margins and travel limits. Retain inconclusive local searches.

[输入与判读 / Input and interpretation](examples/spatial/README.md) · `mechrunbook.spatial.solve(request)`

~~~sh
python -B -m mechrunbook spatial tools
python -B -m mechrunbook spatial solve examples/spatial/good.json
python -B -m mechrunbook spatial solve examples/spatial/bad.json
~~~

## v0.47.0 预发行版 / Pre-release · 整机数据与复验 / Integrated model and replay

[整机复核](examples/machine/integrated.md)把实体定义、空间基准、实例、单位和版次连入计算图。图中用 `sweep_review` 检查带件路径，用 `sweep` 检查原有圆盘运动。结构、关节与复开各保留单项结果。用 `--previous` 复算修改后的设计，核对哪些上游输入变化、哪些证据仍缺失。没有打开记录的复开请求可以显式提供空数组，文件匹配不能代替实测。

[Integrated reviews](examples/machine/integrated.md) bind part definitions, frames, instances, units and revisions to a calculation graph. Use `sweep_review` for loaded paths and `sweep` for the original disks. Structural, joint and reopen results remain visible. Replay design edits with `--previous` to trace changed inputs and missing evidence. An empty array represents absent opening records. Even matching files leave opening unverified.

## v0.46.0 预发行版 / Pre-release · 空间装配与结构复核 / Spatial assemblies and structural review

用 [reopen](examples/reopen/README.md) 分开核验装配打开、异目录复开和宿主退出。用 [articulation](examples/articulation/README.md) 从空间位姿复核自由度与双向止挡。用 [sweep](examples/sweep/README.md) 检查关节角域、带件连续路径和装入顺序。用 [structural](examples/structural/README.md) 复算载荷、局部应力、疲劳与模态证据，追查改件后的过期结果。 四组均为离线入口。原有采样和梁计算保留。未增加实机防撞、真人试拖或生产放行。

Use [reopen](examples/reopen/README.md) for package, relocation and host exit checks, [articulation](examples/articulation/README.md) for spatial motion and bidirectional stops, [sweep](examples/sweep/README.md) for domains, loaded paths and installation order, and [structural](examples/structural/README.md) for loads, local stress, fatigue, modal evidence and stale revisions. These commands operate offline. Existing sampling and beam tools remain available. Live collision prevention, human drag tests and production release are outside scope.

## v0.45.0 预发行版 / Pre-release · 冻结记录与首答记分 / Frozen records and first-attempt scoring

核对规则、工具与环境摘要，复查来源、取题顺序、首答证据、复验和缺答。分别列出外部新需求、公开历史题、代理替代及合成测试。记录一致不能证明独立性或实物性能。

Reconcile rules, environment and tool digests with the draw, evidence, attempts and missing work. Separate fresh external briefs from public historical tasks, proxy cases and synthetic tests. Consistent records cannot establish independence or physical success.

[调用与验收 / Usage and checks](examples/exam/README.md) · `python -B -m mechrunbook exam audit examples/exam/record.json`

## v0.44.0 预发行版 / Pre-release · 多轴工序与故障停机审查 / Multi-axis process and fault review

按事件还原行程、作业顺序和并发资源。注入停机或防护异常，检查滑行、隔离、残能、检修与人工复位。模型无法证明真实设备安全。

Replay axis motion, process dependencies and shared resource demand. Examine coast distance, isolation, stored energy, service and manual reset under injected faults. The model cannot certify machine safety.

[调用与验收 / Usage and checks](examples/cycle/README.md) · `python -B -m mechrunbook cycle run examples/cycle/line.json`

## v0.43.0 预发行版 / Pre-release · 接触动力学与循环寿命 / Compliant contact and cyclic life

计算直线运动件的载荷、摩擦、接触压缩和回弹。用能量收支和步长减半检查时程，按每次载荷循环估算损伤。材料曲线、边界和实测校准决定结论适用范围。

Integrate guided motion with friction, contact compression and rebound. Check the energy balance and step refinement. Assess damage per load cycle within the supplied material model. Check assumptions against measurements.

[调用与验收 / Usage and checks](examples/impact/README.md) · `python -B -m mechrunbook impact solve examples/impact/stop.json`

## v0.42.0 预发行版 / Pre-release · 六类目录件联动选型 / Match six component classes to a duty point

用有出处的规格和运行工况筛查电机、减速机、轴承、导轨、气缸与紧固件。比较配套型号、安装接口、降额裕量、寿命和替代组合。核对资料适用条件后再解释 BOM，工程缺少安全或制造证据时只作技术参考，课设去价择简。

Check motors, gearheads, bearings, guides, cylinders and fasteners together. Compare mounting limits, derated loads, life and substitutions. Review each source before using the BOM. Missing safety or manufacturing evidence limits engineering results to a technical reference. Course mode excludes pricing.

[调用与验收 / Usage and checks](examples/catalog/README.md) · `python -B -m mechrunbook catalog review examples/catalog/cell.json`

## v0.41.0 预发行版 / Pre-release · 回转件审图与极限尺寸链 / Review turned parts and worst-case stacks

对照阶梯轴和通孔套的同一份分段尺寸定义，检查直径间隙、轴向尺寸链、刀具和量具可达性。用可选 OCP 生成 STEP、剖视图和检验计划，按原摘要复验。工艺能力由调用者给出，审图结果不能代替工厂确认或制造放行。

Check diameter clearances, signed axial stacks and tool and gauge access against one definition of each stepped shaft or through sleeve. With OCP, build STEP geometry, section drawings and an inspection plan. Verify with the original digest. Capability inputs require shop confirmation. Review does not authorize production.

[调用与验收 / Usage and checks](examples/turning/README.md) · `python -B -m mechrunbook turning build examples/turning/pair.json --out turned`

## v0.40.0 预发行版 / Pre-release · 盲验记录与交付复核 / Blind study and delivery review

- 新增 `blind pin`、`review`、`verify`。登记冻结与独立抽取记录，检查全量样本、角色、历史排重、原理标签和历次校核，按原清单重建设计与核对证据。公开样例仅为合成协议数据。
- Added `blind pin`, `review` and `verify`. Commit the freeze and independent draw records, inspect all submissions, roles, historical matches, principle labels and calculation revisions, and replay designs against retained manifests. Public examples use synthetic protocol data only.

[盲验审查 / Blind study review](examples/blind/README.md)

## v0.39.0 预发行版 / Pre-release · 多模块整机审查 / Modular system review

- 新增 `system review`。核对成对接口、方向、版次和共享供给，计算工序冲突、整机周期及产能，逐步检查隔离依赖与轴向拆卸空间。逐个替换模块重新审查，保留失败证据并支持摘要复算。
- Added `system review` for paired ports, direction, versions, shared supplies, task conflicts, cycle time and throughput. Review isolation prerequisites and axial service paths. Recheck individual substitutions, retain failure details and replay against an independent digest.

[整机示例 / System example](examples/system/README.md)

## v0.38.0 预发行版 / Pre-release · 自主诊断与迭代 / Diagnosis and iterative repair

- 新增 `diagnose search`。追踪失败判据，枚举有限改动集，识别联动修正和二次故障，重做所有节点及校核。`diagnose rebuild` 与 `verify` 支持按独立摘要重建、比较和复验成套设计，保留失败尝试。
- Added `diagnose search` to trace failed criteria, enumerate finite changes, identify interactions and regressions, and recompute all nodes and checks. Use `diagnose rebuild` and `verify` with independent digests to regenerate and compare linked designs, retaining rejected attempts.

[诊断示例 / Diagnosis example](examples/diagnose/README.md)

## v0.37.0 预发行版 / Pre-release · 多原理方案生成与优化 / Concept generation and optimization

- 新增 `concept explore`。按不同原理的结构方程和离散尺寸生成组合，逐工况检查共同硬约束，保留失败、非支配解和单参数敏感性。工程按规格核对报价与供货，缺项不作商业选择。课设去价择简。
- Added `concept explore` to generate combinations from alternative models and discrete dimensions. Apply common limits across cases, retain failures and compare nondominated rows and one-parameter changes. Engineering mode checks offer coverage and supply against each specification. Course mode selects for simplicity without prices.

[示例和输入 / Examples and inputs](examples/concept/README.md)

## v0.36.0 预发行版 / Pre-release · 原生 CAD 交付核对 / Native CAD delivery checks

- 新增平面机构交付审查和五杆记录转换，核对引用、参数试改、装配约束、正反向拖动、保存位姿和迁移。按叶件实例核对关联视图和原生 BOM。受控五杆样例新增交付、重开及父记录复审入口。
- Added planar assembly delivery checks and a five-bar record adapter. Review references, feature edits, mate constraints, bidirectional movement and pose retention across relocation. Check linked views and a native parts list against actual occurrences. The controlled five-bar example adds issue, reopen and paired audit operations.

[审查 / Review](examples/delivery/README.md) · [原生样例 / Native example](examples/sw/fivebar/README.md)

## v0.35.0 预发行版 / Pre-release · 五杆动力学与仿真校核 / Five-bar dynamics and simulation checks

- 复算速度、加速度、连杆惯性和电机负载，加入规定冲量与时长的半正弦脉冲。连续检查末端与四杆对圆柱的净空。用载荷上界驱动锥形探杆梁有限元，复核网格、反力、挠度和应力。
- Recompute rates, accelerations, link inertia and motor demand with a prescribed half-sine impact pulse. Check continuous clearance of the tip and four links against fixed cylinders. Use a load envelope in tapered beam FEA and verify mesh convergence, reactions, deflection and stress.

[示例 / Example](examples/dynamics/README.md) · [有限元 / FEA](examples/dynamics/probe.md)

## v0.34.0 预发行版 / Pre-release · 双输入五杆综合 / Two-input five-bar synthesis

- 按分段轨迹搜索五杆尺寸和肘形，求两轴展开角和转速。用闭环正解复核位姿，检查整段可达性、奇异裕量和电机限额。联合选取两组外齿轮，列出未决项及失败原因。
- Search link dimensions and elbow configurations for a timed path. Compute unwrapped crank angles and rates, cross-check forward closure, and bound reach, singularity margins and drive demands. Select two external gear pairs jointly and retain unresolved and failed alternatives.

[示例 / Example](examples/synthesis/README.md)

## v0.33.0 预发行版 / Pre-release · 轴承配合、加工与拆装空间 / Bearing fits, machining and service access

- 复算轴承选型，核对配合、挡肩、圆角和轴向尺寸链的极限值。按工序检查尺寸能力和表面粗糙度，分别检查装入及维护路径。
- Recompute the bearing selection, then check limiting fits, shoulders, fillets and the axial stack. Compare machining capability and roughness with each drawing requirement. Check installation and service envelopes separately.

[示例 / Example](examples/manufacture/fit.md)

## v0.32.0 预发行版 / Pre-release · 深沟球轴承的匹配与替代 / Selecting and substituting deep groove ball bearings

- 从旋转轴的原始工况重算两端载荷。按额定寿命、静载、脂润滑转速、安装尺寸与防护要求逐件筛选，保留来源和替代条件。
- Recompute bearing loads from the rotating shaft duties. Review each candidate against life, static load, grease speed, mounting geometry and protection requirements. Trace accepted and rejected alternatives to their sources.

[示例 / Example](examples/verification/bearings.md)

## v0.31.0 预发行版 / Pre-release · 偏载圆轴与两端支柱校核 / Offset shaft loads and support checks

- 用支座反力把简支圆轴与两根压柱的校核联系起来。按工况检查弯曲、横剪、峰值挠度、全反复弯曲疲劳、压缩和弹性屈曲，查看控制项和裕量。
- Trace each support reaction from a simply supported rotating shaft to a post. Check bending, transverse shear, peak deflection, fully reversed bending fatigue, compression and elastic buckling for each alternative load case.

[示例 / Example](examples/verification/span.md)

## v0.30.0 预发行版 / Pre-release · 整机综合验收 / Integrated design review

- 用 [design](examples/design/README.md) 将整机计算、选型结果和尺寸引用连接到可动装配。同一份零件定义生成 STEP、审查图和 BOM。验证时从根输入重建，检查文件集合、数量、包络和原始失败。
- Use [design](examples/design/README.md) to bind calculations and selections to a driven assembly. Build part STEP files, review sheets and a BOM from the same geometry. Rebuild the package from its root request, retaining original failures.

## v0.29.0 预发行版 / Pre-release · 自主装配与验证 / Assembly planning and verification

- 用 [assembly](examples/assembly/README.md) 把多件参数实体装到坐标树上。声明运动副、耦合关系和装入方向，求设计自由度和可行顺序，逐帧区分接触、净距与穿透。保留可重放驱动、首帧 STEP 和按实例统计的 BOM。
- Connect parametric solids with [assembly](examples/assembly/README.md). Solve joint relations and degrees of freedom, plan insertion order and inspect sampled gaps, contacts and volumetric interference. Keep editable drives, the first STEP pose and a quantity roll-up.

## v0.28.0 预发行版 · 参数实体与审查图 / Pre-release · Parametric solids and review drawings

- 用 [solid](docs/solid.md) 组合任意工作平面上的轮廓、旋转体与布尔特征，修改参数后重建、回读并核验 STEP。用 [drawing](examples/drawing/README.md) 从同一输入生成投影图，分开标示几何量与设计注记。
- Rebuild editable B-rep recipes, check the exported STEP and generate projected review sheets. OCP is optional. The core commands remain independent of CAD installations.

## v0.27.0 预发行版 · 工程依据与经验复用 / Pre-release · Engineering evidence and method reuse

- [资料检索](examples/knowledge/README.md)按版次、适用范围和日期核验，报告缺项、冲突、单位与证据变更。计算图保留输入引用、用途和可复算输出。支持[项目经验](examples/knowledge/experience.md)的记录、检索与重新计算。
- Search local evidence, reconcile units and check scope, dates, editions and source integrity. Review per-input citations and reproduce linked calculations. Re-evaluate prior methods against new project data. Course examples omit commercial data.

## v0.26.0 预发行版 · 整机设计执行 / Pre-release · Machine design execution

- 新增 [machine](examples/machine/graph.md) 及 Python 接口。按数据依赖组合选型、校核、有限元和[多层装配](examples/machine/scene.md)，可重放前轮、定位失败并比较调整结果。工程与课设分开处理。
- Connect selection, checks, FEA and nested assemblies in a replayable graph. Inspect joint samples, part instances, mass roll-ups, drawings and bills of materials. Sampled interference screening does not certify continuous motion. Design decisions stay with the caller.

## v0.25.1 预发行版 · 行程余量与工程校核 / Pre-release · End clearance and design checks

- [行程余量](examples/verification/clearance.md)逐端扣除公差、相对变形及超调，再检查非接触和最小净空。缺失值不按零处理。[装配复算](examples/sw/axis/stroke.md)可锁定来自原始证据的几何和行程。
- The [axial check](examples/verification/clearance.md) deducts closing losses at each stop and checks noncontact and required clearance. Missing values stay unknown. [Assembly replay](examples/sw/axis/stroke.md) binds the check to recorded geometry and limits.

- 将重复插入限制为本轮已核实的组件，分离建模与退出阶段，增加 COM 释放后检查。退出仍有间歇失败。原始失败不得签发收据。
- 新增原生导程编辑、私有视口正反向拖动、非零位置保存、二次异目录复核、名义轴系行程分析及可复算的圆轴和圆盘检查。
- Verify a loaded component before reuse. Separate model lifetime from teardown and check the process after COM release. Intermittent exit failures remain open and cannot obtain a strict receipt.
- Add a native pitch edit with private viewport motion, nonzero position persistence, a second relocated readback, nominal stroke analysis, combined shaft loads, fatigue and swept disk checks.

## v0.25.0 候选版 · 自主机械设计 Agent / Candidate · Autonomous mechanical design agent

- 新增[离线设计 Agent](examples/agent/README.md)，拆解任务书，按用途决策，通过梁有限元反馈修正实心悬臂梁截面。可复核所有迭代、失败项和停止原因。
- The design agent maps clauses to fixed requirements, selects a section, evaluates and corrects it. Successful runs include nominal STEP geometry, a drawing and BOM. All runs include a replayable decision log.

## v0.24.0 候选版 · 工程图与制造自动化 / Candidate · Drawing and fabrication automation

- [底板及双横板焊件](examples/manufacture/README.md)支持参数化加工图和焊接图、BOM、焊缝及检验表、整包复算和长度与 Ra 读数比对。
- [Optional native fixture](examples/sw/manufacture/README.md) checks linked dimensions, length deviations, BOM properties, instance counts, balloons and reopened PDF exports. The portable drawing set includes detail views, roughness and weld symbols. Review only.

## v0.23.0 候选版 · 多目标设计优化 / Candidate · Multi-objective design optimization

- 新增[悬臂截面优化](examples/optimize/README.md)，按用途比较尺寸、质量和刚度。工程模式计入分项成本，课设模式在可行方案中优先选最简实现，独立于价格。离线报告保留 Pareto 前沿与淘汰原因。
- Added discrete cantilever section optimization, including constraint checks, Pareto comparisons and an offline report. Engineering incorporates itemized costs. Coursework prioritizes simplicity among feasible solutions, independently of prices.

## v0.22.0 候选版 · 有限元仿真自动化 / Candidate · Automated finite element analysis

- [可选 Simulation 算例 / Optional Simulation benchmark](examples/sw/simulation/README.md)独立建模、建网、静力、频率和屈曲。限定合成样件，保留宿主异常与退出码。 Builds a synthetic solid and extracts static and eigenvalue results, retaining all host errors and exit codes.

- 新增[矩形悬臂梁](examples/fea/README.md)有限元求解。双向弯曲覆盖应力、位移、自由振动和线性屈曲，附网格加密、解析校验、形态图与七件复算。
- Added an independent rectangular cantilever solver for bending stress, deflection, free vibration and linear buckling in both planes. Includes mesh refinement, analytical checks, shape plots and replay of all seven files.

## v0.21.0 候选版 · 工程计算与自动选型 / Candidate · Engineering calculations and selection

- [联动选型](examples/sizing/README.md)支持梯形与三角速度曲线、正反功率流、分段载荷、四类部件校核和组合排序，保留无解与输入错误的区别。新增可复算的 JSON、CSV 和离线 HTML 报告。
- Added joint motor, ball screw, support bearing and reducer screening. Includes triangular and trapezoidal profiles, bidirectional power flow, stage loads, ranked combinations, explicit infeasibility and repeatable JSON, CSV and offline HTML reports. The catalog is illustrative.

## v0.20.0 候选版 · 高级参数化建模 / Candidate · Parametric form features

- 新增[成形样件](examples/sw/forms/README.md)的参数预检、原生扫描、几何螺纹、异形放样、曲面、关联图纸与迁移复验。保留原有轴系和五杆入口。
- Added offline dimension checks and controlled native sweeps, a geometric thread, solid and surface lofts, a linked drawing and a relocation audit. Existing axis and five-bar operations remain available.

## v0.19.0 候选版 · 柔性五杆机构 / Candidate · Flexible five-bar linkage

- 新增双输入五杆机构的解析与奇异检查、刚柔对照、分层原生配合、视口轨迹、关联图纸和异目录复核。
- Added two-input five-bar kinematics, singularity checks, rigid and flexible assemblies with cross-level mates, viewport traces, linked drawings and relocation checks.

## v0.18.0 候选版 · 驱动换型 / Candidate · Drive replacement

- 新增方形孔系、圆止口和单扁轴的几何识别，安装座和联轴器增量适配，配合图差异及失败回滚。可在独立副本更新原生图纸，重开后核实运动、限位和装配引用。
- 等效轴模型支持换型后的外露轴与联轴器绕实际轴线的惯量。实物转子性能需要另行确认。
- Added single-solid STEP interface recognition, incremental base and coupling changes, mate graph checks, rollback, linked drawing updates and relocated motion checks.
- The reduced plant accounts for the offset centres of the exposed shaft and coupling. Internal rotor properties require separate data.

## v0.17.0 候选版 · 伺服丝杠模组 / Candidate · Servo screw axis

- 增加原生模组、非默认导程写入与重开读数、视口实测、限位、关联图纸、清单核对和增量变型。旧传动样例仍可单独运行。
- 增加同一模型的惯量折算、Adams 受力模型、Simulink 离散反馈与两步长复算。保留退出、数值和工程放行的独立判断。
- Added a native servo assembly, lead readback and editing, programmatic viewport checks, travel stops, associated drawings and package verification.
- Added a reduced Adams plant derived from the same assembly, discrete Simulink feedback and two-step-size numerical checks. Process exit, numerical checks and engineering approval remain separate.

## v0.16.0 预发行版 · 多层装配与机电闭环 / Pre-release · Nested assemblies and motor feedback

- 增加多层装配交付索引、丝杠导程与行程检查、原生零件及装配实验、关联工程图和可调双轴承座参考图。
- 在 0.15.0 的端口适配基础上新增可选 AEI 输入边沿细分和独立求解对照模板。新增带电机反电动势、输入限幅、延迟位置反馈及载荷扰动的闭环试验，使用有符号轴向力复核。
- Added nested package checks, signed screw travel, native CAD examples and a parameterized reference drawing.
- Extended the v0.15.0 AEI adapter with optional input transition refinement and a standalone solver comparison template. Added a DC motor and load-disturbance experiment with signed force readback and paired closed-loop and disabled-controller traces.

原生样例限于固定尺寸和 1 mm/转螺旋副。程序驱动的视口测试与软件联仿均有适用范围，退出异常风险仍在。详见[装配验证](examples/sw/advanced/README.md)和[伺服验证](examples/adams/servo/README.md)。

The native examples use fixed dimensions and a 1 mm/rev lead. Viewport tests and software co-simulation cover the example conditions only. Shutdown issues remain possible.

## v0.15.0 · 联仿端口与装配编辑修复 / Co-simulation ports and assembly fixes

- 新增可配置的 [Adams Controls 与 Simulink 接口](examples/adams/controls/README.md)和 `adams controls-check`。显式选择输入列表，核对变量名及顺序，离线检查 MSG 中的 PINPUT/0 和求解器错误。通用适配器仅完成离线测试。
- 修复 SW 插件主线程唤醒、事件解绑、重开后实例选面、换件前文档核验与可选诊断的日志读取。更新后重新获取面键。实测中仍观察到间歇性退出异常。保留外部隔离与严格审计。
- Added a configurable Adams Controls AEI adapter, Simulink S-Function and offline checks for port order, names, list IDs and solver errors. The generic adapter has only been tested offline.
- Fixed main-thread dispatch, callback cleanup, face matching across document opens, replacement guards and a diagnostic log race. Refresh face keys after upgrading. Intermittent shutdown failures remain under investigation. External isolation and strict audits remain in force.

## v0.14.0 · 进程内执行和副本编辑 / In-process execution and copy editing

- `sw live` 通过本地管道将请求排到 SOLIDWORKS 主线程。新增文档事件与缓存失效、按实例选面、分组重建、普通平级装配副本的换件与删建原生配合。保留原有独立宿主和审计入口。
- `sw live-compare` 离线核对同输入的插件与外部 COM 回执，分别汇总操作、阶段和控制端耗时。只完成接口编译和离线验证，实机性能、退出、客户端重开手拖和 2024 SP4 待验证。
- `sw live` queues local pipe requests on the SOLIDWORKS main thread. Inspect active documents, invalidate cached geometry on changes, select occurrence faces, schedule rebuilds and edit a staged flat assembly with native mates. The existing lab and audit commands remain available.
- `sw live-compare` reviews paired add-in and external COM receipts offline. Build and offline checks only. Timing, shutdown, reopening and dragging without the add-in, and 2024 SP4 require live verification.

## v0.13.0 · 自动装配规划、修复与回读 / Mate inference, repair and readback

- 新增 `sw mate-plan` 和 `sw mate-autofix`。基于实例几何、初始位姿与独立运动目标推断支承、导向、闭链和传动关系，或在有限候选中查找局部修复。附双输入装配和损坏草稿。
- 新增 `sw mate-readback`，对照作业与各阶段回执，分别报告实体绑定、比例、方向标志、凸轮对齐、约束状态和可选实测位姿。保留既有审计及退出结论。
- Added `sw mate-plan` and `sw mate-autofix` for geometry-based joint inference and bounded repair. The example combines two independent inputs and a damaged draft.
- Added `sw mate-readback` to compare staged jobs, archived mate records and optional measured poses. Strict audit and process outcomes remain separate.
- 本版只做离线验证，公开原生宿主未改。客户端手拖、全程干涉、安全退出和 2024 SP4 仍需实测。Offline verification only. The native host is unchanged. Manual dragging, continuous clearance, safe shutdown and 2024 SP4 remain unverified.

## v0.12.0 · 实例选面和配合修复 / Occurrence selection and mate repair

- 新增 `sw mate-scan`、`sw mate-build`、`sw mate-repair` 和 `sw mate-from-receipt`。可按装配坐标搜索、按关节和独立运动要求生成作业、修复请求并从可信回执复用已有目录。示例覆盖共用零件的四杆、导轨、齿轮和双凸轮。
- 新命令只在离线准备阶段工作。公开的原生宿主和审计判据保持不变。独立试验中存在机械配合读数差异、关闭异常和清理超时。2024 SP4 仍待目标环境验证。
- Added `sw mate-scan`, `sw mate-build`, `sw mate-repair` and `sw mate-from-receipt`. Search by occurrence and geometry, build jobs from joint rules and independent motion targets, correct a request or reuse a catalog from trusted receipts.
- These commands operate offline. Native execution and strict audit checks are unchanged. Separate field trials encountered mechanical mate readback differences, abnormal shutdown and cleanup timeouts. Validation on 2024 SP4 remains pending.

## v0.11.0 · 径向凸轮与交错轴 / Radial cams and crossed axes

- 新增基于滚子节曲线的径向凸轮、样条外侧壁选择及交错轴传动。双工位样例演示同文件的不同实例、停歇和独立滚子自转。mate-train-cycle 输出各轴和滑块的同步位移。原生代码仅编译，尚未实机验证。
- Added radial roller cam stock, spline flank references and crossed-axis gear mates. The dual station example exercises repeated occurrences, dwell and optional roller spin. The new mate-train-cycle command exports synchronized ideal motion. Native code has been compiled. Client verification is pending.

## v0.10.0 · 偏心盘凸轮与多级传动 / Circular cams and multi-stage trains

- 新增 cam_follower 配合创建与回读、外圆和支承检查，以及 mate-cam-cycle 整圈位移、压力角和 CSV 输出。示例含两级齿轮和偏心盘。单作业支持 192 个实例、512 项配合。仅完成离线验收与 2023 SP5 接口编译。真实客户端拖动与重开仍待核实。
- Added native cam follower creation and readback for generated circular rims, support checks and an ideal travel and pressure angle CSV. Includes a two-stage reducer and a scalable gear train. Limits are 192 instances and 512 mates. Offline tests and compilation against 2023 SP5 cover this release. Client operation remains unverified.

## v0.9.0 · 实例选面与齿轮齿条 / Geometry selection and rack mates

- 新增 mate-catalog 和 mate-compose。可按实例与装配坐标选择平面、圆柱面和有限直边，展开转动副、轴毂连接。可用独立运动要求阻止错误方案导出。
- 新增显式锁转同心和齿轮齿条配合，接入原生创建、逐项回读、保存重开校验和离线诊断。双齿条样例的名义位移比为 2.5。2023 SP5 接口库编译通过，实际客户端方向、引用和重开未验证。
- Compose native requests from named instance selectors and independent motion requirements. Explicit rotation locks and rack-and-pinion mates now have creation, readback and offline diagnosis paths. The example predicts a travel ratio of 2.5. Compiled with 2023 SP5 interop. Client operation remains unverified.

## v0.8.0 · 多版本检测与构建 / SOLIDWORKS version detection and builds

- `sw probe` 枚举已登记的安装，也可用 `--app` 或 `--home` 单独检查。2023 SP5 与 2024 SP4 为推荐版本。原生构建读取所选接口库，受控运行按目标进程核实身份和版本，设置监测跟随所选年版。
- Inspect registered installations or select one executable or directory. The native builds accept compatible release libraries beyond the recommended versions. Session checks use the selected executable and the settings monitor follows its release year.
- 本版用 2023 SP5 接口库编译。2024 SP4 仅完成接口资料和模拟版本检查。前版四杆试验在退出时出现堆损坏，未获工程放行。
- Built with 2023 SP5 interop. Checks for 2024 SP4 cover documentation and simulated version metadata. The previous four-bar trial encountered heap corruption during shutdown. Engineering release remains unverified.

## v0.7.0 · 装配副本与运动诊断 / Assembly editing and motion diagnostics

**实机失败 ERROR/2 · Native run failed.** SOLIDWORKS 2023 SP5 四杆副本更换止推后，保存、迁移重开与重建完成。仅观察到部分联动，第三段偏差 55.26°，退出时访问冲突 0xC0000005。已停测。普通客户端手拖与全行程未验证。齿轮、滑台和轴轮仅离线验证。

The four-bar copy retained four instances and seven mates after relocation. The third drag missed its target by 55.26°. SOLIDWORKS exited with an access violation. Testing stopped. Client dragging and full travel remain unverified. Use the offline examples.

- 新增受管副本编辑、运动诊断、投影选点与圆盘件。保留独立工具入口，复用工件请固定生成版本。
- Adds managed-copy edits, motion diagnostics, projected pick points and disk parts. Discover commands with `python -B -m mechrunbook sw tools`. Keep saved artifacts with their originating version.
- 176 项单测通过，265 次独立离线检查符合预期，含拒绝用例。176 unit tests passed. 265 independent offline calls matched expectations, including expected rejections.

## v0.6.0 · 原生装配配合 / Native assembly mates

- 新增多实例、几何面解析及原生配合工具。Agent 可按需调用，已有解请使用生成它的版本复核。
- Adds multiple instances per part, face resolution and native mates. Discover commands with `python -B -m mechrunbook sw tools`. Recheck saved results with the version that produced them.
- Python 3.12 下 145 项单测通过。145 offline unit tests passed on Python 3.12.

**实机结论 UNVERIFIED/3。** 首次制件失败且清理超时。SOLIDWORKS 2023 SP5 复测保存四杆装配并迁移重开，四实例七配合，重开警告 32，随后重建完成，初始静态干涉为零，应用退出 0。视口过小，未执行拖动。

The first part job failed and cleanup timed out. The controlled rerun saved and reopened the four-bar assembly after relocation. Rebuild completed after warning 32. The viewport was too small for dragging. Interactive motion and full-cycle clearance remain unverified.
