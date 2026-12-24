# 截面搜索与判据 · Section search and checks

[运行示例 / Run the examples](README.md)

## 1　设计空间 · Design space

梁沿 +Z，Z = 0 固支。宽度 b 沿 X，高度 h 沿 Y，壁厚 t 沿四边相同。每对外尺寸先计算实心截面，再遍历所有管壁厚度。各轴取值分别升序，外层循环为宽度，内层为壁厚。`iteration` 从 1 起保留原评估次序。候选编号 `S-bxh` 表示实心，`T-bxhxt` 表示矩形管。没有插值、随机抽样或连续最优保证。

A uniform cantilever extends along +Z from a fixed root at Z = 0. The outer width b lies along X and height h along Y. Tubes have a uniform wall t. The search sorts each grid axis and enumerates every width, then every height, then the solid followed by each wall thickness. The one-based `iteration` records this order. IDs encode dimensions in mm. The search covers the supplied grid only.

| 输入 / Input | 范围 / Range |
| --- | --- |
| `schema`, `mode` | 整数 / Integer 1, `engineering` or `course` |
| `length_mm` | 整数 / Integer 100–10000 |
| `material.E_MPa`, `material.density_kg_m3` | 100–10⁶ MPa, 整数 / integer 100–30000 kg/m³ |
| `force_y_N`, `compression_N` | 横力绝对值 / Absolute transverse force 0.001–10⁶ N, 正轴压 / positive compression 0.001–10⁶ N |
| `grid.widths_mm`, `heights_mm`, `walls_mm` | 每列 1–32 个互异整数 / 1–32 distinct integers per array, 1–1000 mm |
| `limits` | 六项必填，均为 10⁻⁸ 至 10¹⁰ / Six required values, each in [10⁻⁸, 10¹⁰] |

最大壁厚的两倍必须小于所有宽、高，跨度至少为最大外尺寸的十倍。候选总数 = 宽度数 × 高度数 × (1 + 壁厚数)，上限 4096。示例为 8 × 9 × 4 = 288。CLI 输入为不超过 1 MiB 的 UTF-8 JSON，拒绝重复字段和无效数字。工程模式需提供完整价格，课设在解析后丢弃可选的整个价格字段。

Require twice the largest wall to be smaller than every width and height, and span at least ten times the largest outer dimension. At most 4096 candidates are allowed. The examples use 8 × 9 × (1 + 3) = 288. The CLI reads UTF-8 JSON up to 1 MiB and rejects duplicate keys and invalid numeric syntax. Engineering requires a complete rate card. Coursework discards the optional pricing block after parsing.

## 2　力学计算 · Mechanics

统一采用 mm、N、MPa、kg。实心件的内宽 u 和内高 v 均为零。管件取 u = b − 2t、v = h − 2t。以下各工况独立，横向端力不与轴压组合。示例 E = 210000 MPa，ρ = 7800 kg/m³，L = 300 mm，Fy = −100 N，参考轴压 P = 1000 N。

Use mm, N, MPa and kg. The solid has inner dimensions u = v = 0. For a tube use u = b − 2t and v = h − 2t. Use separate transverse, unloaded vibration and axial compression cases. The example material, loads and dimensions above are assumptions.

| 指标 / Metric | 表达式 / Expression |
| --- | --- |
| 面积 / Area (mm²) | A = bh − uv |
| 惯性矩 / Second moments (mm⁴) | Ix = (bh³ − uv³)/12, Iy = (hb³ − vu³)/12, I = min(Ix, Iy) |
| 质量、重量 / Mass, weight | m = ρAL × 10⁻⁹ kg, W = 9.80665m N |
| Y 向刚度、端挠度幅值 / Stiffness, tip magnitude | k = 3 E Ix / L³ N/mm, d = abs(Fy)/k mm |
| 根部名义弯应力幅值 / Nominal root stress | σ = abs(Fy)Lh/(2 Ix) MPa |
| 首阶弯曲频率 / First bending frequency | f = 1.875104068711961² × √(1000 E I / (m L³)) / (2π) Hz |
| 临界载荷与屈曲系数 / Critical force, load factor | Pcr = π² E I / (4 L²) N, λ = Pcr/P |

`weak_axis` 指较弱的横向位移方向。若 Iy 更小则为 X，若 Ix 更小则为 Y，相等为 XY。重力只用于质量换算，未增加静力载荷。静力按 Euler–Bernoulli 小挠度模型，频率与屈曲均取两主弯曲方向中的较小值。

`weak_axis` describes transverse motion. X uses Iy and Y uses Ix. XY denotes equal bending stiffness. Weight is reported separately, with no gravitational load added. The small-deflection Euler–Bernoulli model takes the lower of the two bending-plane frequencies and critical loads.

