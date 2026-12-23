# SolidWorks 工具组

新建有活动配合的装配请从[零件实例和原生配合](mates/README.md)开始。[装配宿主](../../native/mates/README.md)说明了运行前提和实测边界。

由 Agent 选择需要的功能。可以直接求一个零件的截面和体积、阅读安装信息，或用已有装配生成重建、读数或干涉检查所需的副本。只有显式的 sw execute 或 sw mate-execute 会请求启动 SolidWorks。读数、准备和校验可独立使用。另见[原生校验器、构建命令与实验室隔离要求](../../native/README.md)。

本页命令从解压后的项目根目录执行，使用 Python 3.12。Windows 用户也可以用 `.\MechRunbook.ps1` 替代 `python -B -m mechrunbook`。每个 `--out` 必须指向全新目录。重复演示时更换目录名。

## 可动装配默认要求

[自由度规划与手拖验收](motion/README.md)适用于每个可动装配。默认交付应允许在普通客户端用鼠标拖动输入，所有刚接体和从动件按设计联动，机座与无关部件保持稳定。`drive` 仅用于参数扫描，`interference` 仅检查指定工位，二者都不证明原生手拖成立。静态工位或展示快照单独标注和交付。缺少适用模板时保留手拖要求，报告尚缺哪些配合与实测。

## 原生软件适用范围

0.3.0 实机验证了一个五孔板从建模、保存到只读重开的过程。随后软件退出异常，整次失败，禁止自动重跑。0.6.0 的[原生配合入口](mates/README.md)已在独立四杆上完成写入、异地重开和初始静态干涉检查。0.7.0 四杆首次换配合后在第三段拖动超差。后续专项验收构建测得正反转各超过一圈，另存后重开可续拖。关闭时出现堆损坏，试验仍为 ERROR/2。0.8.0 尚未实机运行。普通手拖、全程干涉和可靠退出仍待验证。以下入口彼此独立。

| 目的 | 命令或说明 |
| --- | --- |
| 用编译版 C# 校验作业和文件 | `sw validate JOB --validator PATH_TO_SwJob.exe` |
| 检查 Windows 私有桌面及进程清理 | `sw isolation-test --lab PATH_TO_SwLab.exe --out NEW_DIR` 仅使用测试子进程 |
| 复核已有结果 | `sw audit JOB --results LAB_DIR`。可显式提供 `--review REVIEW_JSON` 复核与该次结果绑定的监测信息 |
| 授权实机作业 | `sw execute --help` 只读帮助。优先隔离测试机。受控本机需另有明确授权、独占空会话和独立监测 |

[受控单次运行示例](controlled.py) 默认只预检，调用 `--help` 查看参数。需要已审阅的本地二进制及作业摘要。监测脚本 [Observe.ps1](Observe.ps1) 只读应用和系统日志并检查残留会话。监测范围为所选安装对应的启动加载项、13 个常用选项及颜色组，在宿主返回后再观察至少 16 秒。它不能隔离注册表，也不能发现所有弹窗或更晚的事件。遇到报错应保留整个现场，停止实机操作。禁止通过关闭错误报告或修改用户选项来获得通过结果。

## 离线入口

| 所需能力 | 命令，省略公共前缀 `python -B -m mechrunbook sw` | 含义 |
| --- | --- | --- |
| 机器可读的用法、范围和示例 | `tools` | 不读取安装信息 |
| 安装文件元数据 | `probe` 、`probe --home INSTALL_DIR` 或 `probe --app EXE` | 指定目录时只查该目录 |
| 矩形板截面 | `part examples/sw/plate.json --out work/plate` | 输出 DXF、计算指标及原生作业输入 |
| 平移碰撞初筛 | `screen examples/sw/screen.json` | 只检查给定位置的轴对齐包围盒 |
| 创建输入清单 | `manifest MODEL_DIR --entry Guide.SLDASM --part Rail.SLDPRT --part Slide.SLDPRT` | 只读取明确列出的本地文件，返回请求模板 |
| 清点装配实例 | `inspect REQUEST --out work/inventory` | 准备读取实例及变换的作业 |
| 改全局变量 | `drive REQUEST --out work/drive` | 准备有序的驱动及读回作业 |
| 强制重建 | `rebuild REQUEST --out work/rebuild` | 准备装配重建作业 |
| 静态或逐工位实体干涉 | `interference REQUEST --out work/interference` | 准备单一静态位置或给定驱动序列的作业 |

`REQUEST` 代表 JSON 文件路径，或 `-` 从标准输入读取不超过 1 MiB 的 UTF-8 JSON。`sw --help` 和各命令的 `--help` 面向人阅读，工具调用从标准输出返回单个 JSON。返回码 0 表示完成当前操作。1 表示越界或干涉，2 表示错误，3 表示原生执行仍未核验。Python 接口不支持 `--live`。

- `OK` 表示查询完成。自动探测读取 App Paths、已登记的各年版和标准安装目录。可用 `--home` 或 `--app` 精确指定。若某一候选的程序和接口库年版、服务包匹配，`available` 为真。另看 `exact_version_match` 和 `recommended`。2023 SP5、2024 SP4 是建议选项，其他正式版本也可尝试。文件元数据无法证明接口、许可或隔离条件可用，`live_ready` 始终为假。
- `PREPARED` 表示生成作业，`artifact` 指向 `job.json`，`job_sha256` 供独立校验。五种作业均提供 `native_status=NOT_RUN`。不要把准备成功写成实体已保存、装配已重建或无干涉。
- `screen` 的 `PASS` 和 `FAIL` 只针对输入包围盒和离散平移位置。请分别看隔离自测、证据审计和实机执行的状态。

## 非钻床示例 · 直线导轨安装板

