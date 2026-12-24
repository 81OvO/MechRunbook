# 实心扁钢悬臂设计 Agent · Solid cantilever design agent

在 [任务书](brief.json) 里，把长度、载荷、限值和成品要求写成带单位的条款。Agent 把每条要求映射到计算输入，筛选候选扁钢，调用[梁有限元](../fea/README.md)复核，依据失败项更换尺寸并重新计算。通过后才生成[成品图与检查表](../manufacture/README.md)。整个过程离线运行，采用确定性规则。

The [brief](brief.json) sets out dimensions, loads, limits and finishing requirements in explicit units. The agent converts each clause, screens solid sections, calls the [beam solver](../fea/README.md), uses failed checks to narrow the choices and verifies each replacement. Only a verified section receives a [drawing and inspection package](../manufacture/README.md). The loop uses deterministic local rules.

## 复现一次纠错 · Replay a correction

在源码根目录用 Python 3.12 运行。选择新目录。Open `review/report.html` after the run. Use a fresh destination for each brief.

~~~sh
python -B -m mechrunbook agent tools
python -B -m mechrunbook agent run examples/agent/brief.json --out review
python -B -m mechrunbook agent verify review
python -B -m mechrunbook fea verify review/studies/01
python -B -m mechrunbook fea verify review/studies/02
python -B -m mechrunbook manufacture verify review/drawing
~~~

第一次按 300 mm 名义长度和 10 kg 端部载荷做单向初筛，选 20 × 12 mm。随后按成品最长 300.2 mm 加上 100 N 侧向力复核。下表列出两轮结果，限值始终为 1.5 mm 和 85 MPa。首轮失败后，按这两项重新筛选，22 × 12 mm 仍超应力限值，直接排除。24 × 12 mm 再验通过。其他三个限值同样保持不变。

The nominal screen uses a 300 mm beam and a 10 kg end load. Verification adds the specified 100 N lateral force at the maximum finished length, 300.2 mm. The failed deflection and stress checks trigger another analytical screen. It eliminates 22 × 12 mm on stress. The agent then runs a new finite element study on 24 × 12 mm. All five limits stay fixed.

| 轮次 / Attempt | 宽 × 厚 / mm | 挠度 / Deflection ≤ 1.5 mm | 应力 / Stress ≤ 85 MPa | 结果 / Result |
| --- | --- | ---: | ---: | --- |
| 1 | 20 × 12 | 1.557657 | 98.857424 | 更换截面 / Replace |
| 2 | 24 × 12 | 1.257509 | 77.169381 | 出图 / Draw |

## 选用示例 · Example outcomes

| 输入 / Input | 目的 / Scenario | FEA 次数 / Runs | 终止 / Stop | 交付 / Selection |
| --- | --- | ---: | --- | --- |
| [engineering.json](engineering.json) | 工程费用优先 / Lowest estimate | 1 | VERIFIED | B20x12 |
| [course.json](course.json) | 同一功能下工序最少 / Fewest operations | 1 | VERIFIED | B24x12 |
| [repair.json](repair.json) | 结构化参数，与任务书等价 / Same loads as brief | 2 | VERIFIED | B24x12 |
| [impossible.json](impossible.json) | 500 N 侧向力，候选用尽 / Stock exhausted | 1 | EXHAUSTED | 无图 / No drawing |
| [budget.json](budget.json) | 只许复核一次，尚有候选 / Attempt limit reached | 1 | BUDGET | 无图 / No drawing |
| [missing.json](missing.json) | 缺端部质量 / Missing payload | 0 | MISSING | 无图 / No drawing |

只对指定的库存、模型和约束作出判断。`EXHAUSTED` 表示没有剩余候选，`BUDGET` 表示仍有未验候选。缺少必需字段返回 `MISSING` 和字段路径。以上三种都返回 `FAIL/1`，文件复验成功时仍保留设计结论。通过返回 `PASS/0`。未知字段、非法数值、求解不收敛和复验差异返回 `ERROR/2`。

The decision applies only to the supplied stock, model and requirements. `EXHAUSTED` means there is no candidate left. `BUDGET` leaves options untested. `MISSING` lists absent fields. These stops return `FAIL/1`, including when the files replay consistently. A verified design gives `PASS/0`. Invalid inputs, numerical failure or evidence differences give `ERROR/2`.

