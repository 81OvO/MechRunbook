# 悬臂截面优化 · Cantilever section design

同一根 300 mm 钢悬臂，工程初筛会选 14 × 22 × 1 mm 矩形管，课程设计会选 12 × 16 mm 实心矩形。两者都通过六项约束。前者按示例单价更省，后者少一道内轮廓去毛刺工序。这里的简易程度取决于选用的型材与工艺假设。

The same 300 mm cantilever leads to two choices. At the illustrative rates a 14 × 22 × 1 mm tube has the lowest estimated cost. For coursework a 12 × 16 mm solid bar meets the same requirements with one fewer deburring operation. Both pass all six checks. The simplicity model assumes ready-made stock.

## 运行与复算 · Run and replay

在源码根目录使用 Python 3.12 标准库。每次导出选一个新目录。示例共用工况和网格，分别使用[工程输入](engineering.json)与[课设输入](course.json)。无需安装 CAD。

Run from the repository root with Python 3.12. Choose a new output directory for each run. The examples share the same loads and search grid. Only the standard library is needed.

~~~sh
python -B -m mechrunbook optimize tools
python -B -m mechrunbook optimize solve examples/optimize/engineering.json --out beam-engineering
python -B -m mechrunbook optimize solve examples/optimize/course.json --out beam-course
python -B -m mechrunbook optimize verify beam-engineering
python -B -m mechrunbook optimize verify beam-course
~~~

打开两个目录的 `report.html`。点选散点或候选编号可查看截面、端载刚度、各项实算值和裕量。用“对照”切换到另一种截面的首选可行解，查看与推荐项的差值。按淘汰原因筛选可定位冲突，筛选只改变下表。图内重合点可用编号区分。打印只包括当前页。

Open each `report.html` and choose **English**. Select a point or a candidate ID to inspect the section, tip stiffness, limits and margins. **Compare** shows the highest-ranked feasible alternative from the other family when available. Use the table to distinguish overlapping points, sort by iteration, or filter rejections. Filters apply to the table only. Printing includes its current page.

| 示例结果 / Example results | 工程 / Engineering | 课设 / Coursework |
| --- | ---: | ---: |
| 迭代 / Evaluated | 288 | 288 |
| 可行 / Feasible | 140 | 140 |
| Pareto 前沿 / Pareto set | 19 | 25 |
| 推荐 / Selection | `T-14x22x1` | `S-12x16` |
| 质量 / Mass (kg) | 0.15912 | 0.44928 |
| 重量 / Weight (N) | 1.56043 | 4.40593 |
| Y 向刚度 / Y stiffness (N/mm) | 103.196 | 95.5733 |
| 端挠度 / Tip travel (mm) | 0.96903 | 1.04632 |
| 根部弯应力 / Root bending stress (MPa) | 74.6156 | 58.5938 |
| 基频 / First bending frequency (Hz) | 181.436 | 111.759 |
| 屈曲系数 / Buckling factor | 12.3820 | 13.2647 |
| 简易程度 / Parts, joints, operations, inner contours | 1, 0, 3, 1 | 1, 0, 2, 0 |

工程示例的推荐项材料 4.46 元、切断 1.00 元、内外去毛刺合计 0.40 元，共 5.86 元。工程输入下的实心对照项合计 12.23 元。单价仅作演示。课设可省略整个 `prices`，即使提供该字段，筛选、排序、并列决策、导出和复算也都不使用。

In the engineering example the tube costs CNY 4.46 for stock, 1.00 for cutting and 0.40 for deburring. That totals CNY 5.86 against 12.23 for the solid alternative, using assumed rates. In course mode, omit `prices`. If supplied, it is discarded before evaluation and export, including tie-breaking and replay.

## 改变一个条件 · Change one assumption

将管料提高到每公斤 80 元，工程推荐改为实心件。下例同时检查课设结果保持不变。再把质量上限压到 0.01 kg，此网格没有可行项。

Raise the tube rate to CNY 80/kg. Engineering switches to the solid section and the entire coursework result stays identical. A 0.01 kg cap leaves this grid infeasible.

~~~python
import json
from pathlib import Path
from mechrunbook.optimize import solve

folder = Path("examples/optimize")
engineering = json.loads((folder / "engineering.json").read_bytes())
course = json.loads((folder / "course.json").read_bytes())
assert solve(engineering)["recommended"] == "T-14x22x1"
engineering["prices"]["tube"]["stock_fen_per_kg"] = 8000
assert solve(engineering)["recommended"] == "S-12x16"
assert solve(course) == solve(dict(course, prices=engineering["prices"]))
course["limits"]["max_mass_kg"] = 0.01
result = solve(course)
assert result["status"] == "FAIL" and result["recommended"] is None
~~~

## 文件和判定 · Files and status

| 文件 / File | 内容 / Contents |
| --- | --- |
| `input.json` | 规范化输入，课设不含价格 / Normalized input, rates removed for coursework |
| `results.json` | 推荐、前沿、全部候选和复算 / Choice, frontier, candidates and recheck |
| `candidates.csv` | 候选指标和淘汰原因 / Metrics and rejection reasons |
| `checks.csv` | 每项的限值、裕量和判定 / Limit, margin and verdict for each check |
| `pareto.csv` | 可行集中的非支配项 / Nondominated feasible candidates |
| `report.html` | 离线双语交互报告 / Self-contained bilingual report |
| `manifest.json` | 其余六件的 SHA-256 / SHA-256 of the other six files |

省略 `--out` 可从标准输出获取全部 JSON。用 `-` 从标准输入读取请求。工具目录或可行解返回 0，合法无解返回 1，输入、计算或文件错误返回 2。`verify` 在原目录逐字节核对七件，遇到无解仍保留退出码 1。请单独保存批注或截图，以免目录多出文件。

Omit `--out` for full JSON on stdout, or pass `-` to read a request from stdin. Exit 0 means tool discovery or a feasible result. Exit 1 means a valid search found no feasible section. Exit 2 indicates an input, calculation or file error. Verification recomputes all seven files byte for byte, retaining exit 1 for a verified infeasible case. Keep notes and screenshots outside the study directory.

[方法、单位与适用边界 / Method, units and limits](METHOD.md) · [独立梁有限元 / Beam finite elements](../fea/README.md)
