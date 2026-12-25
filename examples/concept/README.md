# 多原理方案生成与优化 · Concept generation and optimization

~~~sh
python -B -m mechrunbook concept tools
python -B -m mechrunbook concept explore examples/concept/course.json
python -B -m mechrunbook concept explore examples/concept/engineering.json
python -B -S -m unittest tests.test_concept
~~~

~~~python
import json
from pathlib import Path
from mechrunbook.concept import explore

brief = json.loads(Path("examples/concept/course.json").read_bytes())
study = explore(brief)
print(study["families"], study["frontier"], study["selected"])
for row in study["candidates"]:
    if row["id"] == study["reference"]:
        print(row["parameters"], row["worst"], row["margins"])
print(study["sensitivity"])
~~~

## 中文

### 从需求到模型

用户只需给出功能和必要约束。外部 Agent 先列出载荷路径、能源、运动、环境、空间和不可更改的指标，标明哪些有依据、哪些是假设。自主提出至少两种传力或能量转换原理，说明各自有哪些构件、连接与可调参数。用相同边界条件和相同口径的指标建模。说明近似何时失效，独立核算每个族的一个已知点，确认公式和单位后再扩大搜索。工具不访问模型服务或供应商。

1. 按[课设输入](course.json)或[工程输入](engineering.json)填写 `schema=1`、`mode`、`function` 和 `basis`。两份小例的尺寸、指标与件数均为演示假设。`constants` 和各 `cases[].values` 由符号映射到 `value, unit, source`。各工况的符号和单位相同。把端点、冲击或公差叠加分别列为工况。分析不推断连续区间内的极值。
2. `requirements` 用 `id` 引用各族同名输出，列出 `kind`、`unit`、`op`、`limit` 和 `source`。至少各有一项功能 `function`、安全 `safety` 和制造 `manufacture` 门槛。只能用 `>=` 和 `<=`，边界包含。`objectives` 按决策先后列 `id, unit, goal`。`min` 取跨工况最大值，`max` 取跨工况最小值。
3. 每个 `families` 项声明 `id, principle, structure, source`。`parameters` 的每个符号给出 `values, unit, source`。每族至少有一个可变参数用于复杂度以外的目标或硬门槛。不同结构可分族，允许同原理下有多个结构。整份研究至少有两套不同的物理方程，纯改名或仅更改复杂度不够。`equations` 按计算顺序写 `id, expr, unit`。共同输出单位须一致，另须定义单位为 `1` 的非负 `complexity`。例如按同一拆分口径数零件与运动副，在来源中说明。数值表达式可引用共同符号、参数、先前结果和 `pi`。下表列出范围。
4. 扫描全部笛卡尔积，逐工况计算。`checks[].requirement` 是从零起算的约束下标，`margin` 以原单位表示，负数为越界。`margins` 和 `controlling` 标明决定约束与目标值的工况。数值越域时记录 `invalid_equation`，淘汰该组合，其他组合仍会计算。所有工况和门槛都通过才进入 `model_order`。
5. `frontier` 保留最坏目标和最大复杂度的非支配点，包括并列点。`dominated_by` 给被支配行的一个对照。`reference` 取模型排序首位，`families` 分族列出最佳行及相对它的差值。`sensitivity` 逐轴给出最近的下、上相邻组合，保留失败点。所有差值为对照行减参考行，裕量按约束原顺序列出。这是离散局部变化，无法排除多参数交互。
6. 记录候选、被淘汰原因、备选与选择依据。新工况或公式另建输入留存。审查采用的物性、失效模式、制造公差和供货原件，再将参数传给适用的[校核](../verification/README.md)、[整机计算](../machine/graph.md)或[设计交付](../design/README.md)。保留本轮结果及未覆盖风险。

### 怎样读演示值

两个模型以 100 和 120 N 输入、10 mm 行程工作。摇臂按力矩平衡计算切向力和圆弧位移，增益为两臂之比。液压模型按等压及排量守恒，增益为缸径比的平方。演示以两端力之和作为支承反力上界，以横向占用宽度作为加工空间约束。实际安装、载荷方向、摩擦、密封和构件强度仍须验证。

12 个组合中有 3 个合格。两种模式的选择依据不同。

