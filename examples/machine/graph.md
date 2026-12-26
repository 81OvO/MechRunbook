# 整机计算图 · Engineering graphs

把项目要求、可调参数和验收条件分开保存。外部工程师或模型选择原理、提出候选、编写公式、审查失败并决定改什么。工具依赖本机 Python 3.12+，按数据依赖执行，不请求模型服务。项目脚本须在图外用独立算例验证，保存脚本和验证依据，再把已核值传入。图中没有执行外部脚本、联网或启动 CAD 的操作。

需要将四项证据复核与实体联动时，参见[整机复核](integrated.md)。For solid-model revisions with evidence checks, see [integrated reviews](integrated.md).

## 从失效到复验

在源码根目录运行下列命令。各次交付使用新目录。以 [graph.json](graph.json) 的合成梁算例为例，4 kg 等效端载荷产生 39.2266 N 横向力。把截面高度从 12 mm 改为 10 mm，挠度约 1.009 mm，超过 0.6 mm。恢复 12 mm 后约 0.584 mm。两次求解都保留原限值。此例忽略自重和端部偏心，场景只示意名义姿态和质量。

~~~sh
python -B -m mechrunbook machine tools
python -B -c "import json,pathlib; s=json.loads(pathlib.Path('examples/machine/graph.json').read_bytes()); s['inputs']['depth_mm']=10; print(json.dumps(s))" | python -B -m mechrunbook machine run - --out trial
python -B -m mechrunbook machine verify trial
python -B -m mechrunbook machine run examples/machine/graph.json --previous trial --out review
python -B -m mechrunbook machine verify review
~~~

前两条涉及 trial 的命令预期退出码 1，review 预期 0。也可用 PowerShell 入口，例如 `./MechRunbook.ps1 machine tools`。在 Windows PowerShell 5.1 用 `--stdin` 代替单独的 `-`。离线 API 用法如下。

~~~python
import json
from pathlib import Path
from mechrunbook import machine

spec = json.loads(Path("examples/machine/graph.json").read_bytes())
failed = machine.run(dict(spec, inputs={"depth_mm": 10}), out="test-a")
fixed = machine.run(spec, previous="test-a", expect_sha256=failed["manifest_sha256"], out="test-b")
assert fixed["revision"]["previous_status"] == "FAIL"
assert fixed["status"] == "PASS"
assert machine.verify("test-b", expect_sha256=fixed["manifest_sha256"])["verified"]
~~~

### 字段与反馈

- 输入必须有 `schema: 1`、`mode`、`requirements`、`inputs`、`nodes`、`checks`，可附非空文字构成的 `assumptions` 列表。各映射第一层名称以英文字母开头，其余用英文字母、数字或下划线，最长 64 字符，忽略大小写不得重名。节点不得占用两个输入域的名称。
- `requirements` 放硬性工况和要求，`inputs` 放允许更改的数据。二者为字面数据。只有 `nodes` 的 `args` 和校核的 `actual`、`limit` 解析引用或公式。示例包括 `$inputs.depth_mm`、`$beam.summary.deflection_mm`、`$view.frames.0.xyz_mm[part-a].2`。数组从 0 开始，连字符键须加方括号。直接引用可传递对象或数组，以 `=` 开头的公式只读数值。节点不能引用自己或构成环。
- 数值公式用 Python 算术优先级。可用 `+ - * / ** %`、括号、`pi`、`sqrt sin cos tan asin acos atan atan2 exp log log10 ceil floor hypot degrees radians min max abs`。三角函数采用弧度。禁止属性访问、任意函数及代码执行。使用浮点运算，须自行核对量纲、舍入和适用范围。
- 每个节点有 `op` 和 `args`，操作见下表。至少一个硬校核，字段为 `actual`、`cmp`、`limit` 和文字单位 `unit`。限值只能为常数或仅由要求算得的值。两个计算量的比较可写成差值与零的比较。支持 `< <= > >= ==`，严格不等式余量为零时失败，相等检验余量为负绝对误差。数值容差请显式写成 `abs` 和限值。
- 缺少已引用输入、空值或字段返回 `MISSING`。上游失效后依赖项返回 `BLOCKED` 和直接原因，独立分支照常计算。节点或校核失效时整图 `FAIL`，退出码 1。格式、非法操作、运算或证据错误返回 `ERROR`，退出码 2。成功退出码 0。有限元 `SOLVED` 仅表示数值检查完成，应另列工程限值并审阅警告。整图结论只覆盖已声明并执行的项目。

