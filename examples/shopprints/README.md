# STEP 图纸联审 · STEP drawing review

[双沉孔导向座 · Guide block](guide.json) · [两支检验销 · Assembly](assembly.json) · [直径错误与重复约束 · Faults](conflict.json) · [直通腰形槽 · Through slot](slot.json) · [误用两孔 · Two bores](two-holes.json)

从项目根调用，需要 Python 3.12 和 [OCP](../../docs/solid.md)。tools 只读目录。新输出使用空闲路径。首次保留清单摘要，用同一摘要复查输入副本、重建结果和全部图纸。以下命令中的 HEX 替换为首次返回的 manifest_sha256。

Run from the project root with Python 3.12 and [OCP](../../docs/solid.md). Discovery works without the optional kernel. Choose fresh output paths. Retain the initial manifest_sha256 separately and substitute it for HEX to verify the corresponding directory.

~~~sh
python -B -m mechrunbook shopprints tools
python -B -m mechrunbook shopprints build examples/shopprints/guide.json --out guide-review
python -B -m mechrunbook shopprints survey guide-review/part-001.step
python -B -m mechrunbook shopprints audit examples/shopprints/guide.json --drawing guide-review/sheet.svg
python -B -m mechrunbook shopprints verify guide-review --expect-sha256 HEX
python -B -m mechrunbook shopprints build examples/shopprints/assembly.json --out installed
python -B -m mechrunbook shopprints build examples/shopprints/conflict.json --out old-intent
python -B -m mechrunbook shopprints audit examples/shopprints/guide.json --drawing old-intent/sheet.svg --out rebuilt
~~~

导向座的 X、Y、Z 外廓为 112、54、14 mm。中心距 72 mm，两个通孔直径 12 mm，沉孔直径 20 mm、深 4 mm。穿过孔心的剖面有三个区域，面积应为 112 × 14 − 2 × (12 × 10 + 20 × 4) = 1,168 mm²。装配图应有两种料号、三个实例。反例把孔径改为 12.3 mm，还把 20 + 72 的闭合尺寸 92 mm 作为驱动要求。两项均应报错。最后一条命令保留来图失败和退出码 1，把按当前要求重建的新图另存为 rebuilt。

The 112 × 54 × 14 mm block has two 12 mm bores on 72 mm centres and two 20 mm counterbores 4 mm deep. Section A–A crosses both axes and has three regions with a combined area of 1,168 mm². The assembly has three occurrences under two part numbers. The negative case requests a 12.3 mm diameter and an extra driving distance of 92 mm closing the 20 + 72 chain. Expect both diagnostics. The final audit still reports the incoming failure and exits 1 while saving a new drawing in rebuilt.

## 外来几何与版次 · External geometry and revision

~~~python
from pathlib import Path
from mechrunbook import shopprints

file = Path("guide-review/part-001.step")
measured = shopprints.survey(file)
request = dict(
    schema=1, units="mm", drawing="SP-40", title="Guide bore check", revision="B",
    parts={"Block": dict(revision="B", material="C45", step=file.name, sha256=measured["sha256"])},
    features={"Bore": dict(kind="cylinder", side="internal", axis="Z",
                            point_mm=[20,27,3], ra_um=0.8)},
    section=dict(axis="Y", at_mm=27),
    requirements=[dict(id="D", kind="diameter", feature="Bore",
                       nominal_mm=12, tolerance_mm=[0,0.018])])
result = shopprints.build(request, base_dir=file.parent, out="external-review")
shopprints.audit(request, "external-review/sheet.svg", base_dir=file.parent)
shopprints.verify("external-review", expect_sha256=result["manifest_sha256"])
~~~

