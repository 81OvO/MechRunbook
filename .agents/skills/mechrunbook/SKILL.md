---
name: mechrunbook
description: 按需用 MechRunbook、Adams Solver 或 SolidWorks 求机构运动、复核指定工况、比较设计变体或从已有校核生成报告。支持特征树建模、整机模型与改版核验、图纸与实体复核、装配层级与配置、既有实体识别与修订、板件展开与框架、两级斜齿传动与箱体、传动件与轴系模型、多实体与截面建模、几何约束与尺寸驱动、沉孔螺接、图纸联审、预紧开离摩擦疲劳、多工位带件制停、承压桥板联改、导向压头与工件分流、原生图纸读回、三体连接与网格收敛、同步分度与分流、目录件替代与到厂价、制造工序和检修通道、工程图剖面和加工标注、原生摆臂换件、连续实体与装拆路径、三维网格与结构求解、空间机构运动学、多刚体动力学与选型、整机版次、四项复核与依赖失效追踪、空间关节与机械止挡、装配复开与宿主分审、带件连续扫掠、实体应力疲劳和模态复核、冻结记录与首答记分、多轴工序与故障停机审查、接触动力学与循环寿命、六类目录件联动选型、回转件审图与极限尺寸链、盲验记录与交付复核、多模块整机接口与维护审查、设计失败诊断与联动修正、多原理方案生成与优化、原生装配与图纸交付核对、五杆动力学与冲击、连续干涉、锥形探杆有限元、双输入五杆与齿轮传动综合、轴承配合、加工与拆装空间、深沟球轴承的匹配与替代、偏载圆轴与两端支柱校核、整机综合验收、自主装配与验证、参数化实体、STEP 回读、多视图审查、工程资料检索引用、经验复用、整机依赖图、多层刚体装配和复验、工程与课设的多目标截面优化、矩形悬臂梁有限元分析、水平滚珠丝杠轴四类部件联动选型、曲柄滑块、四连杆及 SolidWorks 零件实例、面查找、原生配合、装配重开、环境探测、板件 DXF、装配副本、参数驱动与干涉作业准备。
---

# 按工程问题选择工具

从含 `mechrunbook/` 和 `examples/` 的项目根目录调用 Python 3.12。如果当前版本的能力、参数或单位不清楚，运行 `python -B -m mechrunbook tools` 读取 JSON 目录。按问题选工具，在已有证据足够时直接回答。每次写入选一个新目录，保留原始输入、CSV 和结论。

