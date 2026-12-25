# 诊断、联动修正与复验 · Diagnosis, linked repair and replay

~~~sh
python -B -m mechrunbook diagnose tools
python -B -m mechrunbook diagnose search examples/diagnose/study.json
python -B -m mechrunbook diagnose rebuild examples/diagnose/study.json --expect-sha256 SEARCH_SHA256 --out linked-review
python -B -m mechrunbook diagnose verify linked-review --expect-sha256 MANIFEST_SHA256
python -B -m unittest tests.test_diagnose
~~~

将 `SEARCH_SHA256` 和 `MANIFEST_SHA256` 分别替换为上一步在外部保留的 `search_sha256` 和 `manifest_sha256`。搜索只需 Python 3.12+ 标准库。重建和复验还需要可选的 OCP。示例后三条工具命令均按预期退出 3。测试在缺少 OCP 时跳过几何部分。

Replace `SEARCH_SHA256` and `MANIFEST_SHA256` with the separately retained `search_sha256` and `manifest_sha256` from the preceding steps. Search runs with the Python 3.12+ standard library. Rebuild and verify also need OCP. The three study commands return 3 for this example. Geometry tests skip when OCP is absent.

~~~python
from pathlib import Path
import json
from mechrunbook import diagnose

study = json.loads(Path("examples/diagnose/study.json").read_bytes())
report = diagnose.search(study)
print(report["diagnosis"], report["secondary"], report["changes"])
result = diagnose.rebuild(study, out="new-review", expect_sha256=report["search_sha256"])
print(result["status"], result["selected"], result["impact"]["changed"])
check = diagnose.verify("new-review", expect_sha256=result["manifest_sha256"])
assert check["verified"]
~~~

## 中文

### 从失败记录开始

保留初版输入、原始观测、偏差与方法来源。先检查量纲、约束独立性和测量边界。外部 Agent 说明把症状转成计算判据的理由，分清实测、推算和假设。项目脚本需先经独立算例验证。以[此例](study.json)为起点，按实际需求填写以下字段。

- `schema` 固定为 1，`source` 写症状、出处和适用边界。`calculation` 使用[整机计算图](../machine/graph.md)。把不可变工况和指标放进 `requirements`，把可调设计值放进 `inputs`。固定节点、判据、假设、结构定义和图签。每个限值只能引用要求或常量。将计算结果和硬门槛分开，避免让调参同时改变验收标准。
- `domains` 以顶层可调输入名为键，每项必须有 `unit`、`source`、正数 `scale` 和 `values`。列出含原值的不同数值。单位与图中值须一致，尺度按可接受的单次调整量选取。表中未列的输入全程保持原样。搜索不依赖装配，若要重建，初次搜索时就要按[设计交付](../design/README.md)同时提供 `assembly` 和 `sheets`，在多个配套件和关节处引用共同参数。原设计须能生成文件，可带校核或运动失败。
- 调用方核查材料数据、单位、物理约束和修改范围。课设输入和证据全程去价。沿用整机图对可选旧报价容器的清理规则，其他明确的商业字段和常见价格词会被拒绝。公式里的 `$inputs` 等仍为正常数据引用。工程模式的修复按改动规模排序，涉及选型须另行按技术、安全、制造及报价供货要求审查。

### 诊断与选择

`baseline` 保留初版结果。`diagnosis` 从每个失败节点或判据回溯数据引用。`calc` 的已知输出按字段追溯，阻断路径及其他操作按节点保守追溯。`outside_dependency` 只针对该症状。`hypotheses` 以其他坐标相同的一对试算检验单项作用，分类见下表。模型中的响应不能单独证明实体根因。

遍历各坐标的笛卡尔积，按名称和数值升序赋试算编号，跳过原始组合。每次重新计算整图，不复用旧结果。`trials` 保留 `resolved`、`regressions`、全套校核和新输出摘要。`secondary` 列出原问题缓解时产生的新问题、首次证据和对照。`incomplete` 标示计算出错的组合。`minimal_sets` 列出在已算合格结果中按集合包含关系最小的改动集及示例。

