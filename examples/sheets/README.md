# 同版工程图与明细 · Linked part and assembly sheets

[实体输入 · Model](model.json) · [双导销座 · Guide block](bracket.json) · [错标与遮挡 · Conflicts](conflict.json)

从项目根目录运行，需要 [OCP](../../docs/solid.md)。每次指定新目录。HEX 代表对应包首次生成时独立保留的清单摘要。

Run in the source root with [OCP](../../docs/solid.md). Use fresh paths. Replace HEX with the independently retained digest for that particular bundle.

~~~sh
python -B -m mechrunbook sheets tools
python -B -m mechrunbook sheets inspect examples/sheets/model.json --out proposal.json
python -B -m mechrunbook sheets build proposal.json --out draft
python -B -m mechrunbook sheets build examples/sheets/bracket.json --out guide
python -B -m mechrunbook sheets verify guide --expect-sha256 HEX
python -B -m mechrunbook sheets build examples/sheets/conflict.json --out rejected
python -B -m unittest tests.test_sheets
~~~

~~~python
import json
from pathlib import Path
from mechrunbook import sheets

model = json.loads(Path("examples/sheets/model.json").read_bytes())
proposal = sheets.inspect(model)
assert proposal["parts"]["Bearing"]["views"]["section_mm"] == 27
request = json.loads(Path("examples/sheets/bracket.json").read_bytes())
result = sheets.build(request, out="review")
checks = sheets.verify("review", expect_sha256=result["manifest_sha256"])
assert checks["parts"]["Bearing"]["layout"]["section"]["regions"] == 3
~~~

## 中文

这是合成工位用的带沉孔导销座。打开 `assembly.svg`、`part_Bearing.svg` 和 `part_Pin.svg`。原始输入、STEP、CSV、计算与清单均在同一目录。图幅为 A3 横向，单位 mm，零件坐标取自各自实体，装配按 [model](../machine/integrated.md) 的命名基准和零位姿态绘制。每张图的页脚仅报告该图检查结果。用 `result.json` 检查整套图纸。

- 长宽厚 112 × 54 × 14。两个直径 12 的通孔中心距 72。左端沉孔直径 20，深 4。剖面 A-A 经过 Y = 27，实体面积为 112 × 14 − 2 × 12 × 14 − (20 − 12) × 4 = 1200 mm²，三个分离区域。Z1 是台阶自 Z 最小面起的高度 10。导销直径 11.8，长 30，同一种零件装两次。可按圆柱体积和密度复核明细。
- `inspect` 接受已解析的模型参数。若有计算图的完整结果，用 `{"arguments": 原模型参数, "ledger": 模型节点原结果}` 同时核对两者。仅有结果且可无损还原输入时也可直接传入。部分基准向量在计算后会由整数变成浮点数，此时须给原参数。提案中未填的材料、尺寸偏差、形位、Ra 和技术要求保持待验。示例中的工艺要求与能力均为设计假设。
- 主视优先看清完整圆柱面，平局时选投影包围面积较大的方向。`views.primary` 可选 XY、XZ、YZ。字母顺序对应水平和向上方向。沿第二坐标的 `section_mm` 位置实切实体，按真实轮廓和孔洞填剖面线。B 处 `detail` 用主视坐标给中心和半径，裁剪放大真实消隐投影。截面无材料、局部无可见边或放大不足会报错。轴测图独立定比，不按纸面量尺寸。
- `dimensions` 绑定每个 `ref`。X、Y、Z 为外形跨度。X1 等台阶位置和 C1.X 等轴心坐标从该轴最小界量起。C1.D 为第一个完整圆柱面的直径。按最终几何识别，变型后特征序号可能变化，务必重新核对。完整回转外圆控制横向尺寸。共轴段共用定位，两个独立中心可列 PITCH 参考尺寸。功能尺寸用 functional，加工尺寸用 machining，偏差为相对基本尺寸的有符号下限和上限。reference 只供参考，不允许添加公差形成闭链。漏标、重复、越界引用与实测名义值矛盾均保留失败。
- `datums` 把 A、B、C 依次指到实际平面或圆柱。Z-、Z+ 分别代表最低和最高 Z 平面。形位检查支持平面度、圆柱度、平行度、垂直度、三基准位置与共轴跳动，核引用、基准方向和冲突。各值来自设计者，不能据此推断实物达标。`finish` 指定表面及 Ra 上限，单位 µm。技术要求为人工编制文本。需另核公差标准、材料状态、加工和计量能力。
- 总装表逐项核图号、版次、实例、数量、质量和变换。引线以实例投影质心为参考。输入的 `labels_mm` 可按零件特征 ID 或装配实例 ID 指定纸面气泡中心，从左上角向右、向下计。自动布局使用分侧引线、预留区与估算字宽，检查文字重叠、引线穿字和越界。请在实际字体下渲染后再检查遮挡、线型和图义。冲突例保留错误，包括移到主体上的 C1 标签。
- 每套最多 32 张零件图和 64 个实例。单页明细最多 8 种零件、9 个安装位置，零件页最多 12 条尺寸、4 条形位、4 项表面、5 条说明。超出单页列示能力时不通过。斜面、部分圆柱面、复杂曲面和缺少必要视图的特征保留待验。工具不验证所有自由曲面尺寸、形位标准合规、运动、实测质量或制造放行。
- 发现、生成提案或限定检查通过返回 0。初稿缺项返回 3，冲突样例返回 1，输入、版本环境或文件错误返回 2。核验逐字重建全包，`verified=true` 原样保留已知失败与缺项。

