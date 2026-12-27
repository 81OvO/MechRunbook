# MechRunbook · Agent 可按需调用的机械计算工具

## 0.68.0 整机模型与改版核验 / Machine geometry and revision audit

跨版核对零件、装配几何、接口与改动范围。使用实际交换文件复核声明和应保留的几何关系。 见[输入与复算](examples/modelcheck/README.md)。先执行 `python -B -m mechrunbook modelcheck tools`。

Compare components, assembly geometry, interfaces and the scope of a revision. Verify declared changes and retained relationships using actual exchange files. See the [worked examples and limits](examples/modelcheck/README.md).

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## 0.67.0 图纸与实体复核 / Drawing checks against solid geometry

从实体读取几何，对照图纸尺寸、剖面、基准与明细。变更后复核关联和图面冲突。标注要求由设计者提供。 见[输入与复算](examples/shopprints/README.md)。先执行 `python -B -m mechrunbook shopprints tools`。

Read geometry from solids to check dimensions, sections, datums and parts lists. Recheck references and layout after an edit. The designer supplies the requirements. See the [worked examples and limits](examples/shopprints/README.md).

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## 0.66.0 装配层级与配置 / Assembly hierarchy and configurations

用实例层级管理机械装配，检查配置、变更范围、材料清单与实体干涉。按同一输入重建核对。 见[输入与复算](examples/assemblies/README.md)。先执行 `python -B -m mechrunbook assemblies tools`。

Organize instances in an assembly hierarchy and check configuration changes, affected parts, the bill of materials and geometric clashes. See the [worked examples and limits](examples/assemblies/README.md).

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## 0.65.0 既有实体识别与修订 / Imported solids and revisions

从已有 STEP 识别可用几何引用。遇到多解先消歧，再核对改动前后的实体差异，保留原件。 见[输入与复算](examples/remodel/README.md)。先执行 `python -B -m mechrunbook remodel tools`。

Locate references on an existing STEP solid. Resolve ambiguous selections and compare the revised shape with the retained original. See the [worked examples and limits](examples/remodel/README.md).

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## 0.64.0 板件展开与框架 / Sheet development and frames

从板厚、折弯和构件位置生成设计实体、展开或下料清单。对照设计假设复核长度与干涉风险。 见[输入与复算](examples/fabrication/README.md)。先执行 `python -B -m mechrunbook fabrication tools`。

Build the formed geometry and inspect the flat pattern or frame cut list. Review cut lengths and interference risks under the stated assumptions. See the [worked examples and limits](examples/fabrication/README.md).

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## 0.63.0 两级斜齿传动与箱体 / Two-stage helical gearing and housing

由传动参数和安装方式驱动两级斜齿减速器。检查轴距、传动比、支承、壳体和零件清单。 见[输入与复算](examples/gearbox/README.md)。先执行 `python -B -m mechrunbook gearbox tools`。

Drive a two-stage helical reducer from gear data and mounting geometry. Review centres, ratios, supports, housing and the bill of materials. See the [worked examples and limits](examples/gearbox/README.md).

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## 0.62.0 传动件与轴系模型 / Gears and shaft components

生成有几何约束的传动部件，检查装配基准与齿形。先选建模精度，再核对轴向尺度和几何假设。 见[输入与复算](examples/driveparts/README.md)。先执行 `python -B -m mechrunbook driveparts tools`。

Generate drive components, inspect mounting references and check tooth geometry. Choose the appropriate detail level and review axial dimensions and assumptions. See the [worked examples and limits](examples/driveparts/README.md).

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## 0.61.0 多实体与截面建模 / Multiple bodies and section geometry

用多个截面、路径与实体运算建立复杂部件。重建后核对形体、关键截面和交换文件。 见[输入与复算](examples/shapeops/README.md)。先执行 `python -B -m mechrunbook shapeops tools`。

Build components from multiple sections, paths and solid operations. Check the derived geometry, critical sections and exchange files. See the [worked examples and limits](examples/shapeops/README.md).

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## 0.60.0 几何约束与尺寸驱动 / Sketch constraints and dimensions

用几何关系和尺寸求解草图，检查局部秩与残差。修改约束或参数后，再对照关联特征树重建。 见[输入与复算](examples/sketchsolve/README.md)。先执行 `python -B -m mechrunbook sketchsolve tools`。

Solve geometric and dimensional constraints. Review the local rank and residuals before rebuilding linked features after an edit. See the [worked examples and limits](examples/sketchsolve/README.md).

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## 0.59.0 参数特征树与基准 / Parametric part features

按构造顺序定义带基准的机械零件，对照逐步几何、交换实体与原生构建代码。复核发生变更的特征和实体读回。 见[输入与复算](examples/featuretree/README.md)。先执行 `python -B -m mechrunbook featuretree tools`。

Build a mechanical part in feature order, inspect each step and compare the exported solid with the design. Check the generated native construction code separately. See the [worked examples and limits](examples/featuretree/README.md).

仅限离线设计复核，原生操作与制造另验。Offline design review only. Native execution and manufacturing require separate verification.

## 0.58.0 螺接支承与带件交接 / Bolted support and loaded transfer

先按 [seat](examples/seat/README.md) 重建设计，检查沉孔、旋入、压头、STEP 和工程图。用 [transferline](examples/transferline/README.md) 查多站交接、带件连续区间、故障制停和驱动余量。按 seat link 核对来源再用 [connection](examples/connection/README.md) 观察实际预紧假设下的接触状态、位移、受力与损伤，核查周期闭合及网格变化。真实装配、宿主退出和制造分别留证。

Start with seat build. Review the machining and assembly sheets at full scale. Inspect transferline timing and the load path. Use seat link to derive the connection input, then check unilateral contact, sliding, bolt force, mesh trends and cycle closure. Preserve failed variants. No host or hardware is required for this workflow.

Agent 可以直接比较两列数据、询问某个机构的极值、拿已有计算结果试验一项限值，或单独为已核对的工况生成报告。**由调用方选择工具和停止位置。** 每次调用只回答当前问题，保留原有输入和结果。项目内有一份[给 Agent 的调用说明](.agents/skills/mechrunbook/SKILL.md)。

## 0.57.0 受载装配及图纸联改 / Linked fixture study

先用 [bridge build](examples/bridge/README.md) 复算桥板厚度、环高和上止点，保留原行程失败项。用 [pressline](examples/pressline/README.md) 比较工装与送料坐标、导柱、进出和回程、分流与停机。使用 bridge transfer 传递同版工位压力，随后用 [bolster](examples/bolster/README.md) 分别看位移、孔边应力、模态与连接拉力。数值解不证明普通支承可抗拉。[原生设计](examples/sw/bridge/README.md) 专属受控，输出另审，未经授权不得运行。

Start from the edited plate dimensions. Check travel, supports, feed direction and fault loads before generating a solid study. Keep the original limits and digest. Inspect the section, native associations, transfer force and interface tensions. A software result does not qualify the hardware or the CAD host.

## 0.56.0 整机分度、检测分流和停机核查 / Indexed stations, inspection and stop checks

用 [cell](examples/cell/README.md) 复算并发工位、占用冲突和逐件流转。检查力与位置窗口、逐件分流、在制品隔离、停机估算、排空换型和复位。计数节点须与各批件数对账。安全回路和制动能力需另行实证。

Use [cell](examples/cell/README.md) to recompute concurrent operations and track each item. Audit resource conflicts, measurement windows, routing, stop estimates, quarantine and changeovers. Reconcile item counts with each lot. Actual stopping and protective functions require separate validation.

## 0.55.0 目录件、替代与到厂成本 / Components, substitutions and delivered cost

以 [supply](examples/supply/README.md) 追溯型号、版本、条件和报价。在符合技术约束的方案中比较接口、交期和有效到厂成本，分别标明过期、缺项和不兼容。课设模式排除价格。

Use [supply](examples/supply/README.md) to trace source editions, operating conditions and quotes. Check technical constraints before considering compatibility, lead time and delivered cost. Preserve expired offers and missing evidence. Course mode excludes prices.

## 0.54.0 加工、检验与检修 / Machining, inspection and service

用 [process](examples/process/README.md) 核验三二一定位、刀具和量具接近、截线壁厚、折弯与焊接、装拆与维修通道、极限尺寸链。固定零件、工厂能力假设和要求，比较改变工序前后的相交与缺项。

Use [process](examples/process/README.md) for locating constraints, tool and gauge sweeps, wall sections, bend and weld checks, assembly and maintenance access, and tolerance stack-ups. Compare routes with fixed requirements. A local pass does not qualify a shop or its procedures.

## 0.53.0 同版实体的剖面、尺寸与明细 / Sections, dimensions and bills tied to a model

用 [sheets](examples/sheets/README.md) 从同版模型选方向、生成零件图、剖面与局部详图、装配图和明细，检查基准、几何公差、粗糙度、尺寸和图面冲突。重算后逐张检查渲染效果。缺项仍须工程确认。