## 任务书与约束 · Brief and constraints

使用 `schema: 1`，指定 `mode`、`drawing`、`revision`、`stock`、`max_attempts` 和工程模式的 `prices`。其余内容选择 `requirements` 条款列表，或使用 `task`、`limits` 和 `finish` 三组参数。支持 [brief.py](../../mechrunbook/agent/brief.py) 列出的中英文名称、单位和比较符。条款必须逐项明确。重复项、未知名称、反向不等式或混用两种输入均报错。

Provide schema 1, mode, drawing, revision, stock, attempt count and engineering prices where applicable. Choose either a list of named `requirements` or the three structured groups below. Use the supported Chinese or English labels and units in [brief.py](../../mechrunbook/agent/brief.py). Duplicate clauses, unsupported labels, reversed comparisons and mixed input formats raise errors.

| 字段 / Field | 单位或范围 / Unit or range |
| --- | --- |
| `task.span_mm` | 公称长度 / nominal length, integer 100–3000 mm |
| `task.payload_kg` | 端部质量 / static payload, 0.001–100000 kg |
| `task.side_N` | 有符号侧向力 / signed force ±1000000 N, 0 or magnitude ≥ 1e−8 N |
| `task.compression_N` | 独立轴压工况 / separate compression, 0.001–1000000 N |
| `limits.max_deflection_mm`, `max_stress_MPa`, `max_mass_kg` | 挠度、弯曲正应力、梁自重质量上限 / maximum tip travel, bending stress and beam mass |
| `limits.min_frequency_Hz`, `min_buckling_factor` | 空梁基频与屈曲系数下限 / minimum unloaded frequency and buckling factor |
| `finish.lower_mm`, `upper_mm`, `ra_um` | 长度偏差和底面 Ra / deviations −5…0 and 0…5 mm, positive span, Ra 0.05–50 µm |
| `stock[]` | 1–128 种不同成品截面 / unique finished sections |
| `width_mm`, `thickness_mm`, `blank_width_mm` | 宽 5–300、厚 1–200、料宽 5–1000 / integer mm, blank width ≥ width ≥ thickness |
| `max_attempts` | 整数 1–32 / integer FEA budget, 1–32 |

各功能限值范围均为 1e−8 至 1e10，用字段名指定的单位。成品尺寸偏差和 Ra 最多三位小数。图号和版次沿用制造工具的规则。最短长度至少为最大成品宽度的十倍。这里把工序简化为切断和精整，毛坯更宽时另计一次修边。课设优先工序数，再按成品截面积、方案编号打破并列。即使提供 `prices`，课设也在决策和输出前删除。

All five limits use the units in their field names and accept 1e−8 through 1e10. Finish values have up to three decimal places. Drawing and revision follow the manufacturing tool. The shortest length must be at least ten times the largest finished width. The simplified route counts cutting, finishing and one extra edge trim if required. Coursework ranks by operation count, finished area and ID. Pricing is discarded before any course calculation or export.

工程模式先比较总费用，并列时采用同样的工序、截面积和编号顺序。`prices.source` 是可追溯的参考编号。下列四项均为 1–10000000 的整数。材料费以公称长度、毛坯宽度和成品厚度计算质量，乘 `stock_fen_per_kg` 后四舍五入到分，再加 `cut_fen`、按需计入的 `trim_fen` 和 `finish_fen`。示例费率是演示假设。按此计法 20 × 12 mm 为 11.79 + 1.00 + 0.50 + 0.80 = 14.09 元，24 × 12 mm 为 15.28 元。未询价、核实供货或计入夹具、税运及其他损耗。

Engineering ranks first by total estimated cost, then operations, area and ID. Use a traceable `prices.source` reference and four positive integer rates up to 10000000. Multiply nominal blank mass by `stock_fen_per_kg`, round half up to a whole fen, then add cutting, applicable trimming and finishing. At the illustrative rates, 20 × 12 mm costs CNY 14.09 against CNY 15.28 for 24 × 12 mm. No quotes, stock availability, tooling, freight or taxes have been verified.

## 验证方法与边界 · Verification model

