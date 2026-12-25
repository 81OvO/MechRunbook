# 盲验记录与证据核对 · Blind study records and evidence

**本目录只有合成协议样例。** 字母、标签、时间、摘要和无量纲运算均为占位数据。目录不含试题、真实抽取记录或工程交付。样例可演示登记和计算复算，不能作为完成盲验的证明。

**This directory contains synthetic protocol fixtures only.** The letters, tags, dates, digests and dimensionless arithmetic are placeholders. There are no prompts, actual draws or engineering deliveries. These fixtures exercise record handling and calculation replay. They provide no evidence of a completed blind study.

~~~sh
python -B -m mechrunbook blind tools
python -B -m mechrunbook blind pin examples/blind/header.json
python -B -m mechrunbook blind review examples/blind/record.json --expect-sha256 DRAW_SHA256
python -B -m unittest tests.test_blind
~~~

将 `DRAW_SHA256` 换成上一步独立留存的 `draw_sha256`。样例 `pin` 退出 0，`review` 退出 3。实际交付另用 `python -B -m mechrunbook blind verify FULL.json --expect-sha256 DRAW_SHA256 --root DIR`。文件复验需要可选 OCP。缺少 OCP 时测试跳过几何部分。

Replace `DRAW_SHA256` with the independently retained `draw_sha256` from the preceding step. The example `pin` exits 0 and `review` exits 3. Use `python -B -m mechrunbook blind verify FULL.json --expect-sha256 DRAW_SHA256 --root DIR` for an actual delivery. File replay needs optional OCP. Tests skip geometry when OCP is absent.

~~~python
import json
from pathlib import Path
from mechrunbook import blind

header = json.loads(Path("examples/blind/header.json").read_bytes())
registered = blind.pin(header)
assert registered["status"] == "OK"
record = json.loads(Path("examples/blind/record.json").read_bytes())
report = blind.review(record, expect_sha256=registered["draw_sha256"])
print(report["status"], report["missing"], report["failed_cases"])
print(report["cases"]["A"]["history"], report["cases"]["A"]["final"])
~~~

## 中文

### 开始前

1. 冻结将要使用的通用工具、入口、脚本、运行环境和评价规则。保留原件、清单、时间和摘要。独立角色在此后抽取全部样本，先核对历史项目、示例和实质重复。交给设计侧的资料只含功能和必要约束。保留原始抽取过程、排重依据和每份任务原件。
2. 按[登记输入](header.json)填写 `schema=1`、`freeze` 和 `draw`。`freeze` 记录时间 `at` 和三项 SHA-256。`draw` 记录时间、执行者 `by`、抽取和历史记录摘要、非空 `prior` 历史键列表和有序 `samples`。每个样本有唯一 `id`、不含解法的 `device` 键、原始任务字节的 `brief_sha256`。此阶段不登记工作原理。
3. 若独立方已经给出结构化指标，可在样本内加 `requirements_sha256` 和 `criteria`。前者用 `mechrunbook.api.digest(requirements)` 计算，后者以检查 ID 为键，每项写 `unit, cmp, limit`，限值为数值。可只锁定部分判据。缺少这两项时仍要独立核对原任务与计算图之间的对应关系。
4. 设计前用 `blind pin` 检查登记并在独立位置留存 `draw_sha256`，覆盖顺序和所有登记字段。登记失败不得以同一轮合格名义继续。若通用能力需要改变，保留失败，重新冻结并独立另抽。设计修改只在单独的项目资料内进行，项目脚本在使用前须另行验算。

### 复算全部结果

在原登记上增加 `results`，按[完整记录](record.json)逐个 ID 填写。审查所有原样本，报告漏项、额外项和失败。样本不少于三项，实际工作原理至少三种。初步排重采用 Unicode NFKC、忽略大小写并保留字母数字的键。角色名、设备键和原理标签均按此口径比较。近义标签、历史遗漏和同一人的不同署名须由独立人员复核。

- 每项写明 `designer`、`reviewer`、`started_at`、`reviewed_at`、`principle`，任务摘要及实际使用的工具、环境、规则摘要。任何设计者都不能同时抽取或承担独验。登记时刻必须早于设计开始，复核时刻不得早于设计开始。`audit` 为独立方对模型交付的 PASS、FAIL 或 UNVERIFIED，只有 PASS 满足模型审查。`limitations` 列明未覆盖项目。
- `calculation` 填写最终设计包经过规范化的[整机计算图](../machine/graph.md)，含非空要求、单位、检查和设计引用。`history` 各项给出同图下早先的完整 `inputs` 及当时的计算状态 PASS 或 FAIL。重算时只替换输入，保留要求、公式和限值。历史失败可保留，最终计算必须合格。无早先试算可填空列表。其他模型版本、生成错误和实机失败另存于验证证据。
- `design_dir` 和 `manifest_sha256` 指向各自独立的[设计交付](../design/README.md)。`evidence` 中 `brief`、`selection`、`simulation`、`validation`、`independent` 分别登记任务、选型依据、仿真、验证和独验材料，每项为 `path` 与原文件字节的 `sha256`。同一材料可承载多项内容，须另核正文是否充分。

### 如何解释结果