Use [sheets](examples/sheets/README.md) to regenerate part views, sections, details, an assembly drawing and bill. Review feature links, dimensions, datum references, controls and graphical conflicts. Inspect the rendered sheets and resolve missing information before any manufacturing review.

## 0.52.0 受限回转副的换件与复开 / Replacing and reopening a rotary joint

用 [rotary](examples/rotary/README.md) 复算可编辑摆臂、实体止挡和限距。普通命令只读输入，计划不证明执行。仅在受控宿主中另行核验建模、重建、换件、配合修复、异目录重开和双向程序拖动。请分别报告功能、退出和宿主证据。

[rotary](examples/rotary/README.md) checks nominal stops and distance limits. An optional isolated native run can test feature edits, mate repair, replacement, relocated reopening and bidirectional programmatic overpush. The normal command only reads local data. Inspect function, exit and host status separately.

## 0.51.0 连续实体检查与维修路径 / Continuous solid checks and service paths

用 [contact](examples/contact/README.md) 对照刚体路径、关节角域、装夹交接和工具进出路线。先检查外包，再复算名义实体间隙或相交体积。核对最早未决区间、相交见证、接触范围和预算。离散搜索无路只能说明给定网格无路。

Use [contact](examples/contact/README.md) for rigid paths, coordinate ranges, handoffs and service access. Broad-phase separation and solid checks identify unresolved intervals, collision witnesses, face contacts and budget limits. A failed route search is limited to the specified grid.

## 0.50.0 三维实体求解 / Three-dimensional solids

用 [fem3d](examples/fem3d/README.md) 从参数实体、STEP 或四面体网格计算位移、反力、应力、振型与变幅损伤。先核对坐标和载荷作用方，再查细化历史、支承与接触反力、局部峰值和失效项。保存原始输入摘要。在新目录改件，保留历次解。整机图也可用 fem3d 节点求参数实体和显式网格的摘要，使用同一组数值依赖。

Use [fem3d](examples/fem3d/README.md) to solve solid studies with NumPy and SciPy. STEP and bored boxes also need Gmsh. Check the load recipient, reference point, units, reactions, contact branch and refinement history. Keep each design and its original input digest for replay. The machine graph can return a summary for parametric solids and explicit meshes with the same numerical dependencies.

~~~sh
python -B -m mechrunbook fem3d tools
python -B -m mechrunbook fem3d solve examples/fem3d/axial.json --out bar-b
~~~

## 0.49.0 多刚体动力学与选型 / Multibody dynamics and drive sizing

按空间运动请求重算反力与驱动力，比较电机和减速器的峰值、持续、保持、转速与惯量约束。逐帧输出受体、界面、参考点、力和力矩。

Recompute motion, reactions and joint efforts. Screen motor and reducer combinations for peak, RMS, holding torque, speed and inertia. Export each interface load with its recipient, reference point, force and moment.

[输入与判读 / Input and interpretation](examples/multibody/README.md) · `mechrunbook.multibody.solve(request)`

~~~sh
python -B -m mechrunbook multibody tools
python -B -m mechrunbook multibody solve examples/multibody/good.json
python -B -m mechrunbook multibody solve examples/multibody/bad.json
~~~

求解需要 NumPy。使用隔离的 MechRunbook.ps1 时，把 MECHRUNBOOK_NUMPY 设为受信任的 numpy 包父目录的绝对路径。命令可从标准输入读 `-`，可用 `--expect-sha256 HEX` 核对原始字节，最多 64 MiB。退出码 0 为工具发现或已求解，1 为判据失败，2 为输入或执行错误，3 为未验证。结果限于模型与采样点。

Solving requires NumPy. For the isolated MechRunbook.ps1 launcher, set MECHRUNBOOK_NUMPY to the absolute path of the trusted folder containing the numpy package. Use `-` for stdin and `--expect-sha256 HEX` to check the raw request, up to 64 MiB. Exit codes are 0 for discovery or a solution, 1 for a failed criterion, 2 for input or execution errors and 3 for unverified results. Scope is limited to the sampled model.

## 0.48.0 空间机构运动学 / Spatial kinematics

用串联关节树和闭环约束求空间位姿，跟踪轨迹分支、约束秩、冗余、奇异裕量与限位。局部求解失败须保留未确定性。

Solve for spatial poses on a joint tree with loop closures. Track branches, rank, redundancy, singularity margins and travel limits. Retain inconclusive local searches.

[输入与判读 / Input and interpretation](examples/spatial/README.md) · `mechrunbook.spatial.solve(request)`

~~~sh
python -B -m mechrunbook spatial tools
python -B -m mechrunbook spatial solve examples/spatial/good.json
python -B -m mechrunbook spatial solve examples/spatial/bad.json
~~~

求解需要 NumPy。使用隔离的 MechRunbook.ps1 时，把 MECHRUNBOOK_NUMPY 设为受信任的 numpy 包父目录的绝对路径。命令可从标准输入读 `-`，可用 `--expect-sha256 HEX` 核对原始字节，最多 64 MiB。退出码 0 为工具发现或已求解，1 为判据失败，2 为输入或执行错误，3 为未验证。结果限于模型与采样点。

Solving requires NumPy. For the isolated MechRunbook.ps1 launcher, set MECHRUNBOOK_NUMPY to the absolute path of the trusted folder containing the numpy package. Use `-` for stdin and `--expect-sha256 HEX` to check the raw request, up to 64 MiB. Exit codes are 0 for discovery or a solution, 1 for a failed criterion, 2 for input or execution errors and 3 for unverified results. Scope is limited to the sampled model.

## 0.47.0 整机数据与复验 / Integrated model and replay

[整机复核](examples/machine/integrated.md)把实体定义、空间基准、实例、单位和版次连入计算图。图中用 `sweep_review` 检查带件路径，用 `sweep` 检查原有圆盘运动。结构、关节与复开各保留单项结果。用 `--previous` 复算修改后的设计，核对哪些上游输入变化、哪些证据仍缺失。没有打开记录的复开请求可以显式提供空数组，文件匹配不能代替实测。

[Integrated reviews](examples/machine/integrated.md) bind part definitions, frames, instances, units and revisions to a calculation graph. Use `sweep_review` for loaded paths and `sweep` for the original disks. Structural, joint and reopen results remain visible. Replay design edits with `--previous` to trace changed inputs and missing evidence. An empty array represents absent opening records. Even matching files leave opening unverified.

## 0.46.0 空间装配与结构复核 / Spatial assemblies and structural review

用 [reopen](examples/reopen/README.md) 分开核验装配打开、异目录复开和宿主退出。用 [articulation](examples/articulation/README.md) 从空间位姿复核自由度与双向止挡。用 [sweep](examples/sweep/README.md) 检查关节角域、带件连续路径和装入顺序。用 [structural](examples/structural/README.md) 复算载荷、局部应力、疲劳与模态证据，追查改件后的过期结果。

Use [reopen](examples/reopen/README.md) for package, relocation and host exit checks, [articulation](examples/articulation/README.md) for spatial motion and bidirectional stops, [sweep](examples/sweep/README.md) for domains, loaded paths and installation order, and [structural](examples/structural/README.md) for loads, local stress, fatigue, modal evidence and stale revisions.

~~~sh
python -B -m mechrunbook reopen review examples/reopen/fixture.json
python -B -m mechrunbook articulation review examples/articulation/indexer.json
python -B -m mechrunbook sweep review examples/sweep/transfer.json
python -B -m mechrunbook structural review examples/structural/press.json
~~~

各组均提供 tools、标准输入 -、按原始字节绑定的 --expect-sha256 HEX 与 Python review(data)。请求上限 64 MiB。退出码 0 仅限发现或给定范围通过，1 失败，2 输入或宿主错误，3 未验证。按同一模型版本分别收集证据。只在全部所需范围有证据时汇总，任何未决项和宿主错误都须保留。用原始材料核实摘要来源与覆盖面，换件、换工位或改载荷后重新计算相应项目。

Each group exposes tools, stdin via -, raw-byte pins via --expect-sha256 HEX and a Python review(data) function. Input is limited to 64 MiB. Exit 0 means discovery or scoped pass, 1 failure, 2 invalid input or host error, 3 unverified. Gather evidence from one revision. Retain all unresolved scopes and host errors, verify coverage against the originals and recalculate affected checks after changes to parts, stations or loads.

## 0.45.0 冻结记录与首答记分 / Frozen records and first-attempt scoring

核对规则、工具与环境摘要，复查来源、取题顺序、首答证据、复验和缺答。分别列出外部新需求、公开历史题、代理替代及合成测试。记录一致不能证明独立性或实物性能。

Reconcile rules, environment and tool digests with the draw, evidence, attempts and missing work. Separate fresh external briefs from public historical tasks, proxy cases and synthetic tests. Consistent records cannot establish independence or physical success.

[调用与验收 / Usage and checks](examples/exam/README.md) · `python -B -m mechrunbook exam audit examples/exam/record.json`

## 0.44.0 多轴工序与故障停机审查 / Multi-axis process and fault review

