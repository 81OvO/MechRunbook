# 固定焊件原生复核 · Native weldment cross-check

[离线出图 / Portable drawings](../../manufacture/README.md) · [受控入口 / Runner](../advanced/run.py) · [原生算例 / Fixture](../../../native/swexamples/AxisManufacture.cs)

此算例在独立的 SOLIDWORKS 会话中按固定的 MR-240 A 参数建立两种零件、三个固定实例、底板加工图和焊接装配图，重开后导出两份 PDF。共七个文件。离线生成器可修改参数。此原生对照只接受与 [welded.json](../../manufacture/welded.json) 对应的固定设计，不读取外部模型、变更包或导程。

The controlled fixture creates two part files, one assembly with three fixed occurrences, a base detail and an assembly drawing. It reopens both native drawings and exports two PDFs, for seven files in total. The native reference is fixed to MR-240 revision A. Use the portable generator for parameter changes. No external model, change package or screw lead is accepted.

| 核对项 / Check | 原生图 / Native drawing | 派生图 / Portable drawing |
| --- | --- | --- |
| 视图 / Views | 第一角法，底板 1:1、装配 1:2 / First angle, base 1:1 and assembly 1:2 | 第三角法，示意图 / Third angle, schematic |
| 长度 / Length | 关联尺寸和双向偏差 / Linked dimension, 240 +0.2/−0.1 mm | 成品范围 / 239.9–240.2 mm |
| 粗糙度 / Finish | 焊后加工要求注释 / Note for underside after welding | −Z 面引线 / Leader, Ra ≤ 1.6 µm |
| 焊接 / Fillets | 双侧连续角焊注释 / Note, equal legs 4 mm | 四条焊缝，沿 Y 各 80 mm / Four full-width runs |
| 明细表 / BOM | 两行和两个关联气泡 / Two rows and two linked balloons | 每个实例各有引出标记 / Three instances, two items |

`S235JR` 为示例材料属性。横板成品 8 × 80 × 40 mm，中心距两端各 50 mm。原生焊缝与粗糙度由一般注释表达。焊缝未建实体。焊接工艺、强度、收缩、公差链和投产许可均待另行评审。

The material is an illustrative property label. Both 8 × 80 × 40 mm ribs are centered 50 mm from their respective ends. Finish and weld requirements are native sheet notes. Weld solids, procedure qualification, strength, shrinkage, tolerance stack and production approval remain outside the example.

第二块肋板使用同一份已打开的零件。复核器核对已有实例数为 1、文件摘要、三次固定插入的位置及重开后的实例。旧记录要求原始重复实例名称和位姿。缺失、混合或乱序的记录均拒收。

The second rib reuses the loaded part. Check one prior occurrence, the file digest, all three fixed placements and the reopened occurrences. Legacy traces require the original repeated occurrence name and pose. Missing, mixed or reordered traces fail.

## 构建和隔离演练 · Build and rehearse

在已获许可的 Windows 交互会话中使用可信本地安装及空白模板。准备匹配的 SOLIDWORKS interop、.NET Framework 4.x、Python 3.12、标准 BOM 模板，以及含所需标题栏字段的空白 A3 图纸模板。先核实环境和输入摘要。仅使用普通权限和全新短路径。以下演练不启动 SOLIDWORKS。

Use a licensed, attended Windows session without elevation. Verify the local installation, matching interop, blank templates and standard BOM template before starting. The A3 fixture expects the Chinese title-block fields used in the source. Set the variables below to trusted local paths. Use fresh short output paths for each operation. This rehearsal does not start SOLIDWORKS.

~~~powershell
& ./native/swexamples/Build.ps1 -Interop $interop -Out $bin
$tool = Join-Path $bin ExampleLab.exe
python -B examples/sw/advanced/run.py --tool $tool --out $dry
~~~

演练返回 0 后，核对监督记录的计划检查、辅助进程退出和 Job 清空。确认已授权实测，且没有其他 CAD 或求解器进程。下一条命令启动真实实例。遇到异常保留现场，核对进程、事件和输入，再决定后续步骤。避免自动重试、接管现有实例、修改全局设置或分发本地构建与证据。

Before a real run, require successful rehearsal, a checked plan, clean helper exits and an empty Job. Confirm authorization and absence of competing CAD or solver sessions. The next command starts a private instance. A shutdown crash or timeout is possible. Retain evidence and investigate failures before proceeding. Do not retry automatically or take over an existing session. Keep binaries and local evidence private.

~~~powershell
$params = @('--controlled-local','--tool',$tool,'--app',$app,'--part',$part,'--assembly',$assembly,'--drawing',$drawing)
python -B examples/sw/advanced/run.py @params --axis manufacture --out $run
~~~

## 离线交叉检查 · Compare offline

从仓库根目录调用。RUN 指完整的原生运行目录，DRAWINGS 指下列命令生成的九文件目录，两者分开保存。此阶段不打开 CAD。

Use the full captured RUN folder and a separate nine-file DRAWINGS folder from the repository root. The following commands never start a CAD application.

~~~sh
python -B -m mechrunbook manufacture build examples/manufacture/welded.json --out DRAWINGS
python -B -m mechrunbook manufacture verify DRAWINGS
python -I -B examples/sw/manufacture/audit.py RUN DRAWINGS
python -I -B examples/sw/manufacture/audit.py RUN DRAWINGS --functional
~~~

默认要求原始 `checked.json`、正常退出与完整的过程证据。只有明确使用 `--functional`，且操作、文档关闭及退出请求均已完成，身份、时间、日志、Job、输入、环境和输出审计全部通过时，才可单列末期 `0xC0000005` 退出告警。保留原始失败与退出码，不生成或修补任何收据。其他异常退出及未完成操作均拒绝。装配打开警告 32 单独列入 `open_warnings`，仍要求重建、引用和位姿复核通过。

Default replay requires a clean exit and the original strict receipt. With `--functional`, only a late `0xC0000005` after completed work, document closure and the close request can yield a separate warning. Identity, timing, logs, Job cleanup, inputs, settings and outputs must all pass. Original errors and exit codes remain intact. This tool never writes a receipt. All other abnormal exits and incomplete runs fail. Assembly open warning 32 is reported separately and still requires successful rebuild and reference checks.

审计重新生成派生文件并比对原生记录的件数、位姿、体积、质心、视图、尺寸、公差、注释、材料、BOM、气泡和 PDF 导出。另行保留可信摘要，人工核对 PDF 版面。此检查不能证明记录来源、跨机重开或实物合格。

The reviewer regenerates the portable set, checks the fixed input, then checks native occurrences, poses, volumes, centroids, references, dimensions, tolerances, notes, materials, BOM, balloons and PDF export records. Keep trusted hashes separately and visually review PDF layout. The replay establishes consistency only. It cannot authenticate the original capture, reopen relocated CAD files or qualify a physical part.