- 输入 schema 为 1，长度 mm，Ra 为 µm。版次在零件、总装来源及同版要求之间必须一致。step 是相对输入 JSON 所在目录的文件名或下级路径，不接受上跳。API 可按料号用 sources 字典传原始 STEP 字节。sha256 须来自可信来源，换版时重新核定几何、要求和摘要。示例也接受 solid 特征规范，先导出并重读 STEP。
- Use schema 1, lengths in mm and Ra in µm. Part and exchange revisions must match the drawing revision. STEP paths are relative to the input file, with no parent traversal. The API can receive a sources mapping of part numbers to STEP bytes. Supply trusted lowercase SHA-256 digests. Review the new source and requirements together after any revision. The synthetic solid option exports and reads STEP before measurement.
- survey 返回实际实体、外廓、面片及圆柱信息。平面探点须落在有限面片上。圆柱探点须在线段内部的轴心线上，side 取 internal 或 external。匹配多义或丢失会阻断。datum 为唯一大写字母。controls 的 kind 允许 flatness、cylindricity、parallelism、perpendicularity、position、runout。mm 为正，datums 给出有序基准，前两种为空。notes 为设计要求。程序核对引用、部分方向和标注一致性，形位与表面质量需要实际检验。
- Survey returns bodies, bounds, trimmed faces and cylindrical data. Probe a point on a trimmed plane or strictly inside a cylinder's axial interval on its centreline. Declare internal or external. Ambiguous and missing matches block review. Use a unique capital letter for each datum. Controls accept flatness, cylindricity, parallelism, perpendicularity, position and runout. Give a positive mm value and ordered datums, empty for the first two controls. Notes describe design intent. Only binding, selected directions and annotation consistency are checked. Form, position and finish require inspection.
- 除派生端圆半径外，requirements 的每项给出 id、kind、nominal_mm、有符号下上偏差 tolerance_mm。span 按 axis 核整体尺寸，distance 沿 axis 核 between 所列两面或轴线之距。diameter、length 按 feature 核圆柱直径、轴向长度。diameter 的 repeat 列出其余同组特征，逐个测量。名义几何按 0.000001 mm 数值阈值比较，尺寸显示最多六位小数。用同轴向坐标闭环筛查重复驱动，按真实功能另复核同坐标的独立面。coverage 会提示未给直径的完整圆柱、部分或倾斜面和未指定的外廓方向。完整性始终待审。
- Except for a derived end radius, each requirement has an id, kind, nominal_mm and signed lower/upper deviations in tolerance_mm. Use span along an axis, distance along an axis between a pair of named planes or axes, or diameter and length on a named cylinder feature. Optional repeat lists additional cylinders for the same diameter. Each is measured. Nominal geometry is compared within 0.000001 mm, with up to six decimal places. Redundant driving chains are screened by projected coordinate, so check independent surfaces at the same level separately. Coverage lists unreferenced full cylinders, partial or oblique faces and missing span directions. Completeness remains open.

## 直通腰形槽与引线 · Through slots and leaders

~~~sh
python -B -m mechrunbook shopprints build examples/shopprints/slot.json --out slot-review
python -B -m mechrunbook shopprints survey slot-review/part-001.step
python -B -m mechrunbook shopprints audit examples/shopprints/slot.json --drawing slot-review/sheet.svg
python -B -m mechrunbook shopprints build examples/shopprints/two-holes.json --out rejected-pair
~~~

正例的板厚 14 mm，槽心从基准面 B、C 沿 X、Y 分别偏移 61、31 mm。端圆中心距 40 mm，槽总长 54 mm，宽 14 mm，两端 R7。Z = 7 mm 处应得两个闭环，净剖面积为 124 × 68 − 40 × 14 − π × 7² mm²。负例仅切出相同直径和中心距的两个通孔，声明槽会触发 REFERENCE 并返回 1。

The 14 mm plate locates the slot midpoint 61 mm from B along X and 31 mm from C along Y. End centres are 40 mm apart. The slot is 54 mm overall, 14 mm wide with two R7 ends. Expect two loops at Z = 7 mm and an area of 124 × 68 − 40 × 14 − π × 7² mm². The second example drills two through bores at the same centres and diameter. The slot reference fails with REFERENCE and exit 1.