按事件还原行程、作业顺序和并发资源。注入停机或防护异常，检查滑行、隔离、残能、检修与人工复位。模型无法证明真实设备安全。

Replay axis motion, process dependencies and shared resource demand. Examine coast distance, isolation, stored energy, service and manual reset under injected faults. The model cannot certify machine safety.

[调用与验收 / Usage and checks](examples/cycle/README.md) · `python -B -m mechrunbook cycle run examples/cycle/line.json`

## 0.43.0 接触动力学与循环寿命 / Compliant contact and cyclic life

计算直线运动件的载荷、摩擦、接触压缩和回弹。用能量收支和步长减半检查时程，按每次载荷循环估算损伤。材料曲线、边界和实测校准决定结论适用范围。

Integrate guided motion with friction, contact compression and rebound. Check the energy balance and step refinement. Assess damage per load cycle within the supplied material model. Check assumptions against measurements.

[调用与验收 / Usage and checks](examples/impact/README.md) · `python -B -m mechrunbook impact solve examples/impact/stop.json`

## 0.42.0 六类目录件联动选型 / Match six component classes to a duty point

用有出处的规格和运行工况筛查电机、减速机、轴承、导轨、气缸与紧固件。比较配套型号、安装接口、降额裕量、寿命和替代组合。核对资料适用条件后再解释 BOM，工程缺少安全或制造证据时只作技术参考，课设去价择简。

Check motors, gearheads, bearings, guides, cylinders and fasteners together. Compare mounting limits, derated loads, life and substitutions. Review each source before using the BOM. Missing safety or manufacturing evidence limits engineering results to a technical reference. Course mode excludes pricing.

[调用与验收 / Usage and checks](examples/catalog/README.md) · `python -B -m mechrunbook catalog review examples/catalog/cell.json`

## 0.41.0 回转件审图与极限尺寸链 / Review turned parts and worst-case stacks

对照阶梯轴和通孔套的同一份分段尺寸定义，检查直径间隙、轴向尺寸链、刀具和量具可达性。用可选 OCP 生成 STEP、剖视图和检验计划，按原摘要复验。工艺能力由调用者给出，审图结果不能代替工厂确认或制造放行。

Check diameter clearances, signed axial stacks and tool and gauge access against one definition of each stepped shaft or through sleeve. With OCP, build STEP geometry, section drawings and an inspection plan. Verify with the original digest. Capability inputs require shop confirmation. Review does not authorize production.

[调用与验收 / Usage and checks](examples/turning/README.md) · `python -B -m mechrunbook turning build examples/turning/pair.json --out turned`

## 0.40.0 盲验记录与交付复核 / Blind study and delivery review

冻结通用能力和规则后由独立方抽取。设计前以 `blind pin` 登记全部样本，独立留存摘要。用 `blind review` 复算原始判据、历次输入和最终结果，用 `blind verify` 核对每个交付包和原件。保留失败与未覆盖项。示例均为合成数据。

After freezing general capabilities and rules, use an independent draw. Commit every sample with `blind pin` before design. Keep the digest independently. Replay earlier inputs and final calculations with `blind review`. Rebuild deliveries and check originals with `blind verify`. Retain failures and unresolved items. All examples are synthetic.

`python -B -m mechrunbook blind tools` · [记录与证据 / Records and evidence](examples/blind/README.md)

## 0.39.0 多模块整机审查 / Modular system review

建立同一整机基准，逐对声明接口和模块版次，列出共享供给、资源、工序和维护空间。`system review` 分别计算原机与每个替换方案。查看 `issues`、`pools`、`performance` 和 `service`，按独立留存的 `review_sha256` 重算，区分模型通过与实物验证。

Use a common frame and specify port pairs, revisions, shared supplies, resources, tasks and service envelopes. `system review` computes the baseline and every individual substitution. Inspect `issues`, `pools`, `performance` and `service`. Replay with an independently retained `review_sha256` and review field evidence separately.

`python -B -m mechrunbook system review examples/system/review.json` · [示例与判据 / Example and checks](examples/system/README.md)

## 0.38.0 诊断、修正与复验 / Diagnosis, repair and replay

先由 `diagnose search` 比较初版失败、单变量对照和协同修正。按 `secondary` 检查引发的新故障，按 `revalidation` 核查受影响项和独立分支。用外部留存的 `search_sha256` 运行 `diagnose rebuild`，再按返回的清单摘要执行 `diagnose verify`。几何复验需要 OCP。模型修正后须单独确认实体根因。

Use `diagnose search` to compare baseline failures, isolated interventions and joint repairs. Review `secondary` for new failures and `revalidation` for affected and independent branches. Pin `diagnose rebuild` with the retained `search_sha256`. Run `diagnose verify` with the returned manifest digest. Geometry replay needs OCP. Confirm the physical cause separately.

`python -B -m mechrunbook diagnose search examples/diagnose/study.json` · [输入与示例 / Inputs and examples](examples/diagnose/README.md)

## 0.37.0 多原理方案生成与优化 / Concept generation and optimization

外部 Agent 从功能与边界条件出发建立不同原理的方程，记录假设和单位。按同一组硬门槛筛选生成的组合，读取 `families`、`frontier` 和 `sensitivity` 比较最坏工况与相邻尺寸。课设在合格者中择简。工程须另核 `commercial.audit` 及原始供货证明。缺价时 `reference` 仅供技术比较，`selected` 为空。

The external agent formulates alternative models from functional constraints and records assumptions and units. Apply common hard limits to every generated combination. Compare families, the Pareto frontier and sensitivity to nearby dimensions. Course mode favors simplicity among feasible rows. Review original offers and availability separately in engineering mode. Missing offers leave `selected` empty and `reference` available for technical comparison.

`python -B -m mechrunbook concept explore examples/concept/course.json` · [输入与示例 / Inputs and examples](examples/concept/README.md)

## 0.36.0 原生装配与图纸交付核对 / Native assembly and drawing review

用独立的意图、尺寸、文件与原生读回记录核对平面机构。检查 `changed_files`、`edit`、`motion.positions`、`failed` 与 `unresolved`，逐件追查差异。原生五杆配对记录可由专用转换脚本转入同一审查入口。严格退出、程序视口拖动、真人操作和工程放行分列。

Reconcile the intended planar mechanism against dimension readbacks, file lists and observations. Trace each difference through `changed_files`, `edit`, `motion.positions`, `failed` and `unresolved`. The five-bar adapter converts paired captures for the same review. Keep strict shutdown, programmatic viewport motion, manual use and engineering release distinct.

`python -B -m mechrunbook delivery check examples/delivery/check.json` · [输入与判据 / Inputs and checks](examples/delivery/README.md) · [原生路径 / Native workflow](examples/sw/fivebar/README.md)

## 0.35.0 五杆动力学与仿真校核 / Five-bar dynamics and simulation checks

从一组五杆几何和原始工况复算。先读上游筛选和依据，再查 `frames` 里的冲击峰值时刻，比较 `drives` 的采样峰值和整段上界。逐对查 `clearance` 的连续净空、碰撞见证和未决区间。核对 `probe` 的载荷来源、网格和解析对照。

Start from one geometry and the original duty. Review upstream screening and evidence. Inspect the impact peak in `frames` and compare sampled and bounded motor torques in `drives`. Check each entry in `clearance` for continuous separation, collision witnesses and unresolved intervals. Verify the load source, meshes and analytical reference in `probe`.

`python -B -m mechrunbook dynamics fivebar examples/dynamics/fivebar.json` · [输入与判据 / Inputs and checks](examples/dynamics/README.md) · [有限元 / FEA](examples/dynamics/probe.md)

## 0.34.0 双输入五杆综合 / Two-input five-bar synthesis

从末端的直线段与各段时间出发，在给定离散域内同时筛选几何、肘形和两轴传动。先查 `screening_status`，按 `selected` 找到参考方案，比较 `bounds` 和 `frames`。对照 `options` 查看落选的齿轮与限额。外部 Agent 确定设计域和依据，保留失败并重新核算获准调整的变量。

Specify straight strokes and durations, then search a discrete domain for geometry, elbow signs and two gear trains. Read `screening_status` and find the reference by `selected`. Compare `bounds` with `frames` and inspect rejected gear `options`. The calling agent sets the domain, checks evidence and retains previous failures when revising permitted variables.

`python -B -m mechrunbook synthesis fivebar examples/synthesis/fivebar.json` · [输入与判据 / Inputs and checks](examples/synthesis/README.md)

## 0.33.0 轴承配合、加工与拆装空间 / Bearing fits, machining and service access

复算轴承选型，核对配合、挡肩、圆角和轴向尺寸链的极限值。按工序检查尺寸能力和表面粗糙度，分别检查装入及维护路径。 比较名义与最坏值。复核公差依据、实际刀具、压装受力、剩余游隙和现场障碍。

Recompute the bearing selection, then check limiting fits, shoulders, fillets and the axial stack. Compare machining capability and roughness with each drawing requirement. Check installation and service envelopes separately. Review nominal and worst cases, tolerance evidence, tooling, press loads, residual internal clearance and site obstructions.