| 判据 / Check | 示例要求 / Example limit |
| --- | --- |
| `max_mass_kg` | m ≤ 0.8 kg |
| `max_stress_MPa` | σ ≤ 120 MPa |
| `max_deflection_mm` | d ≤ 1.5 mm |
| `min_stiffness_N_mm` | k ≥ 75 N/mm |
| `min_frequency_Hz` | f ≥ 110 Hz |
| `min_buckling_factor` | λ ≥ 12 |

上限裕量为限值减实算值，下限反向。以原单位、未舍入值判断，等号通过。六项同时通过才进入可行集。同一候选可因多项被淘汰。无可行解时推荐与复算均为空，前沿为空列表。

For upper limits the margin is limit minus actual. Reverse the subtraction for lower limits. Use unrounded values in their own units, including equality. All six checks must pass. Each rejected candidate can have several reasons. An empty feasible set returns null recommendation and recheck, with an empty frontier.

## 3　如何选择 · Decision rules

**工程 / Engineering**

`prices.source` 是费率来源标识，首个字符为英文字母或数字，其余还可用点、连字符或下划线，总长 1–64。实心和管件分别输入三项正整数费率，每项 1 至 10⁷ 分。先按净质量算原料费，精确到分，半分向上，再加一次切断和各轮廓去毛刺费。示例来源 `illustrative` 表示假设，实用时应换成同口径可追溯的费率。

`prices.source` is a 1–64 character ASCII rate reference. Start with a letter or digit, with dot, hyphen and underscore also allowed thereafter. Supply all three rates for both stock types, each a positive integer from 1 to 10⁷ fen. Round net mass times the stock rate to the nearest fen, half up, then add one cut and one deburr charge per contour. Use comparable, traceable rates for an actual study.

| 分项 / Item | 实心 / Solid | 管件 / Tube |
| --- | ---: | ---: |
| `stock_fen_per_kg` | 2500 | 2800 |
| `cut_fen` | 80 | 100 |
| `deburr_fen_per_contour` | 20 | 20 |

**课程设计 / Coursework**

假设两种标准型材均可直接取得，无连接。实心件需一次切断和一次外轮廓去毛刺。管件增加一次内轮廓去毛刺。按零件数、连接数、工序数和内轮廓数依次比较，优先值小者。四元组分别为 (1, 0, 2, 0) 和 (1, 0, 3, 1)。若所有实心件都不合格，仍可选可行管件。

Assume both sections are available as single stock pieces without joints. A solid requires a cut and an outer deburr. A tube adds an inner deburr. Minimize the tuple of parts, joints, operations and inner contours in lexicographic order. A feasible tube can win if all solids fail. No rates enter this decision.

**共同规则 / Shared rules**

在可行集内，三项目标为首项最小、质量最小、刚度最大。工程首项取合计分价，课设首项取简易程度四元组。三项均不差且至少一项严格优于另一方案，才构成支配。相同目标值的不同截面均可保留。推荐依次比较首项、质量、刚度，全部相同时按编号字符串升序。没有权重。散点图只画出其中两个目标。

Among feasible sections, minimize the mode-specific first objective and mass, and maximize stiffness. The first objective is total fen for engineering or the simplicity tuple for coursework. Dominance requires no worse performance in any objective and strict improvement in at least one. Equal triples can coexist. The recommendation compares the three objectives in that order and breaks exact ties by ascending ID string. No weights are used. The plot is a two-axis projection.

## 4　复算与边界 · Recheck and limits

仅对推荐项使用 [32 单元 Hermite 梁模型](../fea/METHOD.md)复算。重新用 SI 单位计算截面，核对弯应力、挠度、刚度、频率、临界轴压及屈曲系数。最大相对误差不超过 10⁻⁵，所查解的最大残差不超过 10⁻⁷。超差报告计算错误。数值复核仍基于同一梁理论。

Only the recommendation is rechecked with a 32-element Hermite beam. Recompute the section in SI, then compare stress, deflection, stiffness, frequency, critical load and buckling factor. A maximum relative error above 10⁻⁵ or a checked residual above 10⁻⁷ raises a calculation error. This cross-check uses the same beam theory.

未考虑截面圆角、剪切变形、夹持应力集中、局部板壁屈曲、扭转、初始缺陷和疲劳。薄壁管的全局屈曲系数不能替代局部稳定校核。成本不含损耗、起订量、运输、税费或工装。加工顺序、供货规格、许用应力和规范需另行确认。结果仅供初筛。

The model omits corner radii, shear flexibility, clamp concentrations, local plate buckling, torsion, imperfections and fatigue. Check thin walls separately even when global buckling passes. The estimate excludes scrap, minimum order quantities, freight, tax and tooling. Confirm fabrication steps, stock availability, allowable stresses and applicable codes before any release.