| 输入或证据 · Field | 含义 · Meaning |
| --- | --- |
| survey → slots | 单实体，贯通方向与长向均平行坐标轴。两端面位于相对的外廓极值面，内环由两条相切直边及两个等半径外凸半圆组成。逐边匹配贯穿侧面，允许圆柱周期接缝分段。 / One solid with principal through and length axes. Matching inner wires on opposite envelope planes must have two straight tangent rails and two equal outward semicircles. Each edge must share a full-depth wall with its opposite rim. Periodic cylinder seams can split an arc. |
| kind = slot | axis 为贯穿法向，point_mm 在厚度内部、两个端圆中心连线的中点法线上。 / Use the through direction for axis. Set point_mm strictly inside the thickness on the normal through the midpoint of the two end centres. |
| slot_length, slot_width | 使用 feature 指向槽，独立指定两端极点总长和两平行面间距及各自偏差。pitch_mm 单列端圆中心距。 / Reference the slot by feature. Supply separate tolerances for overall tip-to-tip length and rail spacing. pitch_mm records end-centre spacing. |
| slot_radius | 可选，指定 feature、nominal_mm 和 reference=true，核两个实测半径。端圆由槽宽派生，括号为参考值，limits_mm 为宽度界限的一半。省略时自动给出实测参考标注。 / Optional. Supply feature, nominal_mm and reference=true. Check both measured radii. Parentheses identify the reference value. Its limits are half the width limits. Omitting this row adds the measured reference callout automatically. |
| distance | 两个横向坐标各用一项，between 关联特征和参考平面或已定位特征，需能沿同轴尺寸链连回平面或基准。槽心到本槽侧壁的半宽在整体移动时保持不变，即便标成基准也不能单独定位。缺尺寸、无定位基准链时待核。 / Locate the midpoint in both transverse directions. Each distance chain must reach an independent plane or datum. A half-width to the slot's own rail remains constant under translation, even with a datum label. Missing sizes, coordinates or origins remain unresolved. |
| projection.leaders | 逐个单件特征记录候选数、可见数、选定视图、纸面点、首交三维点和目标面序号。 / Per part feature, inspect tested and visible counts, selected view, paper point, first solid intersection and face index. |

单件特征的引线端点必须在可见投影轮廓 0.035 纸面毫米以内，且视线首交点须属于指定修剪面。半径引线限于端圆面。没有可信候选时记 NO_VISIBLE_CONTOUR，无位置时记 UNPLACED，均待核。来图擅改引线会报 LEADER_CHANGED。公称几何阈值、纸面偏差和实际加工偏差独立。

A part leader must lie within 0.035 paper mm of a visible projected edge. Its first ray hit must belong to the specified trimmed face. A radius leader targets an end cylinder. Missing visibility (NO_VISIBLE_CONTOUR) or space (UNPLACED) leaves the check unresolved. Audit flags an edited leader as LEADER_CHANGED. Geometric comparisons, paper deflection and machining tolerances use separate limits.

单边开口、盲槽、侧壁穿孔、斜槽、端口倒角或非解析曲面不在本类识别范围内。声明无法唯一匹配的槽会失败。旧版仅标两面间距的图仍按原项目核对，coverage.unreferenced_slots 提示未绑定的整槽。整槽不能直接充作形位控制对象，请选具体面。未声明的加工细节须人工审查。

Open notches, blind pockets, perforated walls, oblique slots, bevelled mouths and non-analytic surfaces are outside this recognition class. Declaring a slot without a unique match fails. Older drawings that specify a rail gap retain that scope. See coverage.unreferenced_slots for unbound profiles. Select individual faces for geometric controls. Review undeclared machining detail separately.

## 引线笔宽和尺寸界线 · Plotted leader clearance

出图与审图都分别检查引线杆、两侧箭翼与 DIM 实线和 MARK 剖切标记的距离。对有限线段取最短中心线距离，减去两笔半宽之和。审图读取 SVG 的 stroke-width，净距小于 0.05 纸面毫米时报告 LEADER_INK_CLEARANCE，附特征、杆或翼、目标图层、目标引用和带符号净距。负数表示笔画包络相交。引线与尺寸线的默认笔宽分别为 0.25 和 0.23 mm。例如平行中心线相隔 0.30 mm 时净距为 0.06 mm，若尺寸笔增至 0.43 mm，相同布置的净距变为 −0.04 mm。

Drawing and audit check the shaft and both wings separately against solid DIM and MARK strokes. Subtract the sum of the two half-widths from the shortest distance between finite segments. The SVG audit reads stroke-width and reports LEADER_INK_CLEARANCE below a 0.05 paper mm gap, including the feature, shaft or wing, target layer, reference and signed gap. Negative values mean intersecting stroke envelopes. With 0.25 and 0.23 mm pens, parallel centrelines 0.30 mm apart leave 0.06 mm. A 0.43 mm dimension pen changes the same gap to −0.04 mm.

允许箭尖与界线共用一点。每段从箭尖起保留至多 1 mm 且不超过本段三分之一的连接区，余段按上述净距筛查。出图另留 0.001 mm 取整余量。原引线杆中心线穿越检查继续覆盖全段。CUT 剖切虚线按全长保留避让带，LEADER_CUT_ENVELOPE 表示进入这条带，未按虚实段相位判定实际墨迹。这些限值是本工具的排布规则，不代表行业标准、任意字体或打印设备的可读性认证。

