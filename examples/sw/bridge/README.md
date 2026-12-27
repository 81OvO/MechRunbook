# 受控原生桥板联改与导向压装试件

**原生整体验收未通过。** 已有采集记录包含宿主非零退出，保留原失败结论。旧版缺少双层读回。新作业的装配记录和图纸、宿主验收分开判读，布局修订仅完成离线编译与合成测试。不得凭旧记录签发通过回执，不得自动重试。

## 四螺钉新作业

[带沉孔的修订作业与离线复核](bolted.md) 使用同一受控入口，输入为 schema 2。空载和带件装配共用床身，限距分别核对。下文的五种零件、11 件输出和固定规则仅对应 schema 1。两种作业均不得自动启动或重试。

## 离线准备

从源码根运行以下两条命令。它们只验证合成数据和清单，不启动 CAD。清单目标必须是新文件，使用本地普通路径，避免上级目录跳转或链接。

```powershell
python -B -m unittest tests.test_bridge_native
python -B examples/sw/bridge/package.py examples/sw/bridge/small bridge-index.json
```

[示例](small/bridge.json) 采用 mm，钢按 7850 kg/m³ 设文档密度，未指定材料库牌号。X 为桥板长边，Y 为宽边，Z 正向朝上。支脚与板端平齐。导套间隙是直径差。环件压在板顶，压头端面接触工件时的高度为支脚高、修订板厚、环件高度之和。再加行程为回升高度，压头后端此时与顶板下表面相接。下止点导向重叠量为导套长减行程。尺寸范围和组合限制见 [输入检查](package.py)。例如把示例的行程改为 40 会使导向重叠量只剩 2 mm，预检会拒绝该输入。

## 经授权的单次采集

先按[原生示例](../advanced/README.md)的同一套专属条件和[宿主约束](../../../native/README.md)完成环境核查、编译、隔离演练及清单独立审批。给受控命令 **追加** 以下参数，使用 `--axis bridge-issue`、`--change-set INPUT_DIR`、`--manifest INDEX` 和 `--expect-sha256 PIN`。目录只能包含 `bridge.json`。PIN 是经审查、单独保存的清单字节摘要。失败、超时或结果不明时停下留档，禁止自动重试。

- 先生成带原生拉伸和贯穿切除的桥板，求解草图关系与尺寸，保存重开初稿零件和工程图。修改全局变量 MR_Gauge，原图保留相同视图与尺寸。改前文件在 `lab/prior`，改后总成只按修订版生成。
- `Bed.SLDASM` 内左脚固定，左右脚与桥板、导架与桥板各用三项重合配合。顶层只固定 Bed，工件环定位在板顶。压头同心配合的锁转只模拟防转功能，轴向保留限距行程。未建实体键、驱动、紧固件或防护装置。
- 在空文档环境中单独只读打开 Bed，按 `GetComponents(true)` 核对四个直接部件。只有负 X 支脚的 `IsFixed` 应为真。关闭 Bed 再打开 Press。此时 `GetComponents(false)` 遍历到的刚性机座及其四个子件在总装中均固定，压头与工件环均未固定。以 `assembly.local_components` 和 `assembly.components` 分别记录两种状态，按实例名、编号、引用、配置与位姿逐件交叉检查。两个目录都必须有独立的机座记录。
- `Bridge.SLDDRW` 和 `Press.SLDDRW` 各有三种标准视图及轴向 B-B 剖视。前者检查厚度公差 ±0.05 mm、基准 A、上承压面平行度 0.04 mm 和 Ra 1.6 μm。A 面平面度 0.03 mm 是审查注记。后者检查零件明细、气泡和实例。PDF 取自重开的图纸。要求均为示例假设，需另查渲染、位置公差和工艺。
- 关闭源文档后，在同一会话从 `lab/relocated` 再次打开。保留 `lab/models` 和该目录中各自完整的 11 份文件。两处各从抬起位下压再回升。每向 12 个行程指令以及 0.2、1、3 mm 的三次越限指令，记录释放和重建。起点及两端做原生静态干涉检查。
- `lab/events.jsonl` 中 `bridge` 为分项记录，`bridge_sample` 为程序拖动采样。矩阵第 10 至 12 项为以米计的 XYZ 平移。检查 `lab/results.json` 的 `bridge.issues`、实测值、真实引用和输入输出摘要，再独立核对宿主与退出。草图状态 3 表示全约束，尺寸 DrivenState 为 2 表示驱动。API 调用成功不证明每个草图均全约束。保留失败和缺项，程序拖动未验证真人手拖、另机重开、连续净空、承载或生产安全。

## Controlled bridge revision and guided ram

**Overall native acceptance failed.** A captured session ended with a nonzero host exit. Preserve the failed evidence and do not retry automatically. The legacy issue lacks separate bed readback. Keep the new assembly, drawing and host findings separate. The revised layout has only been tested offline. Earlier records cannot qualify for a passing receipt.

The [bolted revision and offline review](bolted.md) use schema 2 and the same controlled entry point. The two assemblies share a bed and have separate empty and loaded travel limits. The five part types, eleven output files and occurrence counts below apply to schema 1 only.

The two preparation commands above run offline. The [example](small/bridge.json) uses millimetres and a nominal document density of 7850 kg/m³. No steel grade has been qualified. The fixture has two flush supports and a bridge with a through bore. Its local Z axis points up. The ring sits on the revised plate. The ram touches the ring at the lower stop and the cap at the upper stop. Sleeve clearance is diametral. The [validator](package.py) requires at least 5 mm of engagement at full travel. Setting the example stroke to 40 mm leaves only 2 mm, which is rejected.

A live run requires separate authority, the [dedicated host checks](../../../native/README.md), an isolated rehearsal and an independently reviewed index. Append `--axis bridge-issue --change-set INPUT_DIR --manifest INDEX --expect-sha256 PIN` to the [controlled runner](../advanced/README.md) arguments. INPUT_DIR holds only `bridge.json`. Keep the trusted digest separate from the index. Stop on an incident, timeout or ambiguous result. Never retry automatically.

The original plate and associated drawing are archived under `lab/prior`. The experiment edits the existing thickness equation, refreshes the existing dimensions and builds the assembly from the revised model. The bed is the only fixed top-level occurrence. The concentric slide constrains spin while the distance mate bounds translation. A physical key, actuator, fasteners and guards are omitted. Both drawings include a section and a PDF from a reopened sheet. Datum A, upper-face parallelism, surface finish and the bilateral thickness tolerance are inspected separately. The lower-face flatness requirement is a note. Review the rendered sheets and actual BOM links.

Open Bed read-only in an empty document scope. Its four direct members are recorded under `assembly.local_components`. Only the negative-X foot may be fixed here. Close Bed before opening Press. In `assembly.components` the fixed rigid bed and all four descendants are fixed in the top assembly. The ram and the ring must be unfixed. For both directories, compare member names, occurrence IDs, paths, configurations, transforms and raw constraint states in the two scopes.

Keep all 11 files together in each of `lab/models` and `lab/relocated`. The two folders are opened in a single controlled session with an empty document scope between checks. Inspect `bridge` and `bridge_sample` events, the findings in `lab/results.json` and independent process and exit records. Pose translations are in metres. Sketch status 3 means fully constrained and dimension state 2 means driving. Each direction has 12 travel steps, three overpush attempts, release and rebuild. Programmatic drag and three static interference observations per folder do not verify human dragging, another machine, continuous clearance, load capacity or manufacturing safety.