- **课设**先取复杂度最低者，再按目标顺序和标识排序。`selected` 为 `rocker.0002`，两臂 60、20 mm，最小输出 300 N，宽 90 mm，复杂度 3。短臂改成 15 mm 后，输出增加 100 N，最大反力达到 600 N，超过上限 60 N。课设拒绝 `market` 和技术输入中识别到的价格词。兼容旧输入的顶层 `prices` 在计算与摘要前丢弃。文本筛查仅作辅助，准备输入时须移除全部商业数据。
- **工程**的模型顺序先按所列性能目标，再按复杂度和标识。`fluid.0007` 的缸径为 10、18 mm，最小输出 324 N，宽 48 mm，复杂度 7。与摇臂相比多 24 N、窄 42 mm、复杂度增加 4。示例没有报价，`reference` 供进一步研究，`selected` 为空。

### 工程报价复核

先以空 `market.quotes` 运行。`market` 必填比较日 `as_of`、币种 `currency` 及同一整套交付口径 `basis`，明确数量、税运和范围。逐项核技术规格及安全、制造条件后，按下表转录真实整套报价。保留原件和对应供应证明。`specification_sha256` 绑定整份技术研究、币种、交付口径、族和参数。变更设计、限制或计价范围后须重新核实。比较日单独校验。

仅在有效期内、确认可供货、具备文档声明、规格吻合且通过硬门槛时纳入比较。`commercial.audit` 逐条列明排除原因。每个合格组合取有效最低总额，同额取较早的输入行。缺少任一合格组合的有效报价就保留 `missing`，不生成商业排序。齐备时按最低总额、模型顺序择优，另列含总额的 `commercial.frontier`、相对模型参考的 `versus_reference`，若选择改变则列 `selected_sensitivity`。`source` 仅是外部依据定位，真实性须另验。

## 字段和容量 · Fields and limits

| 项 · Item | 约定 · Contract |
| --- | --- |
| 输入 · Input | UTF-8 JSON file or `-` on stdin, up to 1 MiB. CLI returns one JSON object. |
| 标识 · Identifiers | ASCII Python identifiers up to 48 characters. No keywords, `pi` or function names. Distinct family and case IDs ignoring case within each list. |
| 表达式 · Expressions | Decimal literals, `+ - * / **`, parentheses, `min max abs sqrt sin cos tan asin acos atan atan2 hypot ceil floor exp log`. Angles in radians. Literal integer powers −8…8. Up to 512 characters and 128 syntax nodes. |
| 数值 · Numbers | Binary64. Nonzero magnitude 10⁻¹⁰⁰…10¹⁰⁰ for operands and intermediate results, integer inputs up to 2⁵³ in magnitude. No implicit tolerance or unit conversion. |
| 设计域 · Domain | 2…64 families, 1…64 cases, 3…48 requirements, 1…12 objectives. Up to 64 symbols per input map, 256 values per axis and 96 equations per family. |
| 总量 · Work | 4,096 combinations, 16,384 combination-case pairs and 8 million scalar instructions maximum. |
| 报价 · Offer | `specification_sha256` from the row, `supplier`, `source` covering terms and supply, `issued` and `expires` inclusive YYYY-MM-DD, `available` boolean, `total_minor` positive integer in the currency's smallest unit, `evidence` set to `document` or `assumption`. Only `document` may qualify. |
| 状态 · Status | `0` tools, `1 FAIL` no feasible row, `2 ERROR` invalid input, `3 UNVERIFIED` feasible model study. Both examples return 3. |

## English

### Build a study from a functional brief

The user supplies the function and essential constraints. The external agent identifies the load path, actuation, environment, space and fixed requirements. Record assumptions separately from supplied facts. Propose at least two physical principles, describe the parts and connections for each, and identify adjustable dimensions. Use common loading and comparable measures. Check a known point in every model independently before expanding the search. This tool runs locally without contacting a model or supplier.