| op | 输入和作用 | Input and purpose |
| --- | --- | --- |
| spatial | [复算运动](../spatial/README.md)，需要 NumPy。结论限于样本 | Recompute [spatial](../spatial/README.md) with NumPy. Inspect sampled results and unresolved cases. |
| multibody | [复算动力与载荷](../multibody/README.md)，需要 NumPy。结论限于样本 | Recompute [multibody](../multibody/README.md) with NumPy. Inspect sampled results and unresolved cases. |
| [fem3d](../fem3d/README.md) | 参数体和显式网格，返回摘要。STEP 另走专用命令 | Summary for parameter solids and explicit meshes. Use the dedicated command for STEP and full fields |
| [contact](../contact/README.md) | 调用完整检查，范围限于本节点的输入 | Explicit nominal solids and path only. Separate from assembly evidence |
| calc | 任意非空具名输出，保留字段 status 除外 | Resolve named values, excluding the reserved key status |
| select | 逐项核验容量，按模式比较可行方案 | Screen capacities, then rank feasible options |
| scene | 最多一个[场景](scene.md)，计算质量、运动及离散位姿干涉 | One optional [scene](scene.md) for mass, motion and sampled interference |
| fea | [悬臂梁求解](../fea/cantilever.json) | Elastic cantilever analysis with convergence checks |
| sizing | [水平轴组合](../sizing/axis.json)，仅核可行性 | Axis feasibility only, legacy scores neutralized internally and omitted |
| shaft | [光滑圆轴](../verification/course.json) | Shaft selection with fatigue checks |
| sweep | [移动圆盘](../verification/crossing.json) | Continuous linear disk sweeps |
| clearance | [行程端点](../verification/clearance.json) | Axial travel and closing budgets |
| mechanism | [带限值的机构算例](../batch.json) | Combined mechanism cases with limits and curves |
| optimize | [梁截面候选](../optimize/course.json) | Discrete beam design search |

### 选型及交付

`select.args.need` 为非负需求映射。1 到 4096 个 `candidates` 各有唯一 `id`、同字段非负 `capacity`、非负复杂度 `complexity`，可有 `data` 字典。每个容量都须达到对应需求。低值更优的工程指标应先转成可比较的容量或单独校核。选型结果在 `selected`，淘汰原因和余量在 `screening`。整机校核仍可能失败，须由设计方复核并更改输入。

工程模式 `engineering` 对每个可行候选要求 `quote` 含正数 `amount`、三位大写同币种 `currency` 和非空 `source`。先按金额，再按复杂度和 ID 升序排列。数据来自调用方，工具只核字段和一致性，不能证明价格有效。课设模式 `course` 按复杂度和 ID 排列，调用方应把所有费用只写在规定的容器内。候选报价、旧轴成本分、上层或输入域的价格表及旧模块的课设价格表在求值前剔除。其他价格字段或价格依赖报错。工具不会从任意自由文字中识别金额。shaft 和 optimize 的模式必须与图一致。

`run` 省略 `--out` 直接返回结果。选择新目录后，交付 `input.json`、`history.json`、`results.json`、`manifest.json`。已求解场景另有 `scene/` 下的首帧 STEP、OBJ、SVG 和 BOM。即使整图失败，也可保留成功运行的场景供诊断。图纸中的场景状态仅针对场景，最终以整图为准。结果的 `trace` 列明依赖、输入变化、复用和结果摘要。