`python -B -m mechrunbook manufacture fit examples/manufacture/fit.json` · [输入与判据 / Inputs and checks](examples/manufacture/fit.md)

偏差和工艺带宽用 μm，名义值与间隙用 mm。嵌套请求保留大小写敏感的键，参见下节 PowerShell 解析说明。

Use micrometres for deviations and process widths, millimetres for basic dimensions and gaps. Preserve key case when reading the nested selection in PowerShell as described below.

## 0.32.0 深沟球轴承的匹配与替代 / Selecting and substituting deep groove ball bearings

从旋转轴的原始工况重算两端载荷。按额定寿命、静载、脂润滑转速、安装尺寸与防护要求逐件筛选，保留来源和替代条件。 工程模式先核技术约束再核报价和供货。课设模式只在功能合格项中择简。缺少目录数据或上游依据时须核实。

Recompute bearing loads from the rotating shaft duties. Review each candidate against life, static load, grease speed, mounting geometry and protection requirements. Trace accepted and rejected alternatives to their sources. Check technical suitability before offers and supply in engineering mode. Course mode favors simplicity among feasible designs and excludes prices. Review missing catalog and upstream evidence.

`python -B -m mechrunbook verification bearings examples/verification/bearings.json` · [输入与判据 / Inputs and checks](examples/verification/bearings.md)

JSON 中的 d 和 D、da 和 Da 区分大小写。PowerShell 7 读取返回值请用 `ConvertFrom-Json -AsHashtable`，并按原拼写取值。Windows PowerShell 5.1 可直接调用启动器，另用 Python 的 `json.loads` 解析原始输出。示例没有有效报价，预期退出码 3。

The keys d and D, and da and Da, are case-sensitive. In PowerShell 7 use `ConvertFrom-Json -AsHashtable` with exact keys. In Windows PowerShell 5.1 pass the raw launcher output to Python’s `json.loads`. The example has no eligible quote and exits with code 3.

## 0.31.0 偏载圆轴与两端支柱校核 / Offset shaft loads and support checks

用支座反力把简支圆轴与两根压柱的校核联系起来。按工况检查弯曲、横剪、峰值挠度、全反复弯曲疲劳、压缩和弹性屈曲，查看控制项和裕量。 示例含假设，预期 UNVERIFIED，退出码 3。先核对材料、载荷、循环数与模型适用性，再读数值筛选结果。

Trace each support reaction from a simply supported rotating shaft to a post. Check bending, transverse shear, peak deflection, fully reversed bending fatigue, compression and elastic buckling for each alternative load case. The example uses assumptions and returns UNVERIFIED with exit code 3. Check the sources, cycle count and model limits before using the numerical screen.

`python -B -m mechrunbook verification span examples/verification/span.json` · [输入与判据 / Inputs and checks](examples/verification/span.md)

## 0.30.0 整机综合验收 / Integrated design review

由外部设计者制定任务书与方案。以[复合输入](examples/design/README.md)把计算图、可动装配和图签联系起来。用 `$inputs`、`$requirements` 或节点结果传递工程量，逐项复核单位、符号、适用域。审查装配的实际质量、运动关系、装入路径、实体和每种零件的图纸。只有所有已声明的要求及装配检查通过时才有 PASS。缺失需求、实际传动、可靠性和安全等未声明条件由工程师另审。

The external designer determines scope, physics, trade-offs and corrections. Keep unsuccessful runs and the original brief. Compare the requirements digest as well as the checks and assumptions. The same digest alone cannot establish unchanged intent. Review every threshold and the coverage of each physical interface. A passing replay makes no production or safety claim.

## 0.29.0 自主装配与验证 / Assembly planning and verification

从[装配样例](examples/assembly/README.md)写出父子坐标、局部实体和设计自由度。可动件用移动副或转动副，机构关系由调用者给出方向、单位和比值。查看[求解说明](docs/assembly-motion.md)与[间隙检查](docs/assembly-collision.md)。核对每个预期接触的物理原因。未声明装入路径的节点不能据此证明可安装，抽样检查可能错过帧间碰撞。保留原失败输入，修正后在新目录复算。

Compare constraint rank with the intended mobility before checking the driven poses. Inspect blocked insertions and untested paths. The exported neutral model shows one pose. Retain the request to drive the assembly again.

## 0.28.0 参数实体与图纸

先根据设计基准确定原点、法向和局部横轴，写出[实体规格](docs/solid.md)，按依赖次序建立轮廓、增减材料与变换。核对单位、结果体积和实际界面。更改输入时另建版本目录，保留失败节点、清单与回读结果。传递清单摘要可复查同一交付。STEP 是中性几何，编辑依据保存在 JSON。按[出图说明](examples/drawing/README.md)核对可见轮廓、隐线、尺寸与设计注记，另行评审公差、材料和加工可行性。

Use `python -B -m mechrunbook` in an environment with OCP on its import path. The isolated Windows launcher reads only an explicitly selected geometry library directory for these commands. In a trusted virtual environment set `$env:MECHRUNBOOK_OCP = Join-Path $env:VIRTUAL_ENV 'Lib/site-packages'` before calling `.\MechRunbook.ps1 solid build examples/solid/profile.json --out part`. Preserve the original recipe and hash, inspect the projections and verify design assumptions separately. A STEP exchange does not include a native editable CAD history.

## 0.27.0 工程资料与项目经验

由使用者或外部 Agent 在授权范围内检索原始资料，读懂版次、条件、单位和限制。将必要事实写入[项目资料目录](examples/knowledge/README.md)，保留位置、来源和核验时间。区分人工转录和原始记录。明确版次和基准日，运行 `knowledge search` 后指定要比较的来源。用 `knowledge resolve` 复核量值和冲突，按引用将事实带入 `knowledge run`。审核用途和输入对应关系，再用同一资料目录和独立留存的清单摘要执行 `knowledge verify`。更新来源时另存新目录，保留旧版。

历史失败可转为[方法复用请求](examples/knowledge/experience.md)。例如复算直线件的止挡余量时，应先决定新装配是否也是平移、固定挡面和非接触要求。新成员、端点、公差、挠度、超调和间隙均按新项目给出。缺少真实条件须明确说明，不能借用旧项目值。

For a new study, identify the actual stock, manufacturing route, duty and environment. Compare all applicable records. A single fatigue strength without cycle count or stress ratio cannot validate a lifetime. Record assumptions separately and retain failed cases. Treat supplier availability and prices as dated observations.

## 0.26.0 整机执行与复算

从[执行图](examples/machine/graph.md)明确固定要求、可调输入和计算依据。用[刚体场景](examples/machine/scene.md)声明零件、实例、安装坐标系、运动副和时刻。子树质量可直接驱动其他节点。检查负载、刚度、速度、位置、空间干涉与驱动能力时写明坐标方向和单位。工程模式对可行候选核查报价，缺据时保留缺口。课设模式只比较可行性和实现复杂度。根据数值反馈修订后，逐项核对上轮与本轮的变化。硬要求、依据或架构调整都要保留旧版本并说明原因。

Treat a project-specific calculation as a separate, reviewed input. Verify it with independent examples before use. Record the source digest, domain, units and results alongside the project. Never load scripts from a job file. Review reusable extensions separately before general release.

## 0.25.1 行程余量与工程校核

用 `verification clearance INPUT` 检查[两端余量](examples/verification/clearance.md)。需要核对伺服轴时，用[原始装配证据](examples/sw/axis/stroke.md)确定几何和限位。名义上没有体积穿透仍可能发生接触。公差、变形、超调与设计净空按端分别给出，不得将未知值按零代入。判定不自动更改行程。另可用 `verification run INPUT` 评估[光滑圆轴、工艺与疲劳](examples/verification/README.md)，用 `verification sweep INPUT` 逐段检查平面圆盘的最近间隔。

## 0.25.0 自主机械设计 Agent

从[带单位的悬臂梁任务书](examples/agent/README.md)生成评审包。Agent 逐条拆解要求，比较给定扁钢，按工况调用梁有限元复核。如果失败，它按超限项重筛，更换截面并再验。示例在保持 1.5 mm 挠度和 85 MPa 弯曲正应力上限的条件下从 20 × 12 改为 24 × 12 mm。

~~~sh
python -B -m mechrunbook agent run examples/agent/brief.json --out review
python -B -m mechrunbook agent verify review
~~~

查看 `review/report.html` 和逐轮的 `studies/`。工程模式计入材料和工序成本，课设在满足功能后选最少工序，完全排除价格。通过后才输出 STEP 实体、加工图和 BOM。缺条件、复验次数耗尽、给定规格内无可用解分别停止。离线确定性规则仅覆盖规定字段或受控中英文条款及等截面实心钢悬臂。结果仅供评审，未核实实物或制造工艺。

## 0.24.0 工程图与制造自动化