| 用户要什么 | 可调用的命令，省略前缀 `python -B -m mechrunbook` |
| --- | --- |
| 参数特征树与基准 | 先用 [featuretree](../../../examples/featuretree/README.md) tools 确认参数。按构造顺序定义带基准的机械零件，对照逐步几何、交换实体与原生构建代码。复核发生变更的特征和实体读回。 |
| 几何约束与尺寸驱动 | 先用 [sketchsolve](../../../examples/sketchsolve/README.md) tools 确认参数。用几何关系和尺寸求解草图，检查局部秩与残差。修改约束或参数后，再对照关联特征树重建。 |
| 多实体与截面建模 | 先用 [shapeops](../../../examples/shapeops/README.md) tools 确认参数。用多个截面、路径与实体运算建立复杂部件。重建后核对形体、关键截面和交换文件。 |
| 传动件与轴系模型 | 先用 [driveparts](../../../examples/driveparts/README.md) tools 确认参数。生成有几何约束的传动部件，检查装配基准与齿形。先选建模精度，再核对轴向尺度和几何假设。 |
| 两级斜齿传动与箱体 | 先用 [gearbox](../../../examples/gearbox/README.md) tools 确认参数。由传动参数和安装方式驱动两级斜齿减速器。检查轴距、传动比、支承、壳体和零件清单。 |
| 板件展开与框架 | 先用 [fabrication](../../../examples/fabrication/README.md) tools 确认参数。从板厚、折弯和构件位置生成设计实体、展开或下料清单。对照设计假设复核长度与干涉风险。 |
| 既有实体识别与修订 | 先用 [remodel](../../../examples/remodel/README.md) tools 确认参数。从已有 STEP 识别可用几何引用。遇到多解先消歧，再核对改动前后的实体差异，保留原件。 |
| 装配层级与配置 | 先用 [assemblies](../../../examples/assemblies/README.md) tools 确认参数。用实例层级管理机械装配，检查配置、变更范围、材料清单与实体干涉。按同一输入重建核对。 |
| 图纸与实体复核 | 先用 [shopprints](../../../examples/shopprints/README.md) tools 确认参数。从实体读取几何，对照图纸尺寸、剖面、基准与明细。变更后复核关联和图面冲突。标注要求由设计者提供。 |
| 整机模型与改版核验 | 先用 [modelcheck](../../../examples/modelcheck/README.md) tools 确认参数。跨版核对零件、装配几何、接口与改动范围。使用实际交换文件复核声明和应保留的几何关系。 |
| 螺钉旋入和图纸联改 | 用 [seat](../../../examples/seat/README.md) build、audit、verify 复算孔轴、装配、图纸和 BOM，inspect 检查纸面净距。link 核对同版工位后传载。 |
| 螺接承压和局部开离 | 用 [connection](../../../examples/connection/README.md) solve 和 verify 核对预紧、开离滑移、平衡、网格、周期闭合和损伤，保留未收敛状态。 |
| 四站带件交接 | 用 [transferline](../../../examples/transferline/README.md) run 和 verify 查同步区间、分流、驱动制动与检修。只覆盖指定停机触发。 |
| 联改板厚、行程、工程图和传给结构的载荷 | [bridge](../../../examples/bridge/README.md) 用 build 与 verify 复算剖面和清单，用 transfer 检查版次、安装、故障峰值和传载。inspect 只读原生实录。先读[授权边界](../../../examples/sw/bridge/README.md)，不得自动启机。 |
| 检测工位、导柱、夹爪及分流时序 | [pressline](../../../examples/pressline/README.md) 用 run 与 verify 核压头初触、载荷路径、连续扫掠、制停和检修条件，分别检查名义与故障分支。 |
| 孔板与双支座三维有限元 | [bolster](../../../examples/bolster/README.md) 用 solve、verify 复算 HEX8、位移、应力、振型和收敛，核连接法向拉力与真实受力条件。 |
| 同步分度与分流 | 读[操作说明](../../../examples/cell/README.md)，用 cell run INPUT --out NEW。核对工位重叠、在制品、测量、换型和故障停机。用 cell verify 固定摘要重放。 |
| 目录件替代与到厂价 | 读[操作说明](../../../examples/supply/README.md)，用 supply review INPUT。核对带页码的资料版本与使用条件，必要时用 --package 核原文件。技术通过后才比较有效到厂价。 |
| 制造工序和检修通道 | 读[操作说明](../../../examples/process/README.md)，用 process review INPUT --out NEW。逐项复查工装、过程与尺寸链，以 verify 核对重算结果。工厂能力需另核。 |
| 工程图剖面和加工标注 | 读[操作说明](../../../examples/sheets/README.md)，用 sheets build INPUT --out NEW。先 inspect 选视图，生成 SVG 后逐图查看，再按清单摘要 verify。 |
| 原生摆臂换件 | 读[操作说明](../../../examples/rotary/README.md)，用 rotary review INPUT。先查输入摘要，再以 --package 核本地受控记录。保留原始退出码和所有未验项。 |
| 复核连续实体净空和装拆维修路径 | 读[实体运动](../../../examples/contact/README.md)，用 contact review INPUT 对比路径、交接、角域和工具空间。核实关节与实体版本。预算不足保留未决，有限网格无路不得外推。 |
| 从实体计算位移、应力、反力、模态与变幅疲劳 | 读 [fem3d](../../../examples/fem3d/README.md)，执行 `fem3d tools` 和 `fem3d solve INPUT --out DIR`。先核刚体、世界坐标、力矩参考点、支承和单位。复算用 `fem3d verify DIR --expect-sha256 HEX`，改件用 `fem3d compare`。核对局部加密、失败项与未验项。无载开离模态与准静态接触分开报告。 |
| 多刚体动力学与选型 | 读[多刚体动力学与选型](../../../examples/multibody/README.md)，用 `multibody solve INPUT`，需 NumPy。先复算运动、质量属性、外力和重力，再查功率平衡、候选裕量与失败项。按受体和时刻取六分量载荷，保留参考点、坐标和输入摘要。 |
| 空间机构运动学 | 读[空间机构运动学](../../../examples/spatial/README.md)，用 `spatial solve INPUT`，需 NumPy。先核单位、局部点和初值，再读闭合与目标残差、秩、分支和关节限位。相邻样点速度不能证明连续轨迹安全。 |
| 核对变更后的整机与图纸 | 读[整机复核](../../../examples/machine/integrated.md)，从 `machine tools` 和 `design tools` 查看输入。用 `--previous` 和保留的摘要在新目录复算。核对单位、坐标、版次、实例、证据与失效分支，再逐项检查载荷、关节、连续路径和复开。图中 `sweep_review` 处理带件扫掠，`sweep` 只处理圆盘。不要用局部结论补足整机缺测。 |
| 核对装配复开、迁移与退出 | 用 [reopen](../../../examples/reopen/README.md) 的 `reopen review INPUT --package DIR` 核实副本摘要、同级引用、警告与重建、实体和姿态。检查 open_status 和 host_status，保留每轮退出错误。交换几何和全固定总装不能用于活动验收。 |
| 验证空间转轴和机械限位 | 按 [articulation](../../../examples/articulation/README.md) 运行 `articulation review INPUT`。核相对变换、独立秩、固定机座、槽爪接触、两端连续过推、松开与重建。分开记录程序和真人。 |
| 复查带件运动、全角域和装入路径 | 用 [sweep](../../../examples/sweep/README.md) 的 `sweep review INPUT`。先查安装顺序和整机角域，再按负载状态逐段查工位、地面、工件和自碰。抽样不能覆盖连续运动，预算不足和包络预警须阻断。 |
| 复核实体载荷、疲劳和模态证据 | 用 [structural](../../../examples/structural/README.md) 的 `structural review INPUT`。先对齐版次和工况，再核净载与工具、局部加密和历史失败。保留缺证据与失效项。不得从梁筛选或无阈值结果承诺实物精度。 |
| 回转件审图与极限尺寸链 | 先读[步骤](../../../examples/turning/README.md)。用 `turning build examples/turning/pair.json --out turned`。先核对基准、分段和公差来源。按原摘要用 `turning verify turned --expect-sha256 HASH` 复算。分开报告尺寸极限、现场能力、实际配合与制造放行。 |
| 六类目录件联动选型 | 先读[步骤](../../../examples/catalog/README.md)。用 `catalog review examples/catalog/cell.json`。区分原目录额定点、降额工况和实测。查组合失配、证据缺项、寿命基准和替代件安装条件，技术参考不得作采购承诺。 |
| 接触动力学与循环寿命 | 先读[步骤](../../../examples/impact/README.md)。用 `impact solve examples/impact/stop.json`。先核边界、单位与参数来源。对照解析例，检查能量、收敛、事件、失效与修订，寿命仅限所给载荷谱及材料。 |
| 多轴工序与故障停机审查 | 先读[步骤](../../../examples/cycle/README.md)。用 `cycle run examples/cycle/line.json`。核实工序与实物接口、节拍、滑行、故障和复位。把传感记录与推定信号分开，未经现场验证不得安全放行。 |
| 冻结记录与首答记分 | 先读[步骤](../../../examples/exam/README.md)。用 `exam audit examples/exam/record.json`。先固化工具、脚本、环境和评分准则，再独立取题。核验来源与证据，首答及失败照录，不能用代理替代说明外部真人结果。 |
| 复核盲验记录和设计证据 | 读[盲验说明](../../../examples/blind/README.md)。先冻结通用能力与规则，独立抽取后、设计前用 `blind pin` 登记全量样本。按原摘要用 `blind review` 检查记录并复算，`blind verify` 重建各题交付。保留全部失败。新颖性、原理差异、人员隔离与证据内容另验。 |
| 管理多模块接口、替换、节拍与维护空间 | 读[整机审查](../../../examples/system/README.md)。按整机坐标声明接口与供给池，列明任务、资源、隔离和维护步骤。用 `system review INPUT` 重算原机和各个替换件，查共享超载、任务冲突及扫掠障碍。按独立摘要重算，另核实物隔离与现场节拍。 |
| 诊断设计失败并联动修改多个零件 | 读[诊断与复验](../../../examples/diagnose/README.md)。冻结硬要求和模型，保留观测、失效初版、假设和参数域。先用 `diagnose search INPUT` 追溯失败，比较单项与协同改动，检查新故障和未影响分支。按独立摘要用 `diagnose rebuild` 和 `diagnose verify` 复验设计。区分模型假设、几何重建、实物根因和安全放行。 |
| 从功能需求提出多原理结构，比较尺寸与性能 | 读[方案生成](../../../examples/concept/README.md)。自主确定不同原理、载荷路径、结构、边界与参数域，核算已知点。用 `concept explore INPUT` 生成组合，复核最坏工况、失败项、非支配解和相邻尺寸。工程先核技术安全制造，再查规格、报价和供货。缺价只报技术参考。课设去价择简。 |
| 核对交付包、可动装配、关联图纸与 BOM | 读[交付审查](../../../examples/delivery/README.md)。用 `delivery check INPUT` 比较实测与意图，逐件核对实例、摘要、配合、参数试改、双向运动和迁移位姿。已有受控五杆两轮原件时先离线重审并转换。区分数值一致、原生实测、程序视口拖动与真人手拖。 |
| 校核五杆驱动、冲击、连续净空与探杆受力 | 读[动力学说明](../../../examples/dynamics/README.md)，运行 `dynamics fivebar INPUT`。锁定一组几何与分支，按原始时程重算。区分规定冲击与真实碰撞、采样峰值与整段界、连续二维检查与整机干涉。复核[探杆模型](../../../examples/dynamics/probe.md)、网格、载荷与未决项。 |
| 由轨迹综合双输入五杆和两轴传动 | 读[五杆说明](../../../examples/synthesis/README.md)，运行 `synthesis fivebar INPUT`。保留路径、时间、分支与硬限额。先查整段可达性和奇异裕量，再读闭合残差及两轴齿轮选择。比较备选与未决项。课设全程去价择简，工程须另核安全制造、证据和供货，参考方案不作放行。 |
| 偏载圆轴与两端支柱校核 | 用 `verification span examples/verification/span.json` 复现[示例](../../../examples/verification/span.md)。示例含假设，预期 UNVERIFIED，退出码 3。先核对材料、载荷、循环数与模型适用性，再读数值筛选结果。 |
| 深沟球轴承的匹配与替代 | 用 `verification bearings examples/verification/bearings.json` 复现[示例](../../../examples/verification/bearings.md)。工程模式先核技术约束再核报价和供货。课设模式只在功能合格项中择简。缺少目录数据或上游依据时须核实。 |
| 轴承配合、加工与拆装空间 | 用 `manufacture fit examples/manufacture/fit.json` 复现[示例](../../../examples/manufacture/fit.md)。比较名义与最坏值。复核公差依据、实际刀具、压装受力、剩余游隙和现场障碍。 |
| 交付整机计算、零件、图纸、装配与 BOM | 读[综合验收](../../../examples/design/README.md)。先明确硬指标、输入依据、待定项和验收工况。用 `design run INPUT --out DIR` 与 `design verify DIR --expect-sha256 HASH` 绑定参数与清单，核对每层结果。失败修改在新目录做，检查 requirements_sha256 和变更差异。另行判断未建模部件与实测缺口。 |
| 安排装入顺序、核对耦合运动与干涉 | 读[装配说明](../../../examples/assembly/README.md)，运行 `assembly run INPUT --out DIR` 和 `assembly verify DIR`。先核对设计自由度、约束秩和行程，再看接触、装入阻挡和未检查路径。抽样遗漏风险另行说明。 |
| 自由建模、改尺寸或出零件审查图 | 用 [solid](../../../docs/solid.md) 定义基准、轮廓和特征，用 `solid build INPUT --out DIR` 和 `solid verify DIR` 核对实体与 STEP。用同版输入按[图纸说明](../../../examples/drawing/README.md)运行 `drawing render INPUT --out DIR`、`drawing verify DIR`。检查隐藏轮廓和实际尺寸，分开记录设计注记。需要可选 OCP。 |
| 按工程来源选型、复算或迁移经验 | 读[资料卡](../../../examples/knowledge/README.md)和[经验](../../../examples/knowledge/experience.md)。先查来源和适用边界，再用 `knowledge search` 检索，`resolve` 比较同条件事实，`run` 关联引用和计算，`verify` 重读资料复算。用 `experience` 迁移方法，新项目单独提供输入。人工转录、原始资料、推算和假设分别标注。课设排除报价，工程查报价口径、时效和供货状态。 |
| 组合多级装配、跨模块计算、修正设计与复验 | 读[执行图](../../../examples/machine/graph.md)与[场景](../../../examples/machine/scene.md)。用 `machine tools` 发现操作，`machine run INPUT --out DIR` 后检查每个条件的值、单位、依据和失败原因。用 `--previous DIR` 在新目录复算，`machine verify DIR` 核对整包。禁止暗改硬要求。项目脚本独立验证、隔离留档，通用化另审。 |
| 检查直线行程余量、运动干涉或圆轴疲劳 | 参见[两端余量](../../../examples/verification/clearance.md)和[工程校核](../../../examples/verification/README.md)。用 `verification clearance INPUT` 保留行程并报告接触和缺参。用 `verification sweep INPUT` 检查同步分段直线圆盘轨迹，用 `verification run INPUT` 校核光滑圆轴。 |
| 从任务书自动选实心悬臂截面，失败后迭代 | 先读[设计域和证据](../../../examples/agent/README.md)。用 `agent run INPUT --out DIR`，以初次摘要调用 `agent verify DIR --expect-sha256 HASH`。只有 VERIFIED 才有 STEP、图纸和 BOM。检查原始限值和各轮反馈，区分缺项、预算和候选用尽。 |
| 制作底板或双横板焊件评审图，核对尺寸与 Ra | 先读[制造图](../../../examples/manufacture/README.md)，运行 `manufacture build INPUT --out DIR`、`manufacture verify DIR`，再按清单摘要用 `manufacture inspect DIR MEASUREMENTS`。核对图号、单位、版次和重复件。原生 MR-240 A 另见[受控例](../../../examples/sw/manufacture/README.md)，仅经授权实测。禁止制造放行。 |
| 迭代悬臂截面尺寸，比较质量、刚度与实现方式 | 用 `optimize tools` 查看[两种用途](../../../examples/optimize/README.md)，选 `engineering` 或 `course` 后运行 `optimize solve INPUT --out DIR` 和 `optimize verify DIR`。工程需核查分项成本来源，课设按最简可行方案选择，不用价格。无解时列出未满足的约束。 |
| 计算悬臂梁应力、位移、振型或屈曲 | 用 `fea tools` 了解[矩形梁示例](../../../examples/fea/README.md)，用 `fea solve` 求解和导出，按 `fea verify` 复算 |
| 建立、核对或变型伺服丝杠模组 | 按[伺服轴](../../../examples/sw/axis/README.md)分别调用原生模式或离线 audit.py。检查退出与实际引用，再用[同机构联仿](../../../examples/adams/axis/README.md)核对惯量及反馈 |
| 检查完整装配交付包 | 读[目录检查](../../../examples/sw/package/README.md)。按声明图运行 sw package-index 或 sw package-check。不要将文件一致性当作真实引用重开证明 |
| 试验子装配、丝杠或轴承座图样 | 读[受控原生示例](../../../examples/sw/advanced/README.md)、[运动计划](../../../examples/sw/motion/plan.md)或[离线图样](../../../examples/sw/carrier/README.md)。三者输入独立 |
| 验证机电抗扰能力 | 读[闭环与断控对照](../../../examples/adams/servo/README.md)，核对力方向、反馈延迟和两组时序，复核 CSV 与 REQ |
| 查询实际特征、按实例选面，或编辑已有普通装配的副本 | 先读[专属会话约定](../../../examples/sw/live/README.md)。获准后用 `sw live` 的 query 和 select 核对活动模型。空会话中升级后重新用 inspect 识别副本和面键，再用 batch 或 edit 删建原生配合或换件。原件只读。超时、退出或结果不明时停下并保留记录 |
| 对比插件和外部 COM 耗时 | 用 `sw live-compare --pair` 离线核对同一会话的两份请求和对应回执。提交实机请求须另有授权。分别报告总耗时、操作耗时、重建和调用次数。不得根据模拟数据推断提速 |
| 给定初始位姿和运动要求，缺少关节表 | 读[自动规划说明](../../../examples/sw/mates/planner/README.md)。用 `sw mate-plan`，先检查几何和各输入的独立响应，含应静止的通道。有歧义时按设计给出显式规则 |
| 草稿中有未知配合故障 | 用 `sw mate-autofix` 比对故障、补丁和目标响应。按[双输入示例](../../../examples/sw/mates/independent_axes/README.md)复验。报告搜索边界，保留旧模型 |
| 回读比例、方向、实体或约束与设计不一致 | 读[回读说明](../../../examples/sw/mates/readback/README.md)。用 `sw mate-readback` 对照原始记录。严格审计、退出、位姿和方向证据分别报告，不能从设计增益推断实测成功 |
| 按实例和几何搜索关节，按目标运动准备配合 | 读[关节示例](../../../examples/sw/mates/joints/README.md)，用 `sw mate-scan` 查候选，以 `sw mate-build` 结合规则与独立运动目标。歧义时补充几何条件 |
| 局部修复配合或复用可信回执 | `sw mate-repair` 生成修订作业或准备受管副本，`sw mate-from-receipt` 绑定已有零件和目录。核对输入摘要、保留项及改动项，区分离线准备和实际修改 |
| 组装零件、查找几何面或添加原生 Mate | 先读[零件实例与配合](../../../examples/sw/mates/README.md)。用 sw mate-add 逐件、逐项建立请求，sw mate-resolve 检查候选面，sw mate-prepare 准备受控零件集，sw mate-validate 核对设计自由度 |
| 只看某一曲柄角、交互简图、闭环配合或联动记录 | 按需选 `sw linkage-pose`、`sw linkage-view`、`sw linkage-plan` 或 `sw linkage-check`。见[独立调用示例](../../../examples/sw/linkage/README.md) |
| 需要准备 SolidWorks 作业或了解可用范围 | `sw tools` 返回工具目录，`sw probe` 只读本机元数据。查看[作业示例](../../../examples/sw/README.md) |
| 只需板件截面或数值 | `sw part examples/sw/plate.json --out work/plate`，读取 DXF、面积、体积和质心 |
| 仅检查两组包围盒在指定位置是否重叠 | `sw screen examples/sw/screen.json`，不依赖原生文档 |
| 手上已有对齐的观测与参考数列 | `compare -`，见 `examples/compare.json`。无须机构、解文件或输出目录，`worst_index` 从零开始。先确认采样顺序、基准和物理量一致 |
| 只看运动曲线、极值或峰值相位 | `solve examples/solve.json --out work/s1`，可只提交一个工况，无须限值 |
| 已有求解结果，只核对某个工况 | `check work/s1/solved.json --limits examples/narrow.json --out work/c1`，限值文件仅列所选 id |
| 从已有判定出报告 | `report work/c1/checked.json --out work/r1`，保留原判定 |
| 确实需要一次完成给定的多例验收 | `run examples/batch.json --out work/b1` |

