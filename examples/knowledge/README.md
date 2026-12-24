# 工程资料检索与复算 · Engineering sources and replay

外部设计者或模型负责读原文、选用版本和工况、判断资料是否适用并说明理由。工具仅访问显式指定的本机资料库和项目文件。它不会打开来源网址、启动模型服务或作合规判断。

[资料卡](catalog.json)、[试验记录](synthetic.md)和[报价样例](offer.md)均为合成数据。样例将 0.24 kN 换算为 240 N，需求 140 N 乘以 1.5 得到 210 N，选型后校核余量 30 N。工程示例另绑定合成报价。若检出冲突或来源失效，应先核对原件，修正后另存新交付。

## 运行 · Commands

从源码根目录运行，每次使用新的输出目录。也可使用 `./MechRunbook.ps1 knowledge tools`。

~~~sh
python -B -m mechrunbook knowledge tools
python -B -m mechrunbook knowledge search examples/knowledge/search.json --library examples/knowledge
python -B -m mechrunbook knowledge resolve examples/knowledge/resolve.json --library examples/knowledge
python -B -m mechrunbook knowledge run examples/knowledge/run.json --library examples/knowledge --out lesson
python -B -m mechrunbook knowledge run examples/knowledge/engineering.json --library examples/knowledge --out review
python -B -m mechrunbook knowledge verify review --library examples/knowledge
python -B -m mechrunbook machine verify review/machine
python -B -m mechrunbook knowledge experience examples/knowledge/experience.json
~~~

~~~python
from pathlib import Path
import json
from mechrunbook import knowledge

library = Path("examples/knowledge")
def read(name):
    return json.loads((library / (name + ".json")).read_bytes())

matches = knowledge.search(read("search"), library)
facts = knowledge.resolve(read("resolve"), library)
assert facts["status"] == "PASS" and facts["values"]["loadRating"] == 240
result = knowledge.run(read("run"), library, out="local-check")
assert result["machine"]["checks"]["reserve"]["margin"] == 30
assert knowledge.verify("local-check", library, expect_sha256=result["manifest_sha256"])["verified"]
~~~

## 资料和引用

- 库根目录的 `catalog.json` 包含整数 `schema` 1 和 `cards` 列表。每张卡使用唯一 `id`，指定 `kind`、`title`、书目或链接 `source`、版次 `edition`、`scope` 标签、`status` 和有效期 `valid_from`、`valid_to`。日期格式为 YYYY-MM-DD，两端包含在内，非报价卡允许一端或两端为空。只能绑定声明为 active 的记录。工具不推断最新版或第三方有效状态。
- 资料可归为 standard、handbook、catalog、manufacturer、material、fatigue、process、tolerance 和 offer。标准版次元数据只支持查版。材料和疲劳记录须分别审阅牌号、状态、应力比、寿命和数据来源。精度、工艺与厂商参数需要确认适用系列和工况。历史经验类 experience 仅供检索。跨项目复用请使用[经验记录与独立复算](experience.md)。
- `file` 指向同目录下获得合法访问权限的 UTF-8 文件，`sha256` 为原始字节的小写 SHA-256。资料文件名用字母或数字开头，后接 ASCII 字母、数字、点、下划线或连字符，不得有路径分隔符、链接或硬链接。克隆源码需保持受核文件的原始换行。单份 JSON 不超过 8 MiB，证据文本不超过 16 MiB，附加原件不超过 128 MiB。
- 本地原始文本用 `basis=original`。从原件人工读取并整理的短记录用 `basis=transcription`。此时可另记 `original_sha256`，只有同时提供 `original_file` 才会复核原件字节。复核原件的摘要仍须另行审阅转录是否准确、授权是否允许引用。缺少原件时 `original_checked` 为 false。
- 每项 `facts` 均有 `value`、`unit`、`locator` 和 `evidence`。定位写清页码、表行、条目或网址内栏目。证据为与本地文件完整一行完全相同的短文字。数值写成 `capacity = 2.4e-1 kN` 或 `0.24 kN`，有符号十进制数和单位间留空格，无量纲单位写 `1`。文本用 `text` 并写原值或 `key = 原值`。工具核对行、数值与单位，不能自动证明页码、上下文或引用语义。引文结果保留定位和证据行摘要。
- 搜索使用 [search.json](search.json)，所有词按不区分大小写的子串匹配编号、标题、来源、类别、版次、标签和事实名。可指定 kind。匹配记录逐项显示有效性及来源异常。使用 [resolve.json](resolve.json) 绑定时，逐项写出 `cards`、`fact`、`edition`、`unit`、非空 `scope` 和 `reason`。每条指定记录都须覆盖请求的标签。只在明确列出的候选中比较，单位必须同量纲，换算后须一致。缺项、版次不符、冲突、过期和来源失效会阻止执行。角度换算使用浮点圆周率，支持的单位由 `knowledge tools` 列出。
- [run.json](run.json) 使用同一绑定格式并增加 [machine](../machine/graph.md)。每个绑定名必须在节点参数或校核实际值中显式引用，例如 `$inputs.loadRating`，不能覆盖已有输入。引用记录中的 `used_by` 标出直接读者，间接依赖见图中 `trace`。硬约束仍由项目独立指定。
- [工程选型](engineering.json)的 select 候选须逐一提供有时效的 offer 卡。卡 ID 与候选 ID 一致，原文行形如 `Q = 75 CNY`。卡片同时声明 `currency`、起止日期、供应情况 `availability` 和含数量、税费、运输等口径的 `terms`。报价单位支持 CNY、USD、EUR、GBP、JPY、HKD、CAD、AUD、SGD、CHF、KRW、INR 和 TWD。绑定加 `quote=true` 后直接传给同名候选的 quote。也可让 amount 直接引用金额并显式匹配来源卡 ID 和币种。禁用汇率推算、公式改价或一价多用。供应状态和报价口径需要人工复核。课设模式在查询前排除 offer，执行前剔除图中可选报价。请勿把商业信息写进普通卡、文字、标识符或其他字段。
- `run --out` 保存 request.json、result.json、manifest.json，成功绑定后另有 machine 目录。复验时重新读取资料库、计算所有输出并逐件比对，查验日期沿用请求里的 `as_of`。换日期须另起计算。可信原清单摘要可用 `verify --expect-sha256 HEX` 传入。无独立摘要时复验只证明当前资料与结果内部一致。结果依赖本地资料库，交付没有复制第三方原件。退出码 0 表示通过，1 表示无有效匹配、资料问题或设计失败，2 表示请求、文件或复验错误。工具输出不构成制造、采购或安全批准。