以[双横板焊件](examples/manufacture/README.md)为例，一份参数文件生成底板和横板加工图、装配图、BOM、焊缝明细和检验表。沿气泡 2 可追到两个相同实例。底板成品长度为 239.9 至 240.2 mm，下表面 Ra 上限为 1.6 μm。四道角焊缝总长 320 mm。

~~~sh
python -B -m mechrunbook manufacture build examples/manufacture/welded.json --out twin
python -B -m mechrunbook manufacture verify twin
~~~

打开 `twin/assembly.svg`。改尺寸或版次后另建目录，`manufacture inspect twin MEASUREMENTS` 仅比对绑定清单的长度和 Ra 读数。[可选 SOLIDWORKS 实例](examples/sw/manufacture/README.md)固定为 MR-240 A。它重开原生关联尺寸、双向偏差、BOM 和气泡，导出 PDF 并与派生图复核。原生粗糙度和焊接要求采用技术注释，SVG 自行绘制符号。图纸仅供评审，未指定通用公差和焊接工艺，禁止据此投产。

## 0.23.0 多目标设计优化

给定同一根[悬臂梁的功能要求](examples/optimize/README.md)，分别按工程和课设两种用途选截面。工程模式计入分项成本，示例使用假设单价。课设模式先满足约束，再优先选结构和工序最简单的实现，价格不参与任何决策。

~~~sh
python -B -m mechrunbook optimize tools
python -B -m mechrunbook optimize solve examples/optimize/engineering.json --out beam-engineering
python -B -m mechrunbook optimize solve examples/optimize/course.json --out beam-course
python -B -m mechrunbook optimize verify beam-engineering
python -B -m mechrunbook optimize verify beam-course
~~~

打开各目录的 `report.html`，对照截面尺寸、质量和刚度，查看 Pareto 前沿和逐项淘汰原因。结果只覆盖给定的离散候选，适用范围见[方法与假设](examples/optimize/METHOD.md)。

## 0.22.0 有限元仿真自动化

用[矩形悬臂梁](examples/fea/README.md)计算名义弯应力、位移、固有频率及线性屈曲。静力、空载模态和轴向压缩分开计算。打开 `beam-study/report.html` 查看位移曲线、双向振型、失稳形态和网格加密校验。独立求解器只用 Python 标准库，适用范围见[方法与边界](examples/fea/METHOD.md)。

~~~sh
python -m mechrunbook fea solve examples/fea/cantilever.json --out beam-study
python -m mechrunbook fea verify beam-study
~~~

## 0.21.0 工程计算与自动选型

[水平进给轴](examples/sizing/README.md)同时筛选电机、丝杠、轴承和减速器。输入往复工况和演示目录，查看每组的速度、转矩、惯量、稳定性、寿命、裕量和淘汰理由。用新目录保存结果，打开 study/report.html，或直接调用 Python 接口。示例数据仅供初筛。

~~~sh
python -m mechrunbook sizing select examples/sizing/axis.json --out study
python -m mechrunbook sizing verify study
~~~

## 0.20.0 高级参数化建模

[四件成形样件](examples/sw/forms/README.md)共用十个参数。先离线核对弯杆路径、实体体积、螺纹牙底和放样截面。受控建模在独立进程中创建扫描弯杆、螺旋切除外螺纹、偏心七边形放样和开口曲面，检查改参重建、恢复与图纸迁移。螺纹采用示范用非标准圆弧牙底。

```sh
python examples/sw/forms/package.py plan examples/sw/forms/nominal.json
```

## 0.19.0 柔性子装配与平面五杆机构

[五杆机构](examples/sw/fivebar/README.md)的两支输入曲柄位于子装配内，两连杆在上层闭合。可以单独计算给定角度的交点、检查奇异位置，或采用受控原生样例，对照刚性与柔性求解、两路正反向输入和重开后的闭环误差。

## 0.18.0 驱动换型

用[外部件识别](examples/sw/retrofit/FIT.md)核实 STEP 的安装面、止口、四孔和扁轴，再按[换件、改图与迁移复核](examples/sw/retrofit/README.md)分别在新目录完成操作。接收前核对来源、许可、散列及螺旋副与刚性链。单独审阅退出状态和功能记录。严禁把告警记录用作正常退出收据。

## 0.17.0 伺服轴

按需要选择[丝杠建模、受控运行或只读复核](examples/sw/axis/README.md)，也可传入已核准的机构数据，单独[生成 Adams 输入或复算闭环记录](examples/adams/axis/README.md)。生成图纸、改导程及迁移重开各自使用新目录，保留上游模型。源码不附专有软件、二进制、现场工程或验收数据。

## 0.16.0 预发行版 · 多层装配、关联图纸和机电闭环

- **复杂装配**　[原生样例](examples/sw/advanced/README.md)分层建立支架和传动件。按[目录检查说明](examples/sw/package/README.md)列出直接子实例和图纸引用，交付前用 sw package-index 建索引，接收后用 sw package-check 复核。字节一致后仍需另址重开，检查实际解析路径、配合、放手保持和重建结果。
- **丝杠**　执行 `python -B -m mechrunbook sw motion-plan examples/sw/motion/screw.json`。检查 Nut 的位移速率为 5/360 mm/度，平台随螺母刚接。该示例是丝杠转动、螺母防转直移的设计，区别于单个螺旋副中同一运动件同时转动和进给。旧 native/motion 模板不能写入该计划。
- **零件与工程图**　按[参数化图样说明](examples/sw/carrier/README.md)修改轴距和孔位，复核理论体积与孔位。原生样例用于检查实体、特征和模型引用。离线图样的参数变更不会更新原生文件。
- **机电联仿**　[伺服验证](examples/adams/servo/README.md)采用经过符号核验的轴向力。按匹配的采样周期成对比较闭环与断控结果。先检查宿主退出和求解器日志，再对 CSV 与 REQ 做逐点核算，区分跟踪误差、步长敏感性和数值对照残差。
- **AEI 输入边沿细分**　0.15.0 提供了端口检查和基本交换。0.16.0 在[小车示例](examples/adams/controls/README.md)中增加可选第四参数。设为 200 且宏步长为 2 ms 时，旧指令保持到边沿前 10 µs。最后一段仍可能提前施加载荷。原三参数调用保持不变。

原生螺旋副的实测示例限定为 1 mm/转。程序在私有视口内拖动输入件，人工手拖与跨机重开仍需复核。工程图仅供参考，伺服结果限于软件联仿。

## 0.15.0 · 联仿端口核验和装配编辑修复

1. **联仿前核对模型。** 从[合成模型和配置](examples/adams/controls/README.md)开始。复制模板为 `cart_axis.adm`。在项目根目录执行 `python -B -m mechrunbook adams controls-check cart_axis.adm examples/adams/controls/config.json`。示例中输入列表是 17，变量是 31。两种编号对应不同对象。只读取本地文件，不启动外部程序。
2. **获准运行后单独查日志。** 给上面的命令追加 `--msg 路径/结果.msg`。端口不匹配、名字缺失或列表顺序错误返回 ERROR/2。仅通过端口预检返回 PREPARED/0。MSG 含错误或 PINPUT/0 返回 FAIL/1，未见完成标记返回 UNVERIFIED/3，无上述错误且有结束标记返回 OK/0。检查器不会认证日志归属，`cosimulation_verified` 始终为 false。还要核对两端进程、实际终点、通信步长、单位、载荷切换与空载对照。独立求解器 `adams run` 的安装检查和支持范围保持原样。
3. **升级 SW 适配器。** 重新编译、在专属会话重新识别输入。新面键按实例、文件内容、几何与拓扑定位，并用当前原生引用复核。不要重用旧请求。换件只允许符合条件的既有只读保存标记，新产生的待保存修改仍会中止操作。回执成功后仍须核对退出码和系统事件。出现异常或结果未知时保留副本，禁止自动重发。详见[进程内执行说明](examples/sw/live/README.md)。

## 0.14.0 · 进程内查询、原生配合和普通装配副本

[`sw live` 使用说明](examples/sw/live/README.md)覆盖两种工作方式。查看已打开的文档时，先用 `query` 获取活动配置、实例、特征与面，再用同一快照的 `token` 做 `select`。要操作已有文件，在已获授权的空会话中用 `inspect` 获取副本目录，再按实例和面键发出 `batch` 或 `edit`。每次使用新的副本路径。不要把实时选择的令牌、旧版作业或显示名称当作跨文件的几何依据。

用 `sw live-compare` 对照相同作业在插件和外部 COM 上的回执。先核对输入内容、实例、配合、输出状态和重建次数。未获准实测时只做离线编译、管道测试与已有记录比较。旧入口 `sw mate-execute`、`sw mate-audit` 的规则继续适用各自原来的作业。新版的完成状态仅描述本次请求，不能代替原生作业审计、独立客户端验证或进程退出证据。

## 0.13.0 · 让工具从运动目标推断配合

先用[双输入装配](examples/sw/mates/independent_axes/README.md)走通规划、恢复和复核。三项新命令都能单独使用。自动规划和修复需提供实例、初始位姿、基座和独立运动意图。要导入已有零件，另须提供对应目录和摘要。