- 初筛取名义长度和重力载荷。端部力为 `−9.80665 × payload_kg` N。复核采用最大成品长度，同时施加指定侧向力和重力载荷。端部挠度取两向合成，根部正应力取最不利角点。梁质量、空梁弯曲基频和独立轴压屈曲均按同一长度计算。每轮调用 16 和 32 单元的 Euler–Bernoulli 梁求解，力学指标取解析值与有限元值中较不利者。质量用十进制体积乘密度判定含等上限，保留求解器原值。二者相对差超过 1e−14 时报错，此数值检查不改变质量上限。任何求解器模型告警均阻止该候选出图。
- Nominal screening uses gravity at the tip. Verification applies simultaneous X side force and Y gravity at maximum length. It checks resultant tip travel, peak corner stress, beam mass, bare-beam first bending frequency and separate axial buckling. Each call uses 16 and 32 Euler–Bernoulli elements and checks the less favorable mechanical response. The inclusive mass limit uses decimal volume times density. A relative disagreement with solver mass above 1e−14 raises an error without changing that limit. A solver warning blocks delivery of that candidate.
- 制造坐标 X、Y、Z 分别对应有限元的 Z、X、Y。根端固支，梁沿制造 X 轴。宽沿 Y，厚沿 Z。长度上下偏差与底面 Ra 进入成品图。宽厚为公称尺寸。假定 S235JR，E = 210000 MPa、ν = 0.3、ρ = 7800 kg/m³。
- Drawing axes X, Y and Z correspond to solver Z, X and Y. The root is clamped and the span runs along drawing X. The drawing includes length deviations and underside Ra. Width and thickness are nominal. The assumed steel properties above are fixed.
- 静力未加梁自重，模态不含端部附加质量。轴压、空梁模态与横向弯曲分别计算。未验连接、局部应力、疲劳、截面公差、几何非线性、实际供货或承载安全。仅供方案评审。
- Static loading omits beam self-weight. Modes exclude attached payload mass. Compression, vibration and transverse bending are separate studies. Connections, local stresses, fatigue, section tolerances, geometric nonlinearity and physical safety require separate review.

## 证据与 Python 接口 · Evidence and Python API

`input.json` 保存任务书，`trace.jsonl` 记录条款转换和执行顺序，`results.json` 保留每轮的约束、实算值和淘汰依据。打开 `report.html` 查看图表。每轮独立保留 `studies/NN/`，通过后生成 `drawing/`。另外保存命令返回的 `manifest_sha256`，复验时传 `--expect-sha256 HASH` 防止整套文件被替换。

`input.json` records the brief. `trace.jsonl` records clause conversion and execution order. `results.json` holds the thresholds, computed values and feedback for every attempt. See `report.html`, the per-attempt folders in `studies/` and the final `drawing/` on success. Retain the returned manifest digest independently and supply it to `agent verify review --expect-sha256 HASH` to detect package replacement.

~~~python
import json
from pathlib import Path
from mechrunbook.agent import plan, solve

brief = json.loads(Path("examples/agent/brief.json").read_bytes())
canonical, decision, studies, plate = plan(brief)
assert decision == solve(brief)
assert [a["id"] for a in decision["attempts"]] == ["B20x12", "B24x12"]
assert studies[-1][0]["width_x_mm"] == plate["width_mm"] == 24
~~~

## 名义实体与交付 · Nominal solid and delivery

成功时，`part.step` 输出成品公称几何，沿加工图 X、Y、Z 分别为长、宽、厚，原点在底面角点。STEP 使用毫米、六个平面和闭合壳。文件头以固定时间占位，便于逐字节复算。尺寸偏差、表面要求请读 `drawing/base.svg` 与检验表。模型不带 PMI 或 CAD 特征树。改变设计时使用新图号或版次。数值结论仅针对指定模型与给定规格。

Successful runs include `part.step` in millimetres, with length, width and thickness on drawing axes X, Y and Z. Six planes enclose a solid whose origin is a bottom corner. The header timestamp is a fixed replay placeholder. See the drawing and inspection table for tolerances and finish. STEP contains nominal geometry without PMI or an editable feature tree. Assign a new drawing ID or revision after changes.