`review` 只核记录和计算图。`draw_pinned=false` 表示未与外部独立摘要比对。`verify` 必须提供原登记摘要及本地证据根目录，按相对路径核非空文件，重建各设计包并逐件核对计算、可编辑件、图纸、装配与 BOM。还核对交付计算图与记录一致、自由度为正和至少两帧之间存在位姿变化。此处仅指求解姿态，实体运动、真人操作和连续碰撞仍需独立证据。

工具不会执行抽取或认证时间、身份、任务新颖性和原理差异。冻结材料、实际执行范围、原始抽取及历史记录的真实性由独立审查核实。文字判据是否完整转成图、量纲是否正确、证据内容和未登记尝试同样需外部复核。保留 `issues`、`missing`、`extra`、`failed_cases`、分项结论和原始证据。任何状态均不作制造、采购或安全放行。

## 记录规则 · Record contract

| 项目 · Item | 约定 · Contract |
| --- | --- |
| 时刻 · Time | ISO 8601 to seconds with optional 1…6 fractional digits and mandatory Z or ±hh:mm. Freeze < draw < start ≤ review. |
| 摘要 · Digests | Lowercase hexadecimal SHA-256. Header and optional requirements use `api.digest` on JSON. Files use their original bytes. |
| 各项输入 · Input | UTF-8 JSON file or `-` on stdin, up to 16 MiB. Up to 32 drawn samples, 10,000 prior keys and 32 input revisions per case. Machine and design limits also apply. |
| 标识 · ID | ASCII letter followed by up to 47 letters, digits, underscores or hyphens. |
| 证据路径 · Paths | Relative to the evidence root, use `/`, no parent traversal, links, junctions or aliases. |
| 姿态 · Poses | Compared with the first frame. A translation above 10⁻⁷ mm or a basis column change above 10⁻¹⁰ in Euclidean norm counts as model motion. |
| 退出码 · Exit | 0 tools or consistent header, 1 discrepancy, 2 invalid input or external pin mismatch, 3 consistent model records with external checks outstanding. |

## English

### Before design

1. Freeze all general tools, scripts, entry points, runtime and evaluation rules. Retain the original files, inventories, timestamps and digests. A separate role then draws the entire set and checks historical projects, examples and substantive duplicates. Give designers only the function and essential constraints. Retain the original draw, exclusion rationale and task files.
2. Use the [header](header.json) with schema 1, `freeze` and `draw`. The freeze includes `at` and three digests. The draw includes its timestamp, operator `by`, record and history hashes, nonempty `prior` list and ordered `samples`. Each sample has a unique `id`, an opaque `device` key and a `brief_sha256` of the original task bytes. Working principles are registered after design.
3. If the independent party already has structured requirements, add `requirements_sha256` using `mechrunbook.api.digest(requirements)` and optional `criteria` keyed by check ID. Each criterion has `unit, cmp, limit` with a numeric limit. Partial pinning is supported. Independently check the mapping from the original brief to the graph even when pinned.
4. Run `blind pin` before design. Independently retain `draw_sha256` covering the entire header and its ordering. Preserve a failed round as failed. Changing general tools requires a fresh freeze and new independent draw. Keep design iterations separate. Validate project scripts before using them.

### Replay every submission

Add `results` to the unchanged header as in the [full record](record.json). Keep every drawn ID. Inspect omissions, additions and failures. At least three samples and three distinct working principles are required. The preliminary identity check uses Unicode NFKC, case folding and alphanumeric characters for role names, device keys and principle labels. Check synonyms, historical omissions and aliases independently.

- Record `designer`, `reviewer`, `started_at`, `reviewed_at`, `principle`, brief digest and digests of tools, runtime and rules actually used. No designer may draw or independently assess any submission. `audit` records the independent assessment of model deliverables. Only PASS satisfies the review. Retain FAIL and UNVERIFIED outcomes and list limitations.
- Use the normalized [machine graph](../machine/graph.md) from the final design in `calculation`. Include nonempty requirements, explicit check units and design references. Each `history` entry supplies an earlier complete `inputs` set and the reported computational PASS or FAIL. Replay changes only those inputs and keeps requirements, expressions and limits fixed. Earlier failures remain visible. The final graph must pass. Empty history is permitted. Retain other model revisions, build errors and physical failures in validation evidence.
- `design_dir` and `manifest_sha256` identify a separate [design delivery](../design/README.md) per sample. Register `brief`, `selection`, `simulation`, `validation` and `independent` under `evidence`. Each has a `path` and original byte `sha256`. A document may cover multiple subjects. Review its actual content independently.

### Read the result

`review` checks records and calculations only. `draw_pinned=false` indicates no comparison against an external commitment. `verify` requires that commitment and a local evidence root. It hashes nonempty evidence files, regenerates every design and checks calculations, editable parts, sheets, assembly and BOM. It also matches the design graph against the submitted graph and requires positive mobility and a change of solved pose between frames. Physical motion, manual operation and continuous clearance require separate evidence.

The tool does not draw questions or authenticate time, identity, novelty or physical differences between principles. Independently verify original freeze materials, actual execution scope, draw and history records, full coverage of written requirements, dimensional consistency, evidence content and any unrecorded attempts. Retain `issues`, `missing`, `extra`, `failed_cases`, case results and originals. No result authorizes manufacturing, purchasing or safety release.