示例路径仅演示调用。实际调用采用当前任务的输入、单位、工况和约束。可用 `-` 从标准输入传入一个 JSON。复用文件时保留其相邻数据和相对路径。曲线留在文件中，优先从标准输出的结构化摘要读取结论和证据位置。

## Adams Controls 与 Simulink

先读[端口配置和接口约定](../../../examples/adams/controls/README.md)。`adams controls-check MODEL.adm CONFIG.json` 只核对声明。PINPUT 列表号和 VARIABLE 编号分别读取。另获授权的真实联仿完成后加 `--msg RUN.msg` 检查错误与结束标记。用同一作业的输入、回传力、REQ、时序和两端退出证据核验。仅有 OK、完成曲线或退出码 0 都不足以放行。禁止复用仍在执行的进程或自动重发结果未知的调用。

## Adams 与 Python

用 `sw probe` 检查所有登记的安装，或用 `sw probe --app EXE` 选定一个。2023 SP5 和 2024 SP4 为推荐版本，其他正式版本也可以尝试。区分安装信息、接口库编译和真实验收。

使用 `adams tools` 查看模型参数，`adams probe` 核对本机启动器。只要模型就选 `adams build`。确认需要实际外部求解且已有授权时，用 `adams run CASE --out NEW_DIR`。只接受参数化的曲柄滑块或上支四连杆，定长约束不含连杆惯性。不要把运动学结论扩展到载荷、应力或动力学。

