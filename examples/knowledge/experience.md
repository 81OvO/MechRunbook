# 项目经验的记录、检索和复用 · Project experience

从源码根目录执行以下命令。这里的输入全为合成示例。
Run from the source root. All example data are synthetic.

```sh
python -B -m mechrunbook knowledge experience examples/knowledge/experience.json
python -B -m unittest tests.test_experience
```

## 读懂一次迁移

[请求](experience.json)引用[历史输入](experience-case.json)和[新输入](experience-target.json)。旧项目移动件的右面在行程上限恰好碰到止挡，名义间距为 40 − 32 − 8 = 0 mm。尽管八项预算未知，任何非负间隙损失都不能满足非接触要求。因此旧事实为 `FAIL`。记录保存这个观察、适用条件和复算方法。旧尺寸保留在被引用的文件中。

新项目独立给出行程、几何、两端公差损失、变形、超调和最低净空。上端名义间距为 90 − 64 − 22 = 4 mm，最坏间距为 4 − 0.4 − 0.3 − 1.5 = 1.8 mm，比要求的 1.6 mm 多 0.2 mm。下端余量为 3.5 mm。新项目计算通过，旧项目判定保持失败。所有输入都标记为假设，`engineering_release` 始终为假。

### 记录与查找

`knowledge experience` 读取一份 JSON。文件所在目录为证据根目录，无需另备资料目录。Python 接口允许显式传入该目录。下例将经验索引写入新文件，使用独占创建保护现有文件。后续可在同一目录读取该文件，重验原始资料并换用不同的查询条件。

```python
import json
from pathlib import Path
from mechrunbook import knowledge

folder = Path("examples/knowledge")
request = json.loads((folder / "experience.json").read_bytes())
index = {k: request[k] for k in ("schema", "mode", "records")}
review = knowledge.experience(dict(index, operation="record"), folder)
assert review["status"] == "PASS"
with (folder / "review-ledger.json").open("x", encoding="utf8") as output:
    json.dump(review["ledger"], output, indent=2)
ledger = json.loads((folder / "review-ledger.json").read_bytes())
search = dict(ledger, operation="search", query={"finding": "CONTACT", "status": "FAIL"})
print(knowledge.experience(search, folder)["records"])
print(knowledge.experience(request, folder)["result"]["upper"]["margin_mm"])
```

- 公共字段为 `schema=1`、`mode`（`engineering` 或 `course`）、`operation` 和 `records`。经验工具不接收商业字段。各记录需要唯一 `id`、原项目 `project`、`method`、`conditions`、`basis` 和 `source`。项目及记录标识使用 1 至 64 个 ASCII 字母、数字、点、下划线或连字符，首字符为字母或数字。
- `record` 复核所有引用，返回可持久化的 `ledger` 和计算得到的 `records`。前者保留记录请求，后者增加分类事实、缺项、结果摘要与方法说明。登记通过表示证据可复算。具体项目的计算结论在 `fact.status`。若原资料变化，所有操作都停止使用该索引。由工程师核对修订后另存新记录。
- `search` 还需非空 `query`，用 `method`、`project`、`basis`、`status`、`finding` 的任意组合做区分大小写的精确交集查询。例如上例搜索包含接触事实的失败个案。
- `reuse` 还需原记录 `id` 和 `target`。目标包含不同项目标识、适用条件、数据依据和独立的新输入引用。要求两边条件一致且符合所选方法。拒绝沿用同一文件、同一摘要或完全相同的解析输入。目标输入只从新文件读取。缺项、条件不符或新计算失败均返回 `FAIL`。预算未齐时保留能确定的结论，未知损失不会按零计。

### 适用条件与证据

| 方法 | 必需的条件 | 数据 |
|---|---|---|
| `axial_stops` | `motion=translation`、`geometry=fixed_stops`、`criterion=noncontact`、`unit=mm` | 两个固定端面间的轴向移动件。使用 `verification.clearance` 输入。历史资料也允许该函数的完整结果，工具重建输入并逐字段比对输出。 |
| `linear_disks` | `motion=piecewise_linear`、`geometry=planar_disks`、`criterion=noncontact`、`unit=mm` | 共同时间节点下分段匀速平移的圆盘。两侧均使用 `verification.sweep` 输入。段内最小距离按连续轨迹计算，时间单位 ms。 |