先取全部节点和判据都通过的组合，再按改动项数、各项绝对变动除以相应尺度后的总和、试算编号排序。`corrected` 对首选另做一次完整复算，`revalidation` 比较影响范围、独立分支和每项新旧判据。工具不会自动填补缺失来源或放宽判据。无解结论限于给定网格。有试算错误时还须检查未覆盖点。

### 跨件重建与核验

`rebuild` 以原请求重做搜索，拒绝过时摘要。在同一设计生成器中重建 `before/` 与最多四个合格改动，遇到首个装配、零件和计算全过的方案即停。生成成功但验收失败的候选保留在 `rejected/`，生成异常留在 `trials`。`after/` 是最终候选，可能不同于 `model_choice`。`impact` 分别标明几何、图纸、物料清单、运动和质量变化，逐文件列出变化与未变化项。图签版次固定，正式发图需另行受控修订。

重建写入新目录，随后从磁盘输入复算。`verify` 按独立清单摘要核对输入，重做搜索、重建每个尝试并逐件比对，包括图纸、明细、STEP 与失败记录。也可对 `before/` 和 `after/` 分别使用 `design verify`。`verified=true` 表示结果可重现，失败仍保留。`REBUILD_LIMIT` 表示还有计算合格项未作几何验证。只有装配失败而计算图通过时，工具报告 `ASSEMBLY_ONLY_FAILURE`，此时需先把物理症状纳入独立可复算的判据。

### 手算示例

沿用[装配审查例](../design/review.json)，保留给定运动关系和假设密度。滑块右边界为起点 + 18 mm 行程 + 半边长。初版为 10 + 18 + 6 = 34 mm，最低要求 39 mm。单改起点或边长均不足。起点变为 13 mm，边长增至 16 mm，可达 39 mm，但 24 mm 宽的底板单侧只余 4 mm，低于 5 mm 要求。底板加宽至 26 mm，长度随选型从 80 mm 增至 100 mm，端距变为 11 mm。厚度保持 6 mm。36 个组合含原值，6 个通过整图，首选 `T0015`。滑块和底板的实体、图纸与 BOM 改变，转轮保持原样。传动关系仅由方程规定，仍需核查实物传动、强度、安全及连续干涉。

## 状态与限制 · Outcomes and limits

| 字段或代码 · Field or code | 含义 · Interpretation |
| --- | --- |
| `SINGLE_RESOLUTION` | 单改可消除症状 · A single change clears this symptom |
| `CONTEXTUAL_RESOLUTION` | 需配合其他改动 · A paired observation shows resolution with other changes present |
| `CHANGES_RESPONSE` | 仅证实响应改变 · Observed change in status or margin only |
| `NO_OBSERVED_EFFECT` | 有依赖但未见作用 · No effect observed over the tested grid |
| `INCOMPLETE` | 有组合无法求解 · Evaluation errors limit the conclusion |
| 输入 · Input | UTF-8 JSON file or `-`, raw and normalized up to 4 MiB, nested tool limits still apply |
| 参数域 · Domain | 1…16 scalar axes, 2…64 values per axis, 4,096 combinations including baseline |
| 执行量 · Work | Combinations × (nodes + checks) ≤ 131,072. Trial records ≤ 64 MiB. Up to four candidate design rebuilds. |
| 退出码 · Exit | 0 discovery or healthy baseline, 1 unresolved, 2 invalid input or replay error, 3 conditional model repair |

## English

### Start with evidence of the failure

Preserve the original observations and design, measurement conditions and symptom. The external agent explains how the observation becomes a testable criterion and distinguishes measurements, calculations and assumptions. Validate project scripts independently. Adapt the [study input](study.json) to the problem.