已有完整日志和原始 REQ 时，直接用 `adams read RUN_DIR` 或 `adams check RUN_DIR --tolerance VALUE UNIT`。核对工况、单位、采样、相位、软件版本和证据摘要。公差沿用给定值。找最差点时读 `actual`、`phase_deg` 和 `time_s`。保留越界，勿改写原结果。参见[示例](../../../examples/adams/README.md)。

## 可动机构的交付要求

默认交付可在普通 SolidWorks 客户端原生手拖的机构。只固定机座，刚接组内部保持相对位姿。运动副须有实际机械配合和必要行程限位，防止松脱、意外自由度及过约束。禁止将整机固定、锁定转动、恒定行程或相位、宏播放、外部纠偏作为手拖替代。静态快照需要明确请求、单独的 `_snapshot` 名称和目录，并保留可动主件。

- 需要实际装配时，先把每件的文件、实例、初始坐标系和两侧局部几何写清。按[原生宿主要求](../../../native/mates/README.md)处理 discover 与 assemble。可从双层摇臂学习如何用同心、端面和相位基准限定刚接组。转轴留转动，滑台导向防转，按实际行程加限位。试配有歧义必须停下查面，禁止退化成锁定。只按设计指定 --expect-dof，不能为通过检查把多出的自由度当成设计值。
- [按装配坐标组装](../../../examples/sw/mates/transmission/README.md)时，用 sw mate-catalog 查看板件几何，导入件使用匹配的 discover 回执。用 sw mate-compose 和独立 --intent 选取实例、筛查自由度与比例。只有轴毂确须同转时才锁转。先建立导轨和轴承，再添加齿轮齿条配合。未核实实际方向前只报告名义值。
- [交错轴与径向凸轮](../../../examples/sw/mates/radial_train/README.md)按各自的正轴约定设置 worm_gear。核对支承、径向导向、滚子半径和 cam_path 所属实例。用 mate-train-cycle 查看单输入下各轴和滑块的同步位移，另查停歇、反向和限距。实际动力学、干涉及手拖仍需另验。
- [偏心盘与多级传动](../../../examples/sw/mates/cam_train/README.md)先建立支承和导向，再添加齿轮和 cam_follower。确认初姿独立运动要求后，用 sw mate-cam-cycle 查看单个接触副的理想位移和压力角。明确滚子自转是否锁住。样条轮廓、整机干涉、真实接触与手拖需另验。
- 需要改配合时，用 `sw mate-patch` 生成新设计，再用 `sw mate-diagnose` 检查独立运动意图。核对实际 Name2、原配合和初始位姿后，用 `sw mate-edit` 准备受管装配副本。`PREPARED` 只说明文件已暂存。详见[指南](../../../GUIDE.md)。
- `sw mate-pick` 可检查正投影遮挡。每段按实测姿态重新选点，并在客户端确认命中目标实例。不要从投影推断已选中。历史四杆试验发生退出异常，普通手拖与全行程干涉尚未验收。保留初始故障和关闭故障，未经明确恢复授权不得重试。
- sw mate-list 只列请求。原生配合和持久面身份看实际回读文件。sw mate-execute 会启动客户端，遇到先前异常停测须先取得新的明确恢复授权。sw mate-audit 在离线状态下可回查实例、文件、配合、姿态、重开与退出。手拖结果单独验证。
- 依据设计列清输入、各级传动、输出、刚接组、许可行程和公差。先判断[模板适用范围](../../../examples/sw/motion/README.md)。适用时用 `sw motion-plan` 生成计划。其他拓扑需要相应的机械配合与独立运动关系校核，不可用固定件代替。
- 两帧即可用 `sw motion-pair` 排查。真实交付要在普通客户端拖动输入，另用几何测点复核矩阵。所有从动件逐步核对，含正反拖动、限位、松手、重建、非零位保存、完整复制到另一目录、关闭原件后异地重开再测试、回位及漂移检查。检查引用、配合错误、实测自由度和未约束件。用 `sw drag-check` 读回有来源的记录。
- 仅有 DragAsUI 等接口记录时，显式标记 `source=drag_api`。读 `record_status` 和残差，说明“该接口未验证”。接口失败不能据以断言普通客户端无法拖动。单独核验获准专属视口的部件命中、按下、移动、松开及重建，区分鼠标消息、人工拖动和 API。只比较位置会遗漏纯转动。不同修订的片段分别报告。
- API 返回成功、无干涉、最终回原位、宏驱动、全静止时比例误差为零均不足。记录和模型出现矛盾时分别核查采集时机与配合。不得自动补位置或掩盖失败。模拟、未实测、证据不足均明示，检查通过的离线记录仍为 `UNVERIFIED`。原生实测条件仍受下节约束。