1. **从零规划。** 给 `sw mate-plan` 一份无配合的发现请求与 `--intent`。查看选中实例、几何、配合顺序及诊断。检查每个驱动单独作用时各从动件的响应，特别是应为零的分量。如果存在多个无法区分的传动路径，请用 `sw mate-scan` 和 `sw mate-build` 明确指定设计。
2. **修复草稿。** 给 `sw mate-autofix` 一份原始装配请求和同一运动目标。比较修改前的 `before`、补丁 `patch` 与修改后的 `diagnosis`。按新增、删除或替换一项配合计一次修改。搜索设有边界，最少改动只针对所检查的候选。无须改动时也应检查目标响应。[自动规划与修复说明](examples/sw/mates/planner/README.md)列出适用类型和退回显式规则的情况。
3. **复验作业。** 前两条命令省略 `--out` 时只返回内存草稿。指定新目录时输出作业。再用 `sw mate-diagnose` 和 `sw mate-validate` 独立复验。准备新作业不修改已有装配。受管副本编辑仍通过 `sw mate-edit` 处理，须先确认基线有效且补丁可回放。
4. **复核回读。** 用 `sw mate-readback` 核对提交的 job.json 和对应回执。用 `--intent` 提供运动意图，`--motion` 提供按时间排序的实测位姿，`--raw` 补充原始读数。三项输入均可选。阶段或几何绑定不明的补充读数须标明其局限。[回读说明](examples/sw/mates/readback/README.md)介绍绑定、方向与读数差异。先看 `strict_audit` 和 `process`，再看 `comparison`、`findings` 和 `signed_motion`。读数符合某一种解释不能消除严格审计失败、漂移、异常退出或证据缺失。

本版本未启动 CAD。下文按版本保留当时的验证范围。

## 0.12.0 · 从关节、实例与运动要求准备装配

在项目根目录运行 [四杆、导轨和齿轮示例](examples/sw/mates/joints/README.md)。四个入口均使用本地数据。每次写入选择全新目录，先核实输入模型和记录来自同一修订。

| 当下问题 | 命令 | 复核方法 |
|---|---|---|
| 两个实例有哪些可能配合的几何 | `sw mate-scan` | 按实例、装配坐标、方向和尺寸消除歧义。文件名相同也要逐个区分 |
| 关节能否满足指定运动 | `sw mate-build` | 分别提供初始姿态、关节规则和独立运动目标。检查引用绑定、自由度与各输入的有符号增益 |
| 已知哪一项传动或距离需要修正 | `sw mate-repair` | 比对修复前后的运动诊断和显式变更。编辑已有受管装配要同时给出模型目录和实例名称映射 |
| 能否复用已有实例目录 | `sw mate-from-receipt` | 核对原作业、目录、阶段回执及保存和迁移后的文件摘要。绑定结果只适用于核对过的文件集 |

离线修复与原生编辑是两个步骤。先检查 `request.json` 与 `report.json`，再独立校验 `job/job.json`。瞬时自由度和初始速度不能证明全行程正确。机械配合的命令参数、原始读数和带符号的实测响应要分别保存。遇到比例倒序、方向位变化或凸轮对齐变化时，保留原始失败判定，逐轴复核实际运动。

本版公开宿主沿用严格回读。另一个试验构建使用 2023 SP5 自动视口采样，四杆新建及副本编辑均在关闭后报告异常。不能把试验构建的拖动结果视为当前宿主完整通过。下文版本段落记录各阶段当时的验证范围。

## 0.11.0 · 交错轴与径向滚子凸轮

从[双工位样例](examples/sw/mates/radial_train/README.md)开始。用 worm_gear 指定互相垂直、相隔一定距离的两根转轴。radial_cam 从滚子中心半径表生成闭合轮廓，cam_follower 绑定实例的单一外侧壁和滚子圆柱。先核对姿态、支承、相位及各自正方向，再准备作业。

mate-cam-cycle 以凸轮正角为横轴。mate-train-cycle 沿输入方向推演参考凸轮一圈，列出各轴的累计转角和各滑块的位移。该分析只接受单输入、固定转轴与直线导向，核对样点的限距和刚性关系。实际客户端的选面、保存重开、联动、干涉与安全退出仍需验证。

## 0.10.0 · 组合减速、凸轮与直线导轨

按[偏心盘与两级齿轮](examples/sw/mates/cam_train/README.md)依次安装轴承、轴毂和滑块，最后加两个 gear 和一个 cam_follower。用独立运动要求检查初始速度，再用 mate-cam-cycle 计算一圈的理论行程和压力角。示例锁住滚子自转。保留自转时多一个自由度。此版只支持生成圆盘的单外圆柱面，未覆盖样条轮廓。支承、接触分支和原生客户端的验证边界见示例。

[齿轮列生成器](examples/sw/mates/cam_train/bank.py)能生成不同长度的配合计划。单作业最多 192 个零件定义、192 个实例和 512 项展开配合。作业总大小仍为 1 MiB 以内。大型装配只完成离线规模测试。

## 0.9.0 · 从零件实例组合传动

从[双齿条样例](examples/sw/mates/transmission/README.md)开始。先用 discover 请求列出每个实例、初始位姿及机座。mate-catalog 可离线列出已知板件和圆盘的几何。导入零件使用实际 discover 作业的目录。mate-compose 按装配坐标选取实体，生成 mate-prepare 可用的普通装配请求。附加 --intent 会独立核对自由度、传动方向、比例和固联关系，诊断失败时不导出作业。

普通同心保留转动。只有明确要求固定相对角度时才用 concentric_locked。齿轮齿条配合的节圆直径单独定义。由原生求解器确定的运动方向仍须实际测量。新功能仅完成离线验收和编译。旧现场退出异常仍未解决。

## 0.8.0 · 选择 SOLIDWORKS 安装

推荐 SOLIDWORKS 2023 SP5 和 2024 SP4。使用其他正式版本时，构建程序会尝试编译实际所需的接口，并保留会话身份、独占和文件检查。可以先运行以下只读命令。第二条只在已设置目标程序路径时使用。

~~~powershell
python -B -m mechrunbook sw probe
python -B -m mechrunbook sw probe --app "$env:SW_EXE"
~~~

多版本并存时，先确认 `app`、`file_version` 和 `interop_version`。优先选同一安装下的程序、接口库和模板，按[原生构建说明](native/README.md)重新编译。安装探测不启动客户端，`recommended` 表示推荐版本，`metadata_match` 仅比较程序和接口库的年版、服务包。可查看 `exact_version_match` 判断完整版本号是否一致。缺少版本信息时，检查文件属性和注册信息。

可用 [Test-SwBuild.ps1](native/Test-SwBuild.ps1) 对指定安装做五项构建和四杆离线校验。脚本只读本地安装，不启动 CAD。

本版通过 2023 SP5 接口库构建。2024 SP4 已核对部分接口文档和模拟版本元数据，仍需目标安装编译及实测。若原生接口缺失、运行时身份改变或无法读取目标安装的设置，保留错误，停止本次操作。

基于 0.7.0 的后续四杆试验在 2023 SP5 专属视口中实测正转 369.14°、反转 369.08°。在 147.58° 另存，重开后可继续拖到 92.35°。关闭时出现 0xC0000374，整体验收为 ERROR/2。历史记录的 0xC0000005 属于其他试验。普通用户手拖、连续全程干涉和其他机构的实机结果待验证。以下各版本段落记录当时结果。

## 0.7.0 · 用原生配合建立和修改机构

从[单项配合与四个装配示例](examples/sw/mates/README.md)开始。Agent 可给同一份 SLDPRT 分配多个实例，按局部孔轴线和有向平面为每一对实例指定 Mate。可逐项组合、检查可选面和初始自由度。独占[原生宿主](native/mates/README.md)负责实际插入零件、创建配合、重建、保存 SLDASM 和异地重开。初始定位只在插入阶段设置，保存后应由客户端配合求解器维持机构运动。

**四杆实测已停在 ERROR/2。** 0.6.0 完成首次建模和迁移重开，当时视口太小，没有拖动。0.7.0 在受管副本上删除 A 处止推并改用 B 处止推，保存、关闭、迁移只读重开和重建后仍有四个实例、七项配合。专属视口用鼠标消息拖动，曲柄从 90° 依次到约 157.19°、216.53°、289.74°，连杆和摇杆在这些位置符合闭环几何。第三段目标为 345°，误差超过 10° 上限，试验中止。随后退出发生访问冲突。无法确认第三段实际命中了哪个实例，无法据此判定故障原因。未取得普通客户端手拖、整周正反运动和运动后另存重开证据。

### 改一处配合，先看对运动的影响

下面的命令均为离线操作，从源码根目录执行。第一次运行使用全新目录。`mate-patch` 只更改设计表，`mate-diagnose` 以独立的运动意图检查指定姿态。`mate-pick` 检查从 +Z 向下看时，曲柄上一个候选位置是否落在可见材料上。