使用 `--previous DIR` 先重放原交付，只允许修改 `inputs`。它会重新计算读取变化值的节点及其后继，复用已复核的独立结果，重做全部校核。新目录保留过往输入，可独立复算。修订和 `verify DIR` 都可加 `--expect-sha256 HEX` 核对单独保存的原清单摘要。没有可信摘要时只能证明当前目录可复算，无法识别整套替换。复验失败设计仍返回退出码 1。不得把结果当作制造、采购或安全批准。

## English

Use the commands above from the source root with Python 3.12+ and fresh directories. An outside designer chooses the mechanism, methods, parameters and corrections. Validate project scripts independently and import their results as data. No model service, host, network or project code is invoked by the graph. In the [sample](graph.json), a 4 kg point load at the beam tip produces 39.2266 N. The 10 mm section fails the 0.6 mm limit at about 1.009 mm. The 12 mm correction gives about 0.584 mm. Both trial commands return 1, then both review commands return 0. Self-weight and eccentricity are omitted. The display is a nominal pose.

Use schema 1, mode `course` or `engineering`, immutable `requirements`, adjustable `inputs`, 1–256 `nodes` and 1–1024 `checks`. Optional `assumptions` is a list of nonempty strings. Each of the first two mappings holds up to 1024 literal entries. Top-level names within these four mappings must be unique ignoring case, with an ASCII letter followed by up to 63 letters, digits or underscores. The two data namespaces are reserved. A graph and its canonical representation must each fit in 4 MiB. Up to 32 previous input sets may occupy 16 MiB. Combined node results are limited to 64 MiB.

A node pairs an operation from the table with `args`. Inside arguments and checks, a complete string like `$inputs.depth_mm`, `$beam.summary.deflection_mm` or `$view.frames.0.xyz_mm[part-a].2` references data. Use zero-based indices and brackets for hyphenated keys. Arrays and objects pass by direct reference. Arithmetic strings start with `=` and accept numeric references, parentheses, Python precedence, `+ - * / ** %`, `pi` and the functions listed above. Angles are radians. The designer owns units, floating-point tolerances, applicability and risk assessment. Cycles are rejected.

Each check compares `actual` with a constant or requirements-only `limit`, using `cmp` and a descriptive `unit`. A difference against zero handles two computed quantities. Operators are `< <= > >= ==`. Positive margin favors acceptance. Strict inequalities fail at zero, equality uses negative absolute error. Express tolerances explicitly. Missing references produce `MISSING`, dependent work becomes `BLOCKED`, independent work continues. Any failed or incomplete node or check yields graph `FAIL` and exit 1. Bad requests, arithmetic and evidence errors exit 2. Success exits 0. Numerical `SOLVED` requires separate engineering limits and warning review.

For `select`, supply nonnegative `need` and 1–4096 `candidates`. Each has a unique `id`, nonnegative `complexity`, matching nonnegative `capacity` fields and optional `data`. Every capacity must reach its demand. See `screening` for margins and `selected` for the winner. Engineering mode requires a positive `quote.amount`, common three-letter uppercase `quote.currency` and nonempty `quote.source` for every feasible option. Verify provenance separately. Sort by amount, complexity and ID. Course mode uses complexity and ID only. Candidate quotes, legacy axis scores and recognized optional price tables are stripped before evaluation. Other financial fields or references are rejected. Keep financial information out of free text and unrelated fields. Shaft and optimization nodes must share the graph mode.

Omit `--out` to receive results directly. A new directory retains input, prior input sets, results with dependency traces, and a manifest. A completed scene adds the first pose as STEP, OBJ, SVG and a BOM under `scene/`. These may be diagnostic files from a failed graph. The drawing indicates the scene verdict only. The full graph verdict covers the supplied checks and cannot authorize fabrication, procurement or safety.

Use `--previous DIR` to replay a delivery before changing only `inputs`. Changed references invalidate downstream nodes. Other recomputed baseline results are reused. All checks run again. The new directory replays independently. Both revision and `verify DIR` accept `--expect-sha256 HEX` for a separately retained manifest digest. Without an external pin, replay establishes internal consistency only. A reproducible failed design still exits 1.