## SolidWorks 使用边界

`sw manifest` 只哈希点名的文件。准备 `inspect`、`drive`、`rebuild` 或 `interference` 时，先确认输入清单来自可信来源。只处理新目录内的副本，保留原工位顺序和回位。发现摘要变化应核对来源。避免为消除错误重签清单。

`PREPARED` 和 `VALIDATED` 只表示离线工件准备或校验完成。`available` 仅反映检测到的安装文件。判断原生结果须另有隔离环境、实机授权、实际测量和退出证据。包围盒通过的结论仅覆盖给定平移采样。

`sw validate` 校验作业，`sw audit` 复核原生回执，`sw isolation-test` 只测试非 CAD 进程。实际运行需满足[专属执行条件](../../../native/README.md)。原生实测曾在完成零件保存重开后退出异常。未经明确授权不得启动，发现已有会话或异常立即停止，禁止重试。单独记录计算、测量、保存重开、文档清空、退出、事件和设置。退出码 3 表示未核验，1 也可能是实体干涉。不得将组件完成或退出码 0 当成工程放行。

## 独立梁有限元

先核对[模型与单位](../../../examples/fea/METHOD.md)。仅适用于 +Z 等截面矩形悬臂梁，Z = 0 固支。用 `fea solve INPUT --out NEW_DIR` 导出并用 `fea verify NEW_DIR` 复算。分别报告端部横力下的挠度与名义弯应力、空载振型、独立轴压下的失稳形态和屈曲系数。说明方向、网格误差和 `warnings`。`SOLVED` 只表示数值校验通过。真实宿主、局部应力与实物承载能力需分别取证。