[plate.json](plate.json) 定义 80 × 50 × 6 mm 的安装板、四个直径 6 mm 的安装孔和一个偏心的直径 14 mm 的通孔。以左下角为原点，XY 面为底面，沿 +Z 方向拉伸。长宽厚和直径允许 0.01 至 10,000 mm，孔数 0 至 256，保留空数组可生成无孔板。孔与边、孔与孔的净距必须大于 10⁻⁸ mm。该阈值用于数值检查，设计者仍需指定实际壁厚和制造公差。标识符必须以 ASCII 字母开头，总长 1 至 48 个字母、数字或下划线，不得为 Windows 设备名。

~~~sh
python -B -m mechrunbook sw part examples/sw/plate.json --out work/plate
python -B -m mechrunbook sw screen examples/sw/screen.json
python -B -m mechrunbook sw screen examples/sw/screen-overlap.json
~~~

首条命令输出 `profile.dxf` 和 `job.json`。DXF 单位为 mm，含闭合四边形和真实圆。截面积是 4000 − 85π mm²，体积约 22397.787747 mm³，均质实体的形心约为 (40.577325, 25, 3) mm。几何值采用理想截面计算。

[相切例](screen.json) 和 [重叠例](screen-overlap.json) 另行定义固定挡块和移动滑座的轴对齐包围盒。`offsets_mm` 的每个向量均相对初始移动盒，按给定顺序读取 1 至 4096 个位置。仅相切允许通过，重叠例中下标 2 的交叠为 2 × 14 × 4 = 112 mm³，应返回 1。每个坐标按十进制读取，绝对值不超过 10⁹ mm，有效数字至多 64 位，每条初始边至少 10⁻⁶ mm。先用十进制判定，再输出浮点值。非有限数，或正交叠体积、交叠边长、非零坐标转为浮点数后下溢至零，均返回错误码 2。调用 Python 时如需保留长小数，请使用 `json.loads(data, parse_float=Decimal)`，并从 `decimal` 导入 `Decimal`。筛查不含旋转、连续路径插值或真实零件内部的孔槽。

## 装配副本与驱动

[fixture.py](fixture.py) 在新目录生成**纯文本占位文件**和对应的请求。可以验证模型清单、摘要、输入工位顺序、复制和拒绝覆盖。占位文件不能用来打开 SolidWorks 或证明模型有效。

~~~sh
python -B examples/sw/fixture.py work/demo
python -B -m mechrunbook sw manifest work/demo/model --entry LinearGuide.SLDASM --part Rail.SLDPRT --part Carriage.SLDPRT
python -B -m mechrunbook sw inspect work/demo/inspect.json --out work/inventory
python -B -m mechrunbook sw drive work/demo/drive.json --out work/drive
python -B -m mechrunbook sw rebuild work/demo/rebuild.json --out work/rebuild
python -B -m mechrunbook sw interference work/demo/interference.json --out work/interference
~~~

真实装配须由操作者确认来源和引用完整。将 `manifest` 结果中的 `request` 对象保存为请求文件。根据需要在对象顶层添加 `driver`。从装配实际参数获取全局变量名，`values` 中给出数值，最多 512 个，范围 ±10⁶。回位可在末尾重复起点。变量为文档中采用数值存储的全局变量。`unit` 表达其工程含义，可选 `mm`、`deg` 或 `scalar`，不会自动为有量纲的方程或尺寸换算数值。只允许标识符，禁止传表达式。

~~~json
{"name":"Travel_mm","unit":"mm","values":[0,8,16,0]}
~~~

`drive` 要求顶层 `driver` 对象，`interference` 省略它或传 null 时为静态检查。`inspect`、`rebuild` 仅允许省略或传 null。

- `source_dir` 为本地绝对路径或相对请求文件目录的路径。标准输入时相对调用目录解析。装配为同一目录下一份主装配和 1 至 1023 个明确列出的零件，无子装配。所有文件非空，总量不超过 1 GiB。只读取点名的文件。坐标、参数和摘要都不接受自由文本表达式。
- `assembly.entry` 是主装配文件名。`assembly.files` 每项含 `name` 和小写 `sha256`。名称由 1 至 79 个 ASCII 字母、数字、点、下划线或连字符加扩展名组成，以字母或数字开头，扩展名为 .SLDASM 或 .SLDPRT。忽略大小写去重，拒绝路径分隔符、连续两个点和设备名。
- 输出目录必须在模型源目录之外。Windows 仅接受固定本地盘，拒绝符号链接和重解析点。仅使用可独占的可信目录。程序预读摘要，复制完整文件到 `model/`，对副本复算摘要，最后才写 `job.json`。异常可能留下不完整目录，须保留现场并换新目录。摘要只核对文件是否变化。未打开文档时无法确认真实装配引用，`references_verified` 为假。
- 原生组件可单独用 `SwJob.exe --validate <job.json>` 对输入复验。成功只说明数据契约和模型文件符合检查范围。受控原生执行另需可信、独占的隔离宿主和授权。实体生成、保存重开、驱动回读、零件引用、干涉枚举和安全退出必须各自核实。

## Python 接口

~~~python
from pathlib import Path
import json
from mechrunbook import sw

catalog = sw.tools()
request = json.loads(Path("examples/sw/plate.json").read_bytes())
prepared = sw.prepare("part", request, "work/api-plate")
print(prepared["geometry"])
~~~

`sw.probe(home=None)`、`sw.screen(request)`、`sw.manifest(folder, entry, parts)` 和 `sw.prepare(operation, request, out, base=".")` 可分别调用。装配的相对源目录按 `base` 解析。Python 调用直接抛出输入和文件异常，CLI 将它们转换为 JSON。