A tip may meet an extension line. The joint allowance is at most 1 mm from the tip and at most one third of the segment. Clearance applies to the rest of each stroke. Plotting adds 0.001 mm for rounding. The shaft centreline crossing check still covers its full length. A dashed CUT line reserves a continuous corridor. LEADER_CUT_ENVELOPE indicates intrusion into that corridor. Actual contact depends on the dash phase. These are local layout criteria. Review standards, lettering and printer behaviour separately.

## 实例与明细 · Occurrences and BOM

普通装配如 [assembly.json](assembly.json)，每个实例用 id 引用 part，将局部几何按 xyz_mm 和可省的右手正交 basis 放到世界坐标。basis 按局部 X、Y、Z 三列给出。世界坐标装配 STEP 可改用顶层 exchange，内含 step、sha256、revision。此时 parts 只给料号对应的 revision 和可选 material，instances 各项给 id、part、products。products 必须是实际 STEP 装配关系中唯一且分配完整的产品名称，见 survey 返回的 bodies。同一产品有多次装入时追加 # 和 STEP 实例号，仍不唯一则拒绝。可另给 bounds_mm、centroid_mm、volume_mm3 核实各实例。API 内存来源的键为 exchange。重复料号比较体积、面片面积与数量，料号等同性仍需设计者核实。

For local parts follow [assembly.json](assembly.json). Give each instance an id, part, xyz_mm and optional right-handed orthonormal basis with local X, Y and Z vectors as columns. Alternatively provide a single world-space assembly in exchange with step, sha256 and revision. Then parts hold only revision and optional material, and each instance gives id, part and products. Assign every unique STEP product name from the occurrence links exactly once. Inspect bodies from survey first. Shared products use a # suffix with the STEP occurrence identifier. Remaining ambiguities are rejected. Optional bounds_mm, centroid_mm and volume_mm3 check each occurrence. The in-memory source key is exchange. Repeated part numbers are checked for body and face counts, volume and face areas. Confirm part equivalence independently.

## 判读 · Reading the result

- sheet.svg 为 A2 第三角法三视图和 A–A 断面。section 指定轴法向与 at_mm 位置。对所有实例统一消隐，剖切按实体与平面求交。绘图曲线按纸面约 0.025 mm 偏差折线化。未在主图找到合适气泡位置时，details-01.svg 等附页以独立视图标识对应实例，不表示在该处装入或在原视图可见。BOM 以 bom.csv 为准。DXF 采用同一纸面毫米坐标、分层折线和文字，按 1:1 打印。目标 CAD 的字体和导入需另验。
- The A2 main sheet contains three third-angle views and a plane section at the requested axis and at_mm. Hidden lines are resolved for the full installation. Section regions come from actual intersections. Curves are plotted at about 0.025 mm paper deflection. Additional details-01.svg sheets show isolated occurrence identities when main-sheet balloons cannot be placed. Their layout carries no installed-position or visibility claim. Consult bom.csv. Layered DXF polylines and text use paper millimetres for 1:1 plotting. Confirm import and lettering in the intended CAD reader.
- audit 比对本模块生成的主图 SVG，检查缺项、重复、变值、引用、版次、文字预留区、引线与引线或标注线交叉和其他图元变更。可指定 --out 新目录从原始要求重排，旧图判定保持。verify 复算整包，含附页、DXF 和来源几何。仅支持本模块标记格式，任意排版改动也会触发复查。每份 STEP 上限 64 MiB，合计上限 128 MiB，至多 72 个料号、256 个实例，每份 STEP 至多 512 个实体。大图宜拆分，注记超出栏宽或容量时拒绝。
- Audit compares the main SVG produced by this module, including missing, duplicate, conflicting and stale marks, references, text reserves, leader crossings and other vector changes. Use --out with a new path to regenerate from the trusted inputs. The old verdict stands. Verify rebuilds the full inventory including details, DXF and source geometry. Other SVG layouts and manual edits require review. Each STEP is limited to 64 MiB, combined 128 MiB, at most 72 part numbers, 256 instances and 512 solids per STEP. Split busy drawings when labels or registers exceed the available space.
- 0 表示声明项已筛查或测量，1 表示冲突，2 表示输入或证据错误，3 表示待核。SCREENED 仅覆盖给定要求。制造、装配可行性、干涉、原生图纸、标准符合性及安全均须另审。
- Exit 0 indicates a completed measurement or scoped check. Exit 1 records a conflict, 2 an input or evidence error and 3 an unresolved check. SCREENED applies only to supplied requirements. Manufacturing, fit, interference, native drawings, compliance and safety require separate review.