1. Start with the [course](course.json) or [engineering](engineering.json) request. Use `schema=1`, `mode`, `function` and `basis`. The sample dimensions, limits and counts are illustrative assumptions. Both `constants` and each `cases[].values` map symbols to `value, unit, source`. Use identical case symbols and units. List extremes, transients and tolerance stacks explicitly. Continuous extrema between cases remain unchecked.
2. Each `requirements` entry names an output `id` shared by all models and gives `kind, unit, op, limit, source`. Include at least one `function`, `safety` and `manufacture` gate each. Both `>=` and `<=` include equality. List `objectives` as `id, unit, goal` in priority order. A `min` goal compares the highest value across cases. A `max` goal compares the lowest.
3. Give each family an `id, principle, structure, source`. Several structures may share a principle. Each `parameters` symbol supplies `values, unit, source`. In every family vary at least one parameter used by a gate or objective other than complexity. Supply at least two distinct physical models across the study. A copy differing only in the family label or complexity is insufficient. Give `equations` as `id, expr, unit` in evaluation order. Match required output units and include a nonnegative `complexity` with unit `1`. Use a consistent measure such as a count of parts or joints and explain the basis. Reference shared inputs, parameters, earlier results and `pi`. See the table for limits.
4. The tool generates the full Cartesian product. Each case reports `checks` with a zero-based `requirement` index and a signed `margin` in original units. Negative margins fail. `margins` and `controlling` identify critical cases for gates and objectives. An arithmetic domain error records `invalid_equation` and excludes that combination. The search continues. Only rows that pass every gate and case enter `model_order`.
5. `frontier` retains all nondominated worst-case objectives and maximum complexity, including ties. `dominated_by` gives a witness for a dominated row. `reference` is the first model-ranked row. `families` compares each family's best against it. `sensitivity` gives the nearest lower and upper neighbors on each axis, including failures. Differences are alternative minus reference. Gate margins follow input order. These local differences leave interactions between axes open.
6. Retain rejected rows, alternatives and the rationale for selection. Keep revisions as separate inputs. Review material properties, failure modes, tolerances and supply documents. Take the parameters into appropriate [checks](../verification/README.md), [system calculations](../machine/graph.md) or [design delivery](../design/README.md). Record unresolved risks.

### Read the examples

Both models use 100 and 120 N inputs over 10 mm. The rocker uses moment balance, tangential forces and arc travel. Its gain is the ratio of arm lengths. Equal pressure and displaced volume give a fluid gain equal to the squared bore ratio. The sum of end forces bounds support reaction and transverse width screens manufacturing space. Installation, load direction, friction, seals and structural strength need further checks.

Three of twelve combinations pass.

- **Course** minimizes complexity, then uses objective order and ID. `rocker.0002` has 60 and 20 mm arms, 300 N minimum output, 90 mm width and complexity 3. Changing the short arm to 15 mm adds 100 N of output. The peak reaction reaches 600 N, exceeding the limit by 60 N. The mode rejects `market` and recognized economic terms in technical inputs. A legacy top-level `prices` block is discarded before calculation and hashing. Remove all economic information when preparing inputs. The text screen is only a precaution.
- **Engineering** orders the models by objective priorities, complexity and ID. `fluid.0007` uses 10 and 18 mm bores, delivers at least 324 N and occupies 48 mm at complexity 7. It gains 24 N and saves 42 mm at four extra complexity units. Without offers the example gives a `reference` for further study and leaves `selected` null.

### Review engineering offers

First use empty `market.quotes`. Enter a comparison date `as_of`, currency `currency` and common delivery `basis` covering scope, quantity, tax and freight. Check specifications, safety and production constraints before transcribing complete offers using the table above. Keep originals and supply evidence. Each `specification_sha256` binds the entire technical study, currency, delivery basis, family and parameter set. Recheck evidence after any change to the design, limits or scope. The comparison date is checked separately.

An eligible offer matches the specification, clears the model gates and declares documentary support and confirmed availability within the validity period. Read exclusions in `commercial.audit`. Use the lowest eligible total per feasible design, breaking ties by earlier input position. If any are `missing`, commercial ranking is withheld. With full coverage the lowest total wins, with model order as tie-breaker. Inspect the additional `commercial.frontier` including total, `versus_reference` and, for a changed choice, `selected_sensitivity`. The `source` field locates external evidence. Authenticity requires separate review.

**边界 · Limits**　工具检查声明的单位标签和结构，公式量纲、原理差异是否实质成立、假设与证据真实性均由外部审查。本结果不作安全、制造或采购放行。The tool checks declared unit labels and structure. Review dimensional consistency, physical differences between principles, assumptions and evidence independently. No result authorizes safety, production or procurement release.
