# MechRunbook

[English](README.en.md) · [第一次运行](#第一次运行) · [Agent Skill](.agents/skills/mechrunbook/SKILL.md) · [完整指南](GUIDE.md) · [MPL-2.0](LICENSE)

**让 AI Agent 和工程师用 Python 复算机械设计。** 给出路径、尺寸和工况，查看哪些机构能走完轨迹，哪些会失败，差多少。Agent 选择检查项、判断是否需要修改，MechRunbook 通过 JSON 命令行或 Python API 返回计算依据。

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/demo/fivebar.svg">
  <img alt="五杆机构 G001 在 3.6 秒内走完闭合路径，右侧同步显示两支曲柄的角度。8 组中 4 组符合筛选条件，整机未验证。" src="docs/demo/fivebar-motion.svg" width="100%">
</picture>

**只差 21.74 µm，能走完吗？** 图中是通过筛选的 G001。换成 G003，右侧两杆伸直只有 92 mm，到第二个目标点却要 92.02174 mm。这个点到不了。[看输入](examples/synthesis/fivebar.json) · [看静图](docs/demo/fivebar.svg) · [复算五杆](#让-agent-复算五杆)

## 第一次运行

首次比较用 **Python 3.12**，无需 CAD 或第三方 Python 包。已解压[预发行源码](https://github.com/81OvO/MechRunbook/releases)的读者可以直接在含 `mechrunbook/` 和 `examples/` 的目录执行第三行。用 Git 获取完整仓库可执行以下三行。

~~~sh
git clone https://github.com/81OvO/MechRunbook.git
cd MechRunbook
python -B -m mechrunbook compare examples/compare-pass.json
~~~

[第一组数据](examples/compare-pass.json)的最大偏差正好等于 5 µm 限值。再试一次越界的情况。

~~~sh
python -B -m mechrunbook compare examples/compare.json
~~~

| 输入 | 最大偏差 `actual` | 限值 `limit` | `status` | 退出码 |
| --- | ---: | ---: | --- | ---: |
| [compare-pass.json](examples/compare-pass.json) | 0.005 mm | 0.005 mm | PASS | 0 |
| [compare.json](examples/compare.json) | 0.020 mm | 0.005 mm | FAIL | 1 |

两次最差点都在第二项（`worst_index = 1`）。工具把厘米参考值换算到毫米。比较前仍要确认物理量、基准、采样时刻和顺序一致。

## 让 Agent 复算五杆

在完整仓库中打开你的 Agent，让它读取 [SKILL.md](.agents/skills/mechrunbook/SKILL.md)。技能目录本身不含求解器和样例。可以直接提问。

> 只做离线计算。用仓库的五杆示例筛选 8 组几何，指出 G003 在哪里失败，用两杆长度验算。给出推荐方案、运行命令和仍需验证的项目。

~~~sh
python -B -m mechrunbook synthesis fivebar examples/synthesis/fivebar.json
~~~

- **手算 G003。** 右机架铰点在 (100, 0) mm，第一段终点在 (38, 68) mm。所需距离为 √(62² + 68²) ≈ 92.0217366 mm，超过 32 + 60 mm。JSON 在 `candidates` 中记录 `unreachable` 和位置。
- **复核 G001。** 两侧均用 32 mm 曲柄和 80 mm 连杆。4 组进入 `technical_matches`，`selected` 为 G001。图中两条曲线对应左右曲柄，49 帧来自同一个合成算例。[计算方法和复算示例](examples/synthesis/README.md) · [制图源码](docs/demo/render.py)
- **读懂退出码。** `screening_status = PASS` 只覆盖本次筛选。输入含假设，碰撞、动态载荷、强度、制造、安全和实物仍待核验。整体 `status = UNVERIFIED`，预期退出码为 `3`。未启动 CAD。

在项目根目录运行 `python -B docs/demo/render.py` 可用包内的求解器、算例和制图脚本重新生成两幅 SVG。

## 继续试用

[按问题选择工具](#按问题选择工具) · [生成 HTML 报告](#看一份完整报告) · [验证范围](#验证范围) · [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md)

| 想确认什么 | 从这里开始 |
| --- | --- |
| 怎样保留构造、基准和孔特征的顺序，核对改版实体？ | [参数特征树与基准](examples/featuretree/README.md) · featuretree tools |
| 草图还剩几个自由度，哪些尺寸引起冲突？ | [几何约束与尺寸驱动](examples/sketchsolve/README.md) · sketchsolve tools |
| 如何查验派生实体、扫掠路径与截面过渡？ | [多实体与截面建模](examples/shapeops/README.md) · shapeops tools |
| 齿轮旋向、轴肩、孔位与支承件怎样复核？ | [传动件与轴系模型](examples/driveparts/README.md) · driveparts tools |
| 改齿数和安装方式后，箱体、轴孔和支承如何更新？ | [两级斜齿传动与箱体](examples/gearbox/README.md) · gearbox tools |
| 改折弯半径和框架外廓，展开及下料长度怎样变化？ | [板件展开与框架](examples/fabrication/README.md) · fabrication tools |
| 没有原特征树，如何定位修改并验证其余几何？ | [既有实体识别与修订](examples/remodel/README.md) · remodel tools |
| 换件或切换配置后，哪些实例、接口和碰撞对会受影响？ | [装配层级与配置](examples/assemblies/README.md) · assemblies tools |
| 剖面、尺寸和明细能否追溯到当前版实体？ | [图纸与实体复核](examples/shopprints/README.md) · shopprints tools |
| 如何独立核对装配实物几何和改版承诺？ | [整机模型与改版核验](examples/modelcheck/README.md) · modelcheck tools |
| 沉孔改深后螺钉够长吗，图纸是否跟着改了？ | [螺接工装与自动审图](examples/seat/README.md) · seat build 与 audit |
| 预紧后哪里会开离或滑移？ | [三维接触和循环疲劳](examples/connection/README.md) · connection solve |
| 带件交接、制停或其他站同时动作时会干涉吗？ | [四站连续运动及驱动校核](examples/transferline/README.md) · transferline run |
| 改板厚后，图纸、行程和传给结构的载荷是否一致？ | [桥板联改](examples/bridge/README.md) · [受控原生设计](examples/sw/bridge/README.md) |
| 送料会撞导柱吗，异常升压如何处理？ | [检测与分流](examples/pressline/README.md) · pressline run INPUT |
| 支座界面会被拉开吗，网格加密后结果如何？ | [三体有限元](examples/bolster/README.md) · bolster solve INPUT |
| 多工位节拍能否兑现，异常时如何追溯在制品？ | [同步分度与分流](examples/cell/README.md) · cell run INPUT --out NEW |
| 候选能否替换，有效报价覆盖了哪些成本？ | [目录件替代与到厂价](examples/supply/README.md) · supply review INPUT |
| 刀具与量具够得着吗，检修和装拆有无障碍？ | [制造工序和检修通道](examples/process/README.md) · process review INPUT --out NEW |
| 图纸是否对应同一实体，剖面和尺寸如何复核？ | [工程图剖面和加工标注](examples/sheets/README.md) · sheets build INPUT --out NEW |
| 原生换件后配合和止挡是否仍有效？ | [原生摆臂换件](examples/rotary/README.md) · rotary review INPUT |
| 两个采样点之间会相交吗，工具如何绕障？ | [连续实体与装拆](examples/contact/README.md) · contact review INPUT |
| 如何求实体应力、振型或疲劳？ | [三维有限元](examples/fem3d/README.md) · [结构证据复核](examples/structural/README.md) |
| 各关节要多大驱动力，载荷怎样传到支承？ | [多刚体动力学与选型](examples/multibody/README.md) · `multibody solve INPUT`，需 NumPy |
| 闭环机构能沿所选分支到达目标位姿吗？ | [空间机构运动学](examples/spatial/README.md) · `spatial solve INPUT`，需 NumPy |
| 修改尺寸后，哪些检查必须重算？ | [诊断失败并修正设计](#诊断失败并联动修正设计) · [回转件尺寸链](#回转件审图与极限尺寸链) |
| 电机和减速机能否满足同一工况？ | [六类目录件选型](#六类目录件联动选型) · [故障停机](#多轴工序与故障停机审查) |
| 如何检验变形和间隙？ | [悬臂梁有限元](examples/fea/README.md) · [五杆动力学与干涉](#五杆动力学连续干涉与探杆有限元) |
| 怎样把装配意图交给 CAD？ | [离线推断配合](#从运动目标推断配合) · [SOLIDWORKS](examples/sw/live/README.md) · [Adams](examples/adams/README.md) |

用 [reopen](examples/reopen/README.md) 分开核验装配打开、异目录复开和宿主退出。用 [articulation](examples/articulation/README.md) 从空间位姿复核自由度与双向止挡。用 [sweep](examples/sweep/README.md) 检查关节角域、带件连续路径和装入顺序。用 [structural](examples/structural/README.md) 复算载荷、局部应力、疲劳与模态证据，追查改件后的过期结果。

**v0.68.0 预发行版** · 部分几何功能可选 OCP。原生集成另需授权软件和独立会话。SOLIDWORKS 曾在退出时异常，请先读[验证范围](#验证范围)。计算结果不构成制造或安全放行。

用[整机复核](examples/machine/integrated.md)把改动传到装配、图纸和四项复核。先看哪些结果失效，再看复算后的整机结论。

## 看一份完整报告

~~~sh
python -B -m mechrunbook run examples/batch.json --out work/demo
~~~

打开 `work/demo/report.html`，可查看曲线、限值和最差点。[四个合成工况](examples/batch.json)中，滑块偏差和摇杆角度范围各有一个越界例。预期 **2 PASS、2 FAIL**，整批退出码为 `1`。再次运行请换用新目录，工具会拒绝覆盖已有结果。

## 按问题选择工具

交给 Agent 时，先让它阅读 [SKILL.md](.agents/skills/mechrunbook/SKILL.md)。下面是一条可以直接交给它的请求。

> 只做离线计算。用仓库里的曲柄滑块示例，求曲柄转到 90° 时的滑块位移，给出单位和命令，说明这个结果能验证什么。

~~~sh
python -B -m mechrunbook sw linkage-pose examples/sw/linkage/slider.json --phase 90
~~~

[这组参数](examples/sw/linkage/slider.json)返回 **28.1754 mm**。这里的 `SOLVED` 表示位姿已算出，`cad_started` 和 `motion_verified` 都是 `false`。

下表省略共同前缀 `python -B -m mechrunbook`。Windows 也可使用 [MechRunbook.ps1](MechRunbook.ps1)。

| 目标 | 入口 | 示例与说明 |
| --- | --- | --- |
| 发现可用能力和参数 | `tools`、`sw tools`、`adams tools` | [命令与 Python API](GUIDE.md) |
| 求曲柄滑块位移或四连杆摆角 | `solve` | [机构参数](examples/solve.json) |
| 复用已有解，试验新限值 | `check` | [原限值](examples/limits.json) · [收窄限值](examples/narrow.json) |
| 将已有判定导出为 HTML 和 CSV | `report` | [报告和文件约定](GUIDE.md) |
| 绘制可交互的机构简图 | `sw linkage-view` | [平面连杆](examples/sw/linkage/README.md) |
| 推断配合、诊断并修复装配请求 | `sw mate-plan`、`sw mate-autofix` | [双输入与局部修复](examples/sw/mates/independent_axes/README.md) |
| 对照原生回读与带符号运动 | `sw mate-readback` | [回读规则与证据要求](examples/sw/mates/readback/README.md) |
| 匹配实例、几何和关节 | `sw mate-scan`、`sw mate-build` | [四杆与导轨](examples/sw/mates/joints/README.md) |
| 修复配合请求、复用已有几何目录 | `sw mate-repair`、`sw mate-from-receipt` | [传动修复与目录绑定](examples/sw/mates/joints/README.md) |
| 组合交错轴与径向凸轮 | `sw mate-compose`、`sw mate-train-cycle` | [双工位直动机构](examples/sw/mates/radial_train/README.md) |
| 求偏心盘凸轮的行程与压力角 | `sw mate-compose`、`sw mate-cam-cycle` | [两级齿轮与凸轮](examples/sw/mates/cam_train/README.md) |
| 按轴线、端面和直边组合配合 | `sw mate-catalog`、`sw mate-compose` | [双齿条传动](examples/sw/mates/transmission/README.md) |
| 编辑装配副本、检查选点和传动关系 | `sw mate-patch`、`sw mate-edit`、`sw mate-pick`、`sw mate-diagnose` | [使用指南](GUIDE.md) · [错误传动示例](examples/sw/mates/diagnostics/README.md) |
| 检查配合、自由度与联动证据 | `sw mate-list`、`sw drag-check` | [装配示例](examples/sw/mates/README.md) · [运动验收](examples/sw/motion/README.md) |
| 生成 Adams 模型或复核已有求解结果 | `adams build`、`adams check` | [Adams 示例](examples/adams/README.md) |

## 从运动目标推断配合

装配里有两个独立输入。转动输入臂时，指针应反向转动 1.5 倍。推滑台时，指针应保持静止。提供几何、初始位姿和运动目标即可离线规划，无需预写关节表。

~~~sh
python -B -m mechrunbook sw mate-plan examples/sw/mates/independent_axes/discover.json --intent examples/sw/mates/independent_axes/intent.json --out work/two-inputs
python -B -m mechrunbook sw mate-autofix examples/sw/mates/independent_axes/damaged.json --intent examples/sw/mates/independent_axes/intent.json --out work/two-fixed
python -B -m mechrunbook sw mate-diagnose work/two-fixed/request.json --intent examples/sw/mates/independent_axes/intent.json
~~~

第一条命令为 4 个实例规划 8 项配合。第二条从另一份损坏的装配请求出发，补齐一项导向约束并修正一项齿轮配合。第三条应返回 `OK`。检查 `responses` 中指针的增益 `[-1.5, 0]`，复核两个输入是否互相独立。

[双输入示例](examples/sw/mates/independent_axes/README.md) · [自动规划和修复的适用范围](examples/sw/mates/planner/README.md) · [原生配合回读复核](examples/sw/mates/readback/README.md)

规划器只检查给定姿态下的瞬时运动。凸轮、蜗杆及齿条传动仍需用 `sw mate-compose` 等工具明确指定连接关系。几何有歧义或预期运动超出搜索范围时，请核实候选实体，再使用下方显式规则。

## 根据几何和运动目标准备配合

例如，四杆机构有三个实例共用同一个长杆文件。下面两条命令先查找机架与曲柄的候选几何，再按独立的运动目标准备整套配合。均可离线运行。

~~~sh
python -B -m mechrunbook sw mate-scan examples/sw/mates/joints/rocker-discover.json --between Base Crank
python -B -m mechrunbook sw mate-build examples/sw/mates/joints/rocker-discover.json --rules examples/sw/mates/joints/rocker-rules.json --intent examples/sw/mates/joints/rocker-intent.json --out work/rocker-demo
~~~

预期为 4 个实例、7 项配合、1 个瞬时自由度。在新建的 `work/rocker-demo` 中查看 `report.json` 和 `job/job.json`。再次运行请换一个新目录。`PREPARED` 表示作业已准备好，打开原生装配和拖动需要另行验证。见[选面、传动方向与副本修复](examples/sw/mates/joints/README.md)。

## 在 SOLIDWORKS 中检查和编辑装配

[`sw live`](examples/sw/live/README.md) 通过本机管道与 C# 插件通信。Agent 可重复查询当前零件或装配的特征、实例和面，核对选择，或在隔离副本上检查普通平级装配、换件和删建配合。配合由 SOLIDWORKS 原生 API 创建，副本不需要随附执行插件。

先用 `python -B -m mechrunbook sw tools` 查看入口。Windows 上可[离线编译并测试管道](native/addin/IPC.md)。实机调用必须另获授权并使用专属空会话。[同负载对照](examples/sw/live/README.md)用 `sw live-compare` 离线比较插件与外部 COM 的回执。升级后请重新 `inspect` 获取面键。实测构建在 2023 SP5 上完成原生配合编辑、同几何换件及同负载计时。另一独立会话在未加载本插件时用原生拖动 API 驱动四杆并保存重开。**退出仍可能异常。** 未验证人工手拖、通用提速、异形换件或 2024 SP4。

## 在 Adams Controls 和 Simulink 之间传递信号

[联仿适配与合成示例](examples/adams/controls/README.md)提供可配置的 AEI 接口和 Level-2 MATLAB S-Function。先用 `adams controls-check MODEL.adm CONFIG.json` 核对变量名、编号和顺序。输入列表编号来自模型的 PINPUT 声明。运行后可追加 `--msg RUN.msg` 查找求解器错误，即使 MATLAB 退出码为零也要检查。

在独立的 Adams 2020 和 MATLAB R2024b 案例中，显式传入正确的输入列表编号消除了 PINPUT/0 报错。小车示例已在 Adams 2024.1.1 和 MATLAB R2026b 上测试，使用前请重新编译。三参数调用保留原交换方式，示例传入第四参数 200 启用细分。联仿需另备匹配的授权软件和接口，本包不含厂商组件。

## 从平面轨迹综合双输入五杆与齿轮传动

给出路径点、每段时间、可选尺寸和电机限值。联合筛选两侧曲柄、连杆、肘形与独立传动，核对闭环正解、整段奇异裕量和电机行程。可从淘汰原因追溯需要调整的设计变量。

~~~sh
python -B -m mechrunbook synthesis fivebar examples/synthesis/fivebar.json
~~~

[示例与复算](examples/synthesis/README.md) 中 8 组几何有 4 组通过数值筛选。输入含假设，整体为 UNVERIFIED，退出码 3。碰撞、动态载荷与制造另验。

## 五杆动力学、连续干涉与探杆有限元

从一组几何和原始轨迹复算两轴加速度、惯性与驱动转矩。在冲击峰值处补算姿态，用整个时程的载荷包络校核锥形探杆。分别检查末端、曲柄与连杆对固定圆柱的连续净空。

~~~sh
python -B -m mechrunbook dynamics fivebar examples/dynamics/fivebar.json
~~~

[示例与复算](examples/dynamics/README.md) 中的假设输入返回 UNVERIFIED，退出码 3。区分采样峰值、整段上界和未决区间。探杆采用静力有限元，冲击为给定力脉冲。

## 诊断失败并联动修正设计

保留原验收标准，沿整机计算图追踪失败。比较单项和协同改动，列出二次故障及可行的最小改动集。首选方案重算全部分支。可选 OCP 重建修正前后的装配、零件、图纸和 BOM，并按清单逐件复验。

~~~sh
python -B -m mechrunbook diagnose search examples/diagnose/study.json
~~~

[滑块示例和复算步骤](examples/diagnose/README.md)说明如何保留失败证据并锁定版本。示例修正了模型内的行程末端不足，结果 UNVERIFIED，退出码 3。实物根因和安全性仍需另验。

## 多原理方案生成与优化

从功能需求出发，由外部 Agent 提出不同原理、结构和可调尺寸。工具穷举各族组合，按同一组工况和功能、安全、制造限值筛选，比较最坏性能、复杂度和邻近尺寸的影响。保留失败组合和选择依据。

~~~sh
python -B -m mechrunbook concept explore examples/concept/course.json
python -B -m mechrunbook concept explore examples/concept/engineering.json
~~~

[两种模式的示例](examples/concept/README.md)均返回 UNVERIFIED，退出码 3。课设去价择简。工程示例缺少报价，只提供技术参考。公式、来源和实物性能仍需独立核实。

## 回转件审图与极限尺寸链

对照阶梯轴和通孔套的同一份分段尺寸定义，检查直径间隙、轴向尺寸链、刀具和量具可达性。用可选 OCP 生成 STEP、剖视图和检验计划，按原摘要复验。工艺能力由调用者给出，审图结果不能代替工厂确认或制造放行。

~~~sh
python -B -m mechrunbook turning tools
python -B -m mechrunbook turning build examples/turning/pair.json --out turned
~~~

[输入、示例与复核](examples/turning/README.md)

## 六类目录件联动选型

用有出处的规格和运行工况筛查电机、减速机、轴承、导轨、气缸与紧固件。比较配套型号、安装接口、降额裕量、寿命和替代组合。核对资料适用条件后再解释 BOM，工程缺少安全或制造证据时只作技术参考，课设去价择简。

~~~sh
python -B -m mechrunbook catalog tools
python -B -m mechrunbook catalog review examples/catalog/cell.json
~~~

[输入、示例与复核](examples/catalog/README.md)

## 接触动力学与循环寿命

计算直线运动件的载荷、摩擦、接触压缩和回弹。用能量收支和步长减半检查时程，按每次载荷循环估算损伤。材料曲线、边界和实测校准决定结论适用范围。

~~~sh
python -B -m mechrunbook impact tools
python -B -m mechrunbook impact solve examples/impact/stop.json
~~~

[输入、示例与复核](examples/impact/README.md)

## 多轴工序与故障停机审查

按事件还原行程、作业顺序和并发资源。注入停机或防护异常，检查滑行、隔离、残能、检修与人工复位。模型无法证明真实设备安全。

~~~sh
python -B -m mechrunbook cycle tools
python -B -m mechrunbook cycle run examples/cycle/line.json
~~~

[输入、示例与复核](examples/cycle/README.md)

## 多模块整机审查

同一台设备的各接口都满足额定负载，共用供给仍可能超限。对每个替换件重新核对接口、总需求、任务先后、资源冲突、节拍和维护抽出路径。

~~~sh
python -B -m mechrunbook system review examples/system/review.json
~~~

[三模块示例](examples/system/README.md)的共享供给余量为 10 W。将首个负载增加 20 W 就会过载。原例通过模型检查，现场能力与隔离未验，返回 UNVERIFIED 和退出码 3。

## 原生装配、工程图与明细表交付核对

核对两次记录中的文件摘要、实例引用、参数试改与复原、配合和自由度。逐段核查正反向运动、非零位保存和异地重开，按零件实例对账 BOM。支持重复件。

~~~sh
python -B -m mechrunbook delivery check examples/delivery/check.json
~~~

[离线审查与转换](examples/delivery/README.md) 的合成例返回 UNVERIFIED，退出码 3。原生参数化建模、程序视口拖动和关联图纸实测需独立受控环境，见[五杆样例](examples/sw/fivebar/README.md)。真人手拖及制造另验。

## 轴承配合、加工与拆装空间

复算轴承选型，核对配合、挡肩、圆角和轴向尺寸链的极限值。按工序检查尺寸能力和表面粗糙度，分别检查装入及维护路径。

~~~sh
python -B -m mechrunbook manufacture fit examples/manufacture/fit.json
~~~

比较名义与最坏值。复核公差依据、实际刀具、压装受力、剩余游隙和现场障碍。 [算例和假设](examples/manufacture/fit.md)

## 深沟球轴承的匹配与替代

从旋转轴的原始工况重算两端载荷。按额定寿命、静载、脂润滑转速、安装尺寸与防护要求逐件筛选，保留来源和替代条件。

~~~sh
python -B -m mechrunbook verification bearings examples/verification/bearings.json
~~~

工程模式先核技术约束再核报价和供货。课设模式只在功能合格项中择简。缺少目录数据或上游依据时须核实。 [算例和假设](examples/verification/bearings.md)

## 偏载圆轴与两端支柱校核

用支座反力把简支圆轴与两根压柱的校核联系起来。按工况检查弯曲、横剪、峰值挠度、全反复弯曲疲劳、压缩和弹性屈曲，查看控制项和裕量。

~~~sh
python -B -m mechrunbook verification span examples/verification/span.json
~~~

示例含假设，预期 UNVERIFIED，退出码 3。先核对材料、载荷、循环数与模型适用性，再读数值筛选结果。 [算例和假设](examples/verification/span.md)

## 从计算输入核对到装配成品

用 [design](examples/design/README.md) 将整机计算、选型结果和尺寸引用连接到可动装配。同一份零件定义生成 STEP、审查图和 BOM。验证时从根输入重建，检查文件集合、数量、包络和原始失败。

~~~sh
python -B -m mechrunbook design tools
python -B -m mechrunbook design run examples/design/review.json --out review
python -B -m mechrunbook design verify review
~~~

## 验证运动和安装顺序

用 [assembly](examples/assembly/README.md) 把多件参数实体装到坐标树上。声明运动副、耦合关系和装入方向，求设计自由度和可行顺序，逐帧区分接触、净距与穿透。保留可重放驱动、首帧 STEP 和按实例统计的 BOM。

~~~sh
python -B -m mechrunbook assembly tools
python -B -m mechrunbook assembly run examples/assembly/drive.json --out motion
python -B -m mechrunbook assembly verify motion
~~~

## 从轮廓到零件审查图

在[实体配方](docs/solid.md)中定义工作平面、直线与圆弧轮廓和尺寸。组合特征，调整参数后在新目录重建。回读 STEP，再检查[多视图](examples/drawing/README.md)。下面两条建模、出图命令各用一个示例。同版出图时，需将完整建模输入放入出图请求的 `solid` 字段。

几何工具通过可选的 OCP 使用 Open CASCADE。已测试 CPython 3.12 与 `cadquery-ocp-novtk==8.0.1.1.0`。使用隔离的 PowerShell 启动器时，将 `MECHRUNBOOK_OCP` 指向包含 OCP 包的可信绝对目录。其余工具不依赖此配置。

~~~sh
python -B -m mechrunbook solid tools
python -B -m mechrunbook solid build examples/solid/profile.json --out part
python -B -m mechrunbook solid verify part
python -B -m mechrunbook drawing render examples/drawing/part.json --out sheet
python -B -m mechrunbook drawing verify sheet
~~~

## 将工程依据连到计算

把有权使用的目录、标准版本、手册数据和项目记录整理为[本地资料卡](examples/knowledge/README.md)。指定版本、范围、单位和用途后，将可核对的输入带入整机计算。下面的[经验复用](examples/knowledge/experience.md)示例只迁移方法，新项目重新提供几何与预算。

~~~sh
python -B -m mechrunbook knowledge tools
python -B -m mechrunbook knowledge search examples/knowledge/search.json --library examples/knowledge
python -B -m mechrunbook knowledge run examples/knowledge/run.json --library examples/knowledge --out study
python -B -m mechrunbook knowledge verify study --library examples/knowledge
python -B -m mechrunbook knowledge experience examples/knowledge/experience.json
~~~

由外部 Agent 或工程师查阅原文、判断适用性和处理矛盾。工具不自动联网，不需要额外模型服务。资料摘要可以发现文件改动，不能证明原文真实、标准现行或方案合规。示例均为合成数据。

## 从载荷变化追到驱动选型

用 [machine](examples/machine/graph.md) 连接参数、计算、候选、[多层装配](examples/machine/scene.md)和约束。外部工程师或 Agent 定义问题并决定如何修改设计。工具执行依赖图，返回失败位置、数值与复算证据。无需模型密钥。

~~~sh
python -B -m mechrunbook machine tools
python -B -m mechrunbook machine run examples/machine/graph.json --out first
python -B -m mechrunbook machine verify first
~~~

只调整可变输入时，用 `--previous first` 复验上轮并比较受影响项。硬限值或模型需要修改时另建基线。三维文件和采样帧用于设计评审，不能证明连续无碰撞、实际承载能力或生产安全。

## 检查行程两端是否留有间隙

[直线运动件与两挡面](examples/verification/clearance.md)可分别输入公差、相对变形、制动超调和最小净空。下例保留原始 ±65 mm 行程，负端名义间距为 6 mm，正端恰好接触。要求非接触时，命令按预期返回 `FAIL` 和退出码 1。未知损失保留为空。第二个算例使用另一套合成输入，返回 `PASS`。

~~~sh
python -B -m mechrunbook verification clearance examples/verification/clearance-missing.json
python -B -m mechrunbook verification clearance examples/verification/clearance.json
~~~

[原生装配示例](examples/sw/axis/POSITION.md)支持导程编辑、自动视口正反向联动、非零位保存与异目录重开。可将[严格读回的几何和配合](examples/sw/axis/stroke.md)直接用于余量检查。原生实测覆盖开发过程中的指定样本，手动拖动未经验证。宿主仍有间歇退出异常，异常记录不得签发严格收据。

用 `python -B -m mechrunbook verification tools` 查阅[圆轴组合载荷、疲劳和圆盘连续间隙校核](examples/verification/README.md)。用 `python -B -S examples/verification/batch.py` 重算 164 个轴和轨迹输入，含预期拒绝。结果仅供设计复核。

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

[SOLIDWORKS Simulation 受控算例](examples/sw/simulation/README.md)可用实体四面体网格另算同一几何，需本机授权及独立桌面。宿主历史退出异常仍未解决，真实运行前请先阅读限制。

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

## 驱动换型与配合迁移

[从外部 STEP 识别安装接口](examples/sw/retrofit/FIT.md)，再[更新丝杠模组的副本](examples/sw/retrofit/README.md)。分别核对依赖、失败回滚、配合与孔位、双向传动、原图更新、异目录重开和联仿惯量。几何识别需要可选的 Open CASCADE Python 绑定。外部件和厂商程序由使用者自行提供。

## 伺服丝杠模组

- [建立原生机构和工程图](examples/sw/axis/README.md)。可分别验证导程写入、转动输入、防转螺母和平台跟随、行程端点、装配副本变型及整包实际引用。
- [从该机构建立联仿](examples/adams/axis/README.md)。用重开读数折算平动质量和绕轴惯量，对比伺服闭环和断控结果，按两个采样周期复算。
- 机构使用简化几何。仅在受控环境运行厂商软件，异常退出保留原始错误，严格入口拒绝接收。符合独立复算条件的末期告警与功能结论分列。工程图用于设计核对，材料、公差和承载能力待定。

## v0.16.0 已有功能

| 任务 | 入口与范围 |
| --- | --- |
| 交付多层装配 | [整包索引与复核](examples/sw/package/README.md)按实例展开共用子装配，检查缺件、错件及多余文件。原生编辑仍使用原来的平级边界。 |
| 试验装配和配合 | [受控原生样例](examples/sw/advanced/README.md)使用合成模型。另有 [丝杠离线规划](examples/sw/motion/plan.md)，可分别检查带符号导程、限位和两帧联动。 |
| 设计双轴承座 | [参数化参考图](examples/sw/carrier/README.md)支持调整尺寸与孔位。原生样例的多特征零件与关联图使用固定尺寸。材料、公差及工艺需另审。 |
| 验证闭环抗扰 | [Adams Controls 与 Simulink 伺服滑台](examples/adams/servo/README.md)提供闭环与断控对照、逐点复算及损坏数据测试。 |

v0.16.0 还为 [AEI 小车示例](examples/adams/controls/README.md)增加了可选的输入边沿细分。原生装配在专属视口中通过程序拖动验证了反向半速传动和 1 mm/转螺旋副。人工手拖、跨机重开和任意导程仍需另验。工程图仅供参考，伺服结果只覆盖软件联仿。

## 盲验记录与交付复核

先冻结通用工具、环境和评价规则，再由独立方抽取并登记全量样本。按独立留存的摘要检查角色、时间、历史排重、样本覆盖和逐项计算。可选 OCP 支持重建设计包并核对证据。

~~~sh
python -B -m mechrunbook blind tools
python -B -m mechrunbook blind pin examples/blind/header.json
~~~

[样例和复核步骤](examples/blind/README.md)只使用合成标识与占位数据。实际新颖性、工作原理差异与工程交付均需独立验收。

## 冻结记录与首答记分

核对规则、工具与环境摘要，复查来源、取题顺序、首答证据、复验和缺答。分别列出外部新需求、公开历史题、代理替代及合成测试。记录一致不能证明独立性或实物性能。

~~~sh
python -B -m mechrunbook exam tools
python -B -m mechrunbook exam audit examples/exam/record.json
~~~

[输入、示例与复核](examples/exam/README.md)

## 验证范围

| 能力 | 已验证 | 仍需注意 |
| --- | --- | --- |
| Python 核心 | Python 3.12 离线单元测试通过 | `PASS` 仅覆盖输入中指定的判据 |
| Adams 2024.1.1 | 两种平面机构共 722 个采样点完成实算与交叉复核 | 实际调用求解器需要本地安装和授权 |
| SOLIDWORKS 版本 | 推荐 2023 SP5 和 2024 SP4，可指定其他正式版本。先用 `sw probe` 检查安装，再做[离线构建](native/README.md) | 本版使用 2023 SP5 接口库编译。2024 SP4 未在目标安装编译或实测 |
| 交错轴与双工位 | 14 个实例、30 项配合，1∶30 传动。两路错相 90°，各约 6 mm 行程 | 采用光滑包络与配合关系。未验证齿面受力、自锁和效率 |
| 两级减速与凸轮 | 减速比 6，偏心盘名义行程 8.107 mm。另有 143 实例的齿轮列通过离线检查 | 仅适用生成圆盘的外圆接触。客户端创建、拖动和重开待验证 |
| 双齿条传动 | 六个实例、十二项配合。同向增益 2.5，另有选边、锁转和方向的离线反例 | 单独核实有符号行程和齿轮转角，不能只看反向标志 |
| 四杆机构 | 可按几何生成闭链配合，或在受管副本上准备局部修改 | 自动规划需要初始位姿和运动目标。存在歧义时需指定连接关系 |

**实机观察与限制。** 独立试验构建在 2023 SP5 保存并另址重开后，用自动视口操作观察到两路凸轮驱动滑台、双齿条同向变速和四杆双向整周运动。受管四杆副本替换一处定位后保留其余配合。试验构建有专用读回逻辑。齿轮比、方向标志和凸轮对齐的原始读数可能与写入值不同。公开版沿用严格检查，可能拒绝这些情况和扩展回执。两次四杆试验在关闭阶段返回 ERROR/2。普通客户端人工拖动、连续全程干涉及安全退出仍未验证。

原生作业涉及本机工程软件。运行前阅读[原生组件说明](native/README.md)和[装配宿主说明](native/mates/README.md)。曾出现退出异常和清理超时，遇到异常请停止并保留记录，勿自动重试。仓库不附带商业软件、商业授权文件或私有模型。

## 参与项目

欢迎用最小合成示例[报告问题](https://github.com/81OvO/MechRunbook/issues/new)或扩展机构。提交前请阅读[贡献指南](CONTRIBUTING.md)。项目采用 [Mozilla Public License 2.0](LICENSE)。