## English

Open `assembly.svg`, `part_Bearing.svg` and `part_Pin.svg`. The folder also holds the input, STEP solids, bill, measurements and manifest. A3 sheets use millimetres, local part axes and the [model](../machine/integrated.md) datum at zero joint displacement. Each footer covers its sheet only. Read the overall decision in `result.json`.

- The 112 × 54 × 14 mm block carries two 12 mm bores on 72 mm centers. A 20 mm counterbore extends 4 mm down from the top. Section A-A at Y = 27 has three islands with total area 112 × 14 − 2 × 12 × 14 − (20 − 12) × 4 = 1200 mm². Z1 locates the shoulder 10 mm above the bottom. The two 11.8 × 30 mm guides share one drawing and a quantity of two.
- Supply the resolved model arguments to `inspect`. Use `{"arguments": raw_model, "ledger": model_result}` for an additional check against a captured model node. A ledger alone works only when the exact original input can be recovered. Normalization of integer frame coordinates to floats can require the original arguments. The proposal leaves missing intent open. All example tolerances, materials and finishes are hypothetical.
- The primary view prioritizes full cylindrical faces, then projected bounding area. XY, XZ and YZ specify horizontal and vertical coordinates. A true planar intersection at `section_mm` on the second coordinate provides the hatched cut, including disjoint regions and voids. The detail clips visible and hidden lines around a center and radius in primary coordinates. Empty sections, empty details and insufficient enlargement are flagged. The isometric view is independently scaled.
- Each `dimensions` row names a measured reference. X, Y and Z are spans. Step levels such as Z1 and axis offsets such as C1.X start at the lower bound. C1.D names a full cylindrical diameter. Feature ordering may change with geometry. Verify references after edits. Round stock uses the OD instead of duplicate transverse spans. Coaxial segments share location. Two distinct centers can carry a reference pitch. Use functional or machining roles with signed lower and upper deviations. A reference dimension cannot close an additional controlled chain. Missing, repeated, conflicting and extraneous references block approval.
- Datum letters name actual planes or cylinders. Z- and Z+ name extreme Z planes. Controls check flatness, cylindricity, parallelism, perpendicularity, three-datum position or coaxial runout for compatible features and references. Supply surface-specific Ra limits in micrometres. Technical notes and numerical limits remain design intent. Their process capability and standards compliance need separate evidence.
- The assembly check compares sheet numbers, revisions, quantities, instance assignments, mass and poses. Balloons use projected centroids. Optional `labels_mm` overrides balloon centers by feature or instance ID in paper coordinates from the upper left, positive right and down. Text reserves, leader intersections and margins are screened using estimated widths. Render the actual files to review fonts, occlusion, line types and interpretation. The conflict example preserves the superposed C1 label.
- One set accepts 32 part sheets and 64 occurrences. One assembly page lists eight types and nine placements. One part page lists 12 dimensions, four geometric controls, four finishes and five notes. Overflow prevents a pass. Oblique planes, partial cylinders, unsupported curved faces or unresolved views require further review. Freeform dimension completeness, standards conformance, motion, measured quality, production and safety release are outside this check.
- Exit 0 covers discovery, proposal generation or scoped pass. An incomplete draft returns 3, a failed check returns 1 and malformed input or replay errors return 2. Verification compares every regenerated byte and retains failed and unresolved outcomes.