~~~powershell
$mr = '.\MechRunbook.ps1'
$ex = '.\examples\sw\mates'
& $mr sw mate-patch "$ex\rocker.json" --patch "$ex\extra\rocker-change.json" --out .\revised
& $mr sw mate-diagnose .\revised\request.json --intent "$ex\diagnostics\rocker.json"
& $mr sw mate-pick .\revised\request.json --instance Crank --xy 5 15
& $mr sw mate-diagnose "$ex\extra\gear_pair.json" --intent "$ex\diagnostics\gear.json"
& $mr sw mate-diagnose "$ex\guide.json" --intent "$ex\diagnostics\guide.json"
& $mr sw mate-diagnose "$ex\extra\hub.json" --intent "$ex\extra\hub-intent.json"
~~~

修改后的四杆预期仍有一个瞬时自由度。齿轮、滑台和轴轮只通过离线检查。要看为什么自由度正确仍可能传动错误，可复跑[方向、比率和刚接错位反例](examples/sw/mates/diagnostics/README.md)。

已有受管装配时，将 `$model` 指向包含 RockerDrive.SLDASM、LongBar.SLDPRT 和 ShortBar.SLDPRT 的原包，先从真实回读确认实例名。源码包不含这些文件。`mate-edit` 使用**原设计**与变更单，向新目录复制三件文件，并生成绑定摘要的作业。`mate-validate` 会用板件参数模拟逻辑，无法识别二进制文件中的实际配合。

~~~powershell
& $mr sw mate-edit "$ex\rocker.json" --model $model --names "$ex\extra\rocker-names.json" --patch "$ex\extra\rocker-change.json" --out .\edit-job
& .\native\mates\Build.ps1 -Out .\edit-check
& $mr sw mate-validate .\edit-job\job.json --validator .\edit-check\MateCheck.exe --expect-dof 1 --simulate
~~~

原生写入另需明确授权。详见[副本边界和配合记录](native/mates/README.md)。Python 调用可从 `mechrunbook.sw` 导入 `mate_patch(request, patch)`、`mate_edit(request, model, names, patch, out)`、`mate_diagnose(spec, intent)` 和 `mate_pick(spec, instance, states=..., xy=..., margin=...)`。请求、变更单、名称映射与运动意图均传解析后的字典，文件夹传本地路径。

### 从新零件开始

以下示例只做预检。

~~~powershell
$mr = '.\MechRunbook.ps1'
$ex = '.\examples\sw\mates'
& $mr sw mate-resolve "$ex\discover.json" --catalog "$ex\catalog.json" --mate "$ex\first.json"
& $mr sw mate-list "$ex\rocker.json"
& $mr sw mate-prepare "$ex\rocker.json" --out .\rocker-job
& .\native\mates\Build.ps1 -Out .\bin-check
& $mr sw mate-validate .\rocker-job\job.json --validator .\bin-check\MateCheck.exe --expect-dof 1 --simulate
~~~

## 其他工具

**0.5.0 支持[平面闭环机构](examples/sw/linkage/README.md)。** 曲柄滑块、上支四连杆的装配计划、单点姿态、可交互简图和整周记录校核可各自调用。只看一个角度时无需先建模。仅有 DragAsUI 记录时，工具保留差异并标为“该接口未验证”，实际客户端手拖须另行取证。

~~~powershell
.\MechRunbook.ps1 sw linkage-pose examples/sw/linkage/slider.json --phase 90
.\MechRunbook.ps1 sw linkage-view examples/sw/linkage/rocker.json --out work/rocker-view
~~~

**默认保留机构运动自由度。** [配合设计与手拖验收](examples/sw/motion/README.md)分别提供 `sw motion-plan`、`sw motion-pair` 和 `sw drag-check`。只固定机座，刚接件只相对父件固联。对可动装配，在普通客户端手拖输入时必须正确传动，松手、重建、换目录重开后仍能双向操作，且不会拖散。静态快照必须明确选择并单独命名。未取得完整证据时禁止宣称已验证手拖。使用上面的通用原生宿主建立实体配合。两帧诊断和轨迹回读仍需与对应设计的实际测点相符。

~~~powershell
.\MechRunbook.ps1 sw motion-plan .\examples\sw\motion\rack.json
~~~

**0.3.0 增加 [Adams 求解与 Python 交叉校核](examples/adams/README.md)，接通 [SolidWorks 命令组](examples/sw/README.md)与[原生组件](native/README.md)。** 核心使用 Python 3.12 标准库。只要机构运动和解析校核时可以直接用 Python。需要外部求解时可选 Adams Modeler 2024.1.1。原生建模与装配操作需本地授权安装。MATLAB 不是运行依赖。

**实测边界**　两种机构的 Adams 平面运动学已在本地实算。保留早期单件退出异常和首次装配制件失败的记录。0.6.0 四杆复测时软件正常退出。0.7.0 副本试验发生新的退出异常。其他配合类型、导入件、手拖和全行程干涉仍需实测。不得自动重试、接管用户会话，或把保存成功当作整次执行成功。

在含 `mechrunbook/`、`examples/` 的项目根目录使用 Python 命令。Windows 也可从任意目录用 [MechRunbook.ps1](MechRunbook.ps1) 替代 `python -B -m mechrunbook`，输入输出路径相对调用方解析。启动器优先使用 `MECHRUNBOOK_PYTHON` 指定的受信任 Python 可执行文件，否则查找 PATH 中的 Python 3.12+ 或 Codex 自带解释器。无需管理员权限或全局安装。不同版本的已有求解工件请交由原版本复核。

~~~powershell
.\MechRunbook.ps1 adams tools
.\MechRunbook.ps1 adams build .\examples\adams\slider.json --out .\work\slider-model
.\MechRunbook.ps1 sw tools
.\MechRunbook.ps1 sw probe
.\MechRunbook.ps1 sw part .\examples\sw\plate.json --out .\work\plate
Get-Content -Raw -Encoding UTF8 .\examples\sw\screen.json | .\MechRunbook.ps1 sw screen -
~~~

使用 Windows PowerShell 5.1 的 `powershell.exe -File` 入口时，使用 `--stdin` 代替单个 `-`，避开该宿主的参数解析限制。

## 选一个入口

运行 `python -B -m mechrunbook tools` 可得到 JSON 目录，包括工具用法、机构、参数、单位、可选默认值和判据。下表省略共同前缀 `python -B -m mechrunbook`。

| Agent 当前要回答的问题 | 命令 | 返回内容 |
| --- | --- | --- |
| 只需看 Adams 模型方程 | `adams build examples/adams/rocker.json --out work/model` | 生成 ADM 和 ACF，未求解 |
| 需要外部平面运动学求解 | `adams run examples/adams/slider.json --out work/ad1` | 调用本机已授权的 Adams Solver，保存日志、测量、清单。需无空格 ASCII 路径 |
| 已有一份完整仿真目录，想换公差 | `adams check work/ad1 --tolerance 1 um` | 离线复核原始输出与模型身份，按 Python 解析位移找最大差，无需重跑 Adams |
| 需要发现 SW 工具和输入范围 | `sw tools` | 读取 JSON 目录。输入 `sw --help` 可查看命令行帮助 |
| 已有两列对齐数据，最大差在哪？ | `compare examples/compare.json` | 标准输出直接给出最差点与判据，不写文件 |
| 给定几何的摇杆角能到多少？ | `solve examples/solve.json --out work/s1` | `solved.json`、曲线。无需容差，无合格结论 |
| 现有结果能满足指定限值吗？ | `check work/s1/solved.json --limits examples/limits.json --out work/c1` | `checked.json`、所选曲线，复用现有解 |
| 只看同一个解的四连杆，限值收窄会怎样？ | `check work/s1/solved.json --limits examples/narrow.json --out work/c2` | 只返回 `rocker`，两项均越界 |
| 已有失败判定，能生成报告吗？ | `report work/c2/checked.json --out work/r2` | 生成 `report.html`、`report.json` 与 CSV，保留失败结论 |
| 事先已给齐几何和判据，要一次运行示例批次 | `run examples/batch.json --out work/b1` | 四例报告，两项工况通过，两项工况越界 |

参数和判据使用 UTF-8 JSON。支持标准输入的 JSON 请求可将输入文件名换成 `-`，从标准输入读取一个完整 JSON。原生作业、回执和已求解目录需要本地路径。一次只能从标准输入读一份。引用曲线时传入**主 JSON 文件**及其相邻 CSV，路径相对主文件目录解析。从标准输入传入主 JSON 时，曲线路径相对当前工作目录解析。每次写入都选一个新目录，已存在目录会被拒绝。

每次正常工具调用只在标准输出写一个 JSON。若原生程序异常，先保留完整记录并停止操作。先读 `status`，再按需打开 `artifact` 或 `html`。曲线数据留在 CSV 中。命令行帮助 `--help` 面向人阅读。