## English

Run the commands above from the source root with Python 3.12+ and new output directories. The designer or external model reads the source and decides applicability. These tools inspect a local library without following URLs, calling a model service or approving compliance. The [catalog](catalog.json), [bench data](synthetic.md) and [offer](offer.md) are synthetic. A 240 N fixture supports the illustrative 140 N demand times 1.5 with 30 N remaining.

1. Put schema 1 and a list of cards in catalog.json. Identify each by id, kind, title, source, edition, scope tags, status and inclusive validity dates. Provide an explicit YYYY-MM-DD review date in `as_of`. Noncommercial records may have open date bounds. Only records marked active are eligible. Review whether the edition is current. Standard metadata alone cannot establish compliance. Check material state, fatigue conditions, manufacturing process and supplier applicability separately.
2. Point `file` at a permitted UTF-8 sibling and supply its raw lowercase SHA-256. Preserve line endings. Use a simple ASCII basename, without links. Limits are 8 MiB for JSON, 16 MiB for text and 128 MiB for a separate original. Use `basis=original` for original text and `basis=transcription` for manual notes. A recorded `original_sha256` remains unchecked unless paired with `original_file`. Matching original bytes cannot establish transcription accuracy.
3. Record value, unit, locator and evidence for every fact. Use a complete source line like `rating = 2.4e-1 kN` or `0.24 kN`, with whitespace before the unit. Use `1` for ratios. For `text`, give the exact value or `key = value`. The tool checks the local line and value. Page references, meaning, license and suitability still need review. Citations keep the locator and evidence-line digest.
4. [Search](search.json) matches all case-insensitive terms against metadata, tags and fact names. Optionally filter by kind. Review each match and its issues. [Resolve](resolve.json) pins card IDs, fact, edition, desired unit, required tags and reason. Every listed record must be eligible and agree after compatible conversion. Conflicts are checked only across those IDs. Missing records, changed files, bad editions, incompatible units and expired records block execution. See `knowledge tools` for units. Historical experience cards are searchable only. Use [experience](experience.md) for transfer with a new calculation.
5. [Run](run.json) adds a [machine graph](../machine/graph.md). Reference each bound input explicitly, e.g. `$inputs.loadRating`. Existing inputs cannot be overwritten. Review `used_by` on each citation and the graph trace for downstream effects. In [engineering mode](engineering.json), each explicit select candidate requires its own dated offer with matching ID, terms, availability, currency and an exact line like `Q = 75 CNY`. Bind the quote directly via `quote=true`, or reference its raw amount alongside matching source ID and currency. Formulas, substitution and reuse are rejected. Confirm quantity, tax, freight and availability separately. Course mode excludes offer cards and strips optional graph quotes. Keep all commercial data in designated fields.
6. A delivery stores the request, result and manifest plus machine files after successful binding. Original sources stay local. Verification rereads the library, reruns the recorded review date and compares every byte. Rerun with a new date to check current eligibility. Pin an independently retained manifest with `--expect-sha256 HEX` to detect complete replacements. Without a pin, replay proves internal consistency only. Exit codes are 0 for success, 1 for missing or failed evidence or design, and 2 for malformed input or replay errors. No manufacturing, purchasing or safety release is implied.