- Use schema 1 and describe the observation, source and scope in `source`. Use a [machine graph](../machine/graph.md) as `calculation`. Place fixed operating conditions and criteria in `requirements` and adjustable values in `inputs`. Freeze all nodes, checks, assumptions, assembly definitions and sheet specifications. Limits can use constants or requirements only. Keep the acceptance standard independent of the proposed adjustment.
- `domains` maps top-level scalar input names to `unit`, `source`, positive `scale` and distinct `values` including the initial value. Use the graph's units and choose a scale representing a meaningful adjustment. Other inputs remain fixed. A calculation can stand alone. To rebuild, include both `assembly` and `sheets` from the [design workflow](../design/README.md) in the initial search. Reference shared variables from mating parts and joints. The initial design must be buildable, although checks or motion may fail.
- Review physical constraints, units, material data and allowable changes. Keep all economic data out of course studies. The graph strips recognized optional legacy quote containers. The study rejects other explicit commercial fields and common price terms. Formula references such as `$inputs` remain valid. Engineering repairs rank by change size. Review technical, safety, production and supply evidence separately before ordering components.

### Diagnose and choose

`baseline` preserves the starting result. `diagnosis` follows references upstream from each issue. For known `calc` outputs it traces fields. Blocked paths and other operations use conservative node-level dependencies. `outside_dependency` refers to this symptom only. `hypotheses` compares trials differing in one variable with all other coordinates held fixed. The table explains the outcomes. These model responses leave physical cause unconfirmed.

Enumerate axes in name order and values in ascending order, assigning trial IDs after skipping the baseline. Each trial recomputes the entire graph. `trials` records `resolved`, `regressions`, checks and digests. `secondary` documents the first witness of each new issue that appears while clearing an initial issue. `incomplete` identifies computation errors. `minimal_sets` retains inclusion-minimal change sets among successful evaluations with a witness for each.

Keep combinations where every node and check succeeds. Rank by number of edits, then the sum of absolute changes divided by their respective scales, then trial ID. `corrected` recomputes the preferred design from scratch. `revalidation` compares affected nodes, independent branches and every check. No limit is relaxed. An unsuccessful search covers only its finite grid and excludes any unevaluable points.

### Rebuild linked parts and verify

`rebuild` reruns the search and rejects a stale digest. It uses the design generator for `before/` and up to four passing trial designs, stopping at the first successful combined review. Inspect rejected design bundles under `rejected/` and generation errors in `trials`. The chosen `after/` may differ from `model_choice`. `impact` lists changed and unchanged files, geometry, sheet, parts list, mass and motion differences. Title blocks stay fixed. Manage issue revisions separately before publication.

Rebuild writes a fresh directory, then replays it from disk. `verify` checks the independently retained manifest digest, repeats the search, regenerates all attempts and compares every file including drawings, STEP data, bills of materials and failure evidence. Both `before/` and `after/` also support `design verify`. A reproducible failure remains failed even when `verified` is true. `REBUILD_LIMIT` means additional model candidates remain untested in the assembly. `ASSEMBLY_ONLY_FAILURE` means the graph passed initially but the assembly failed. Capture that symptom in an independently testable calculation before searching again.

### Worked example

The [assembly example](../design/review.json) supplies the imposed motion and assumed densities. The right edge is the start position plus 18 mm travel plus half the block side. The initial reach is 10 + 18 + 6 = 34 mm against a 39 mm minimum. Neither available change alone suffices. Starting at 13 mm with a 16 mm side gives 39 mm, but the 24 mm deck leaves only 4 mm on each side against 5 mm required. Increase the width to 26 mm. Stock selection increases deck length from 80 to 100 mm, giving 11 mm end margin. Thickness stays at 6 mm. Six of 36 combinations pass. Trial `T0015` ranks first. The block and deck solids, sheets and BOM data change. The wheel stays unchanged. Physical transmission, strength, safety and continuous interference still need review.