| 退出码 | status | Agent 可据此做什么 |
| ---: | --- | --- |
| 0 | `PLANNED` | 生成机械配合计划，尚未验证实物装配 |
| 0 | `OK`、`SOLVED`、`PREPARED`、`VALIDATED` 或 `PASS` | 分别表示查询完成、求解完成、作业准备完成、离线校验完成或所列判据通过 |
| 1 | `FAIL` 或 `INTERFERENCE` | 读取未通过的实际值、单位、限值、比较方向及位置，保留失败证据 |
| 2 | `ERROR` | 查看 `error.message`，检查输入、引用文件、几何与路径。不能据此作出工程判定 |
| 3 | `UNVERIFIED` | 原生结果仍需独立核验，不能作整体验收结论 |

## 直接比较两列数值

[临界通过例](examples/compare-pass.json) 中，第二个点相差 0.005 mm，刚好等于 5 µm 容差。[越界例](examples/compare.json) 把同一观测值改为 10.02 mm，最大差 0.02 mm，返回 `FAIL`。

~~~json
{
  "schema": 1,
  "observed": {"values": [0, 10.005, 20], "unit": "mm"},
  "reference": {"values": [0, 1, 2], "unit": "cm"},
  "tolerance": [5, "um"]
}
~~~

`worst_index` 从零开始，并列时取最早一项。输出的 `observed` 和 `reference` 对应该点，`actual` 是最大绝对误差，按 `actual <= limit` 判定。长度统一为 mm，角度统一为 deg，容差非负。命令行按十进制读入数值，长度换算与相减用十进制计算。可读 `actual_decimal` 和 `limit_decimal` 核对接近边界的数字。rad 换算使用双精度系数。Python API 接受普通数值，需保留完整十进制时可传 `Decimal`。

调用方须确认两列物理量、基准、采样时刻和顺序一致。工具逐项比较，不插值，也不把 359° 与 1° 自动折算为相差 2°。接受 1～250,000 对等长数据，JSON 最大 16 MiB，单值至多 64 位有效数字，输入与标准化结果须在有限浮点范围内。

## 从机构参数取数

[求解示例](examples/solve.json) 的每个工况有唯一 `id`、`mechanism`、`steps` 和 `parameters`。参数写成 `[数字, "单位"]`。长度接受 `um`、`mm`、`cm`、`m`，角度接受 `deg`、`rad`。JSON 不接受重复字段、未知参数、布尔数值或非有限数。

- 工况数量 1～128。`id` 为 1～48 个 ASCII 字母、数字、下划线或连字符，以字母或数字开头，不区分大小写去重。
- 每圈均分 `steps` 段，范围 4～36,000，输出包含 0° 和 360°，共 `steps + 1` 点。整组至多 250,000 点，参数或限值 JSON 最大 1 MiB。
- 内置机构的长度范围为 0.000001～1,000,000,000 mm。按最长杆长的十亿分之一设置几何数值保护量。拒绝尺度比例过大、无法转满一周、奇异或非常接近奇异的配置。判据直接比较未舍入计算值，不额外加入通过余量。
- `solve` 只接受几何、采样及声明的可选参数。判据放在单独的[限值文件](examples/limits.json)中，按精确工况 ID 选择一项或多项，选中的工况要给齐其全部判据。改判据时可以复用相同的解。改几何、偏差或采样密度时要重新求解。

### 曲柄滑块 · slider_crank

曲柄半径 `crank` 为 r，连杆 `rod` 为 L，要求 L 大于 r 且留有几何保护量。滑块在曲柄销右侧，沿通过固定轴的水平导轨运动。相位 θ 自水平正向逆时针计，位移从外止点向内为正。

逐相位对杆长约束二分求解滑块位置。独立解析位移为 `r(1−cos θ) + L − √(L²−r²sin²θ)`，实现对后两项作有理化处理。可选 `bias` 是加在二分解上的恒定合成偏差，默认为 0 mm。CSV 中 `solved_mm`、`observed_mm`、`reference_mm` 和 `abs_error_mm` 分别给出二分解、加入偏差后的值、解析值和绝对误差。`observed_mm` 来自模拟。判据为全体采样点最大绝对误差 ≤ `tolerance`。

### 四连杆 · four_bar

固定轴 O、D 位于 (0,0)、(d,0)。`ground`、`crank`、`coupler`、`rocker` 分别为 d、a、b、c。要求 `d−a > |b−c|` 且 `d+a < b+c`，两项均须留出几何保护量。由曲柄销和 D 为中心的两圆求交，选择活动铰 B 在固定轴连线上方的装配支路。CSV 的 `rocker_deg` 表示从水平正向到 DB 的逆时针角。

曲柄与连杆共线时，OB 长度 u 分别为 b+a、b−a。用 `acos((u²−d²−c²)/(2dc))` 求连续一周的最小角和最大角，并用两圆求交复核相位。判据为最小角 ≥ `min_angle`、最大角 ≤ `max_angle`，限值在 0°～180° 内且下限不大于上限。报告按解析极值判定，即使采样网格没有覆盖峰值也会拦截。

## 示例结果与自测

[四例合成输入](examples/batch.json) 用 `run` 将各自限值放在 `parameters` 中，预期整批退出码为 1。只需要成功例时用 [pass.json](examples/pass.json)，预期退出码为 0。

| 工况 | 计算值 | 判据 | 预期 |
| --- | --- | --- | --- |
| slider-ok | 最大差小于 10⁻¹⁰ mm | ≤ 0.001 mm | PASS |
| slider-bias | 注入偏差后最大差约 0.05 mm | ≤ 0.001 mm | FAIL |
| rocker-ok | 106.068459°～139.685091° | 105°～141° | PASS |
| rocker-narrow | 同一摆角区间 | 107°～139° | FAIL |

~~~sh
python -B -m unittest discover -s tests -v
~~~

自测覆盖运动约束、单位、临界相等、粗采样、反例、非法输入、同一解的重复校核、数据完整性、无覆盖写入及命令行退出码。测试通过只表示程序识别出了预期结果。上述运动学结论没有验证强度、接触力、装配干涉、制造公差或实际样机。

## 独立读取求解结果

已有实际的 Adams 运行目录时，`adams read RUN_DIR` 核对文件和诊断信息，`adams check RUN_DIR --tolerance 0.001 deg` 可单独核验摇杆角度。加 `--out NEW_DIR` 保存逐点差值。滑块可用 mm、um、cm、m。摇杆可用 deg、rad。Python 入口为 `from mechrunbook import adams`，按需调用 `adams.tools()`、`probe()`、`build(case, out)`、`run(case, out)`、`read(folder)` 和 `check(folder, [1,"um"])`。只有 run 启动求解器。外部运行日志可能含路径和许可信息，应留在可信本地环境。

## Python 接口与扩展

~~~python
import json
from pathlib import Path
from mechrunbook import api

def read(name):
    return json.loads(Path("examples", name + ".json").read_text(encoding="utf-8"))

result = api.compare(read("compare-pass"))
solution = api.solve(read("solve"))
angles = solution.curves["rocker"]["rocker_deg"]
normal = api.check(solution, read("limits"))
narrow = api.check(solution, read("narrow"))
print(normal.document["status"], narrow.document["status"])  # PASS FAIL
html = api.report(narrow)
~~~

`api.tools()` 返回能力目录。`api.solve`、`api.check` 和便捷的 `api.run` 返回 `Bundle`，其 `document` 是摘要，`curves` 按工况 ID 保存数列。`api.report` 接收已校核的 Bundle 并返回 HTML 字符串，文件链接约定与命令行一致。需要包含相邻 CSV 和 JSON 的成套报告时使用命令行。API 在内存中工作，调用方应保留原对象，避免手动改写清单。

- 新机构可实现 [Mechanism](mechrunbook/model.py)，在 `registry` 中注册名称、标准单位、求解函数、指标对应的判据和限值验证函数。将同一映射传给 `api.tools`、`api.solve` 和 `api.check`，或传给 `api.run`。见[不改核心添加机构的测试](tests/test_api.py)。命令行只加载默认注册表，输入 JSON 不能导入任意模块。
- 需要比对外部软件曲线时，可由受信任的调用端构造 [Trace](mechrunbook/adapters.py)，调用 `compare_trace(solution, "slider", "reference_mm", trace, [1, "um"])`。必须先核实来源、参数、相位、单位及计算、测量、保存、正常退出四项证据。缺项、失败或数据不匹配会拒绝比较。接口本身既不启动软件，也无法鉴别调用方提供的证明真伪。测试采用合成记录。
- 成套文件中的 `input_sha256` 对解析后的 JSON 按键排序，以紧凑 UTF-8 形式计算，曲线摘要按原始 CSV 字节计算。清单摘要排除自身字段。复用时核对清单和曲线，生成报告前再核对指标、判据、标准化参数、状态及计数。摘要可发现意外改动，不能证明数据来源，也不能识别同步伪造的整套材料。校核和报告不会重新运行机构求解器。

## 许可证

[Mozilla Public License 2.0 (MPL-2.0)](LICENSE)
