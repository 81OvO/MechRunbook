# 冻结记录与首答记分 / Frozen ledger and first-attempt scoring

本例只有匿名编号、合成分值和模拟摘要。版本 0.0.0 和时间仅供格式测试，未出题、取题或开展外部盲验。
This example contains opaque IDs, synthetic marks and mock digests. Version 0.0.0 and times are placeholders. No external study was conducted.

~~~text
python -m mechrunbook exam tools
python -m mechrunbook exam audit examples/exam/record.json
~~~

示例规则一致，首答 40 分、94 分和未答零分，总分 134/300。第一项重试 84 分不改首答。三项实物均未验，外部需求样本为零，无外部成功率。规则通过时仍返回 UNVERIFIED 和退出码 3。规则冲突返回 FAIL 和 1，输入格式错误返回 ERROR 和 2。
The example passes the rules. The first scores of 40, 94 and 0 for an unanswered ID give 134/300. A retry at 84 leaves the first score intact. All three physical outcomes are unverified. With zero external entries an external success rate is undefined. A consistent record returns UNVERIFIED and exit 3. Rule violations return FAIL and 1. Malformed input returns ERROR and 2.

## 三次独立留存 / Three independent checkpoints

在受控保管处按顺序保存以下摘要。令 H 为 mechrunbook.api.digest，即按键排序、无额外空白、非 ASCII 字符原样保留的 UTF-8 JSON 的 SHA-256。数组顺序有效。示例的所有 *_sha256 值均使用小写十六进制。
Retain each digest separately in controlled custody at the stated time. H is mechrunbook.api.digest, SHA-256 of compact, key-sorted UTF-8 JSON with Unicode preserved. Array order matters. All *_sha256 values use lowercase hex.

1. **freeze_sha256** = H(freeze). 出题或接触资料前冻结执行者、版本、工具包、脚本、环境、评分规则指纹、历史编号与别名、计划数量、各项整数满分和通过线。其他项目脚本需先独验，冻结后不得针对题目补工具。
   Before authorship or intake lock the runner, version, tools, scripts, environment, rules, prior IDs and aliases, sample count, integer maxima and threshold. Validate project scripts independently before use. No task-specific tool changes after freeze.
2. **draw_sha256** = H({"freeze_sha256": freeze_sha256, "draw": draw}). 开始作答前锁定顺序、来源属性、匿名作者、取得时间、原文与来源记录指纹。用带时区的 ISO 时间。编号只用英文字母开头的 ASCII 字母数字、连字符或下划线，核重复时忽略大小写与分隔符。清单与历史别名、原文指纹均须核重。
   Before the first attempt commit the ordered selection, source attributes, opaque author IDs, receipt times, brief and provenance digests. Use ISO times with offsets. IDs start with a letter and allow ASCII letters, digits, hyphens and underscores. Prior IDs, aliases and brief digests participate in duplicate checks. Case and separators are ignored for identity.
3. **ledger_sha256** = H({"schema": 1, "draw_sha256": draw_sha256, "records": records, "close": close}). 结束时复核所有指纹并留存全部尝试。每次按序记录起止、评审者、原文、工具与环境、逐项分数、评审与实物结论，分别提供日志、提交物和评审记录摘要。若实物结论为 PASS 或 FAIL，另需实物证据摘要。各份证据使用独立记录。未答可省略编号或填空数组。
   At close recheck all bindings and retain every attempt in order. Record start and review times, reviewer, brief, bindings, marks by criterion, review and physical outcomes. Give distinct digests for the log, submission and assessment, plus a physical record for physical PASS or FAIL. Omit an unanswered ID from records or give an empty array.

~~~python
from mechrunbook.exam import audit

result = audit(request, expect_freeze_sha256=freeze_pin,
               expect_draw_sha256=draw_pin, expect_sha256=ledger_pin)
~~~

命令行对应 --expect-freeze-sha256、--expect-draw-sha256 和 --expect-sha256。省略任一项时，该阶段只核对记录内部一致性。提交人可重算自己的摘要。独立留存也无法单靠指纹证明来源、难度、时间、评审独立性、历史完整性、真实运行环境或证据真伪。此工具只读记分记录，不读取题目或证据文件，不作工程、安全或生产放行。
CLI equivalents are --expect-freeze-sha256, --expect-draw-sha256 and --expect-sha256. Omitted pins leave only internal checks at that stage. Submitters can recalculate their own digests. Even independent pins cannot establish provenance, difficulty, chronology, reviewer independence, completeness of history, actual runtime or authenticity. The tool reads only the ledger. It opens no briefs or evidence files and grants no engineering, safety or production release.

## 统计口径 / Interpreting counts

- external_new 仅计申报由不了解实现的外部人员在冻结后提供的高难真实新需求。public_history 是冻结前已有且冻结后首次取得的公开历史任务。agent_proxy 为代理替代，synthetic 为格式测试。后两者均在冻结后生成。四类分列，禁止合并解释为外部成绩。
  external_new requires declared new, difficult, real requests from people unfamiliar with the implementation after freeze. public_history predates the freeze but must first be obtained afterwards. agent_proxy denotes an agent substitute. synthetic is for format tests. Both are created after freeze. Keep the four cohorts separate when interpreting external results.
- 规则冲突令整份记分无效，保留各次原始分值和问题。正常记录按选中数量计满分，未答零分。first_passes 要求首答达到通过线且评审通过。recovered 单列末次纠正通过。failed_attempts 包含评审失败、评审通过但未达分数线、实物失败或尝试违规。未验与失败分列。
  A rule violation voids credit for the ledger while retaining raw attempt marks and issues. Otherwise each selected ID counts toward possible points. Unanswered IDs earn zero. first_passes requires a passing first review and marks at or above threshold. recovered tracks a passing final retry. failed_attempts counts a failed review, a passing review below threshold, a physical failure or an attempt violation. Unverified outcomes remain distinct.
- physical 按首答统计，未答归入未验。reported_external_successes 还要求 external_new 首答实物申报通过且有证据摘要。confirmed_external_successes 始终为空，真实成功须另行核证。
  physical counts first-attempt outcomes, including unanswered IDs as unverified. reported_external_successes additionally requires an external_new first attempt with a reported physical pass and evidence digest. confirmed_external_successes stays null pending independent verification.