`source` 包含同目录 JSON 文件名 `file`、文件原始字节的小写 `sha256` 和 `pointer`。空字符串选根对象，也可用 `/reviews/0` 这样的路径选择嵌套对象。只允许字母、数字、点、连字符、下划线组成的键或十进制数组下标。限制为 128 条记录、单文件 2 MiB、合计 16 MiB。换行变化也会使摘要失效。请保存原始字节以及独立可信的摘要。哈希无法认证作者或核实测量过程。

外部工程师判断真实机构是否满足方法假设，并在 `basis` 标注 `assumed`、`computed` 或 `measured`。工具检查声明的适用条件及输入并复算。它无法证明声明属实、识别所有复制的尺寸、确认零件合规或代替安全审查。禁止把历史个案的数值当作通用限值。

## Read the transfer

The [request](experience.json) cites a [historical case](experience-case.json) and a [new project](experience-target.json). The old upper face has a nominal gap of 40 − 32 − 8 = 0 mm. Nonnegative losses cannot satisfy noncontact, even though eight budget values remain unknown. That observation stays `FAIL`. Only the method transfers. Original dimensions remain in the cited file.

The new project supplies independent geometry, travel and both end budgets. Its upper gap is 90 − 64 − 22 = 4 mm. The worst gap is 4 − 0.4 − 0.3 − 1.5 = 1.8 mm, exceeding the 1.6 mm requirement by 0.2 mm. Lower margin is 3.5 mm. The target passes on these assumptions. `engineering_release` remains false.

### Record, search and reuse

The command takes one JSON request and looks for evidence beside it. The Python example above saves a new ledger, reloads it, searches for failed cases with contact and replays a method on new evidence. The application owns persistence. Use exclusive creation or versioned files to preserve earlier revisions.

- Set `schema=1`, choose `engineering` or `course` as `mode`, and provide `operation` and `records`. Both modes exclude commercial fields. Each record needs a unique `id`, original `project`, `method`, `conditions`, `basis` and `source`. Project and record labels accept 1–64 ASCII letters, digits, dots, underscores or hyphens, starting with a letter or digit.
- `record` validates all evidence. Save the returned `ledger` to repeat the same request. Returned `records` include computed categories, missing fields, replay digests and procedural guidance. A successful record operation establishes reproducibility. Read the underlying outcome from `fact.status`. All operations stop on changed sources. Review the revision before making a new record.
- `search` requires a nonempty `query`. Combine exact case-sensitive filters on `method`, `project`, `basis`, `status` or `finding`. All filters must match.
- `reuse` requires the record `id` and a `target` containing another project ID, matching conditions, data basis and its own input reference. Reusing the same filename, digest or identical parsed input fails. Target parameters come only from the new file. Incomplete budgets, incompatible conditions and failed checks return `FAIL`. Unknowns remain unknown.

### Applicability and evidence

| Method | Required conditions | Evidence |
|---|---|---|
| `axial_stops` | `motion=translation`, `geometry=fixed_stops`, `criterion=noncontact`, `unit=mm` | Translation between two fixed end faces. Use `verification.clearance` inputs. Historical evidence can also be a complete result, which is reconstructed and compared field by field. |
| `linear_disks` | `motion=piecewise_linear`, `geometry=planar_disks`, `criterion=noncontact`, `unit=mm` | Disks translating at constant velocities within shared time segments. Supply `verification.sweep` inputs on both sides. Pairwise distance minima are continuous within each segment. Time is in ms. |

The `source` object identifies a sibling JSON `file`, lowercase `sha256` over its original bytes and a `pointer`. Use an empty pointer for the entire file or a path such as `/reviews/0` for a nested object. Keys accept ASCII letters, digits, dots, hyphens and underscores. Array indices are decimal. Limits are 128 records, 2 MiB per file and 16 MiB total. Preserve original line endings and keep trusted digests separately. Hashes do not establish authorship or measurement validity.

The engineer evaluates applicability and declares each data basis as `assumed`, `computed` or `measured`. The tool checks declared conditions and recomputes the specified tests. It cannot independently authenticate declarations, detect every copied dimension, certify conformance or authorize production. Keep case dimensions separate from general rules.