## 水平轴工程计算和组合选型

用 `sizing tools` 查看入口。先核对[工况、单位和目录](../../../examples/sizing/README.md)。在全新目录执行 `sizing select INPUT --out NEW_DIR`，再用 `sizing verify NEW_DIR` 复算。优先说明工况和假设，列出推荐组合及最小裕量，解释被淘汰的约束。有效但无可行组合返回 1，输入或文件错误返回 2。演示目录仅供初筛，不可作为采购依据。

## 如何处理反馈

- 已有结果与问题使用相同机构、尺寸、偏差和采样时，可直接复核。只改变限值时复用原解并标明判据来源，不能为通过而自行放宽限值。用户仅要求解释失败时，给出超差量、相位和对应约束即可。
- 获准探索设计时，按约束选择可调尺寸。只为改变了物理输入或采样的工况生成新解，保留原例以便比较。说明哪些量保持不变、为何选择该变体、哪些限制仍未检查。若没有可行改动，报告冲突与证据。
- `SOLVED` 表示有计算值。退出码 1 表示有越界，仍应读取失败详情。退出码 2 表示调用或输入错误，检查 `error.message`。报告生成成功不改变失败判定。单项通过只覆盖所列模型和判据。
- 上述四组可用 `--expect-sha256 HEX` 核原始请求字节。退出码 3 为未验证。退出码 2 也可能来自宿主异常，须保留功能和宿主两项。
- 区分合成偏差、解析值、离线数值解与实机测量。外部软件的调用、写入和退出都要有相应授权与证据，不能从离线结果推断已完成。
