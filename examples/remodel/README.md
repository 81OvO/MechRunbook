# STEP 改型与换件 / Direct STEP edits and occurrence replacement

## 快速复算 / Reproduce the examples

在包含 `mechrunbook/` 的源码根使用 Python 3.12 和项目 [OCCT 8 可选依赖](../../docs/solid.md)。每次输出选新目录。示例在本地生成几何和真实的 SHA-256。命令中的 `HASH` 换成首次构建返回、另存保管的 `manifest_sha256`。

Run from the source root with Python 3.12 and the [optional OCCT 8 dependency](../../docs/solid.md). Use a fresh directory for each output. The example generator writes real geometry and pins its bytes. Replace `HASH` with the `manifest_sha256` you retained separately from the first build.

```text
python -B -m mechrunbook remodel tools
python -B examples/remodel/make_case.py work/takeover
python -B -m mechrunbook remodel scan work/takeover/fixture.stp
python -B -m mechrunbook remodel build work/takeover/change.json --out work/revised
python -B -m mechrunbook remodel verify work/revised --expect-sha256 HASH
python -B -m mechrunbook remodel build work/takeover/replace.json --out work/swapped
python -B -m mechrunbook remodel build work/takeover/ambiguous.json --out work/rejected
```

[改型条件](change-operations.json)把两孔改成三孔、放大凸台并改槽宽、槽长与上表面。另一个正例按安装面和两个定位孔，把旋转 90° 且平移过的备件替入两个实体中的一个。两例输入互相独立。[歧义例](ambiguous-operations.json)仅指定直径，会同时命中两个通孔和一个盲孔，预期返回 `FAIL` 和 `AMBIGUOUS_FEATURE`。

The [change fragment](change-operations.json) replaces two through bores with three, enlarges the pad, changes the slot and offsets the top face. A separate example replaces just one of two solids using a donor translated and rotated 90° from its final pose. The [ambiguous fragment](ambiguous-operations.json) selects by diameter alone. Two through bores and one blind bore match, so it returns `FAIL` and `AMBIGUOUS_FEATURE`.

## 接手陌生零件 / Using a new part

```python
from pathlib import Path
from mechrunbook import remodel

folder = Path("work/takeover")
part = folder / "fixture.stp"
inventory = remodel.scan(part)
request = {
    "schema": 1,
    "units": "mm",
    "source": {"file": part.name, "sha256": inventory["source_sha256"]},
    "operations": [{
        "op": "resize",
        "body": {"contains_mm": [5, 24, 5]},
        "feature": {"kind": "hole", "at_mm": [65, 40, 8],
                    "axis": [0, 0, 1], "diameter_mm": 6},
        "diameter_mm": 7,
        "depth_mm": 6
    }]
}
r = remodel.build(request, out="work/port", base_dir=folder)
review = remodel.verify("work/port", expect_sha256=r["manifest_sha256"])
print(review["status"], review["issues"])
```

### 中文

- 先用 `scan` 读本地单文件 STEP。支持毫米制、封闭有效实体及多实例装配。导入按世界坐标列出每件的 `bbox_mm`、`centroid_mm`、`volume_mm3`、`features` 和等径同跨度的候选通孔组 `through_groups`。不读取文件名含义、产品名或面序号。以实际设计意图确认候选组，显式列出要改的孔。
- `source` 和 `replace.part` 写本地 `.step` 或 `.stp` 文件名及小写字节摘要。文件与请求同目录，标准输入 `-` 以当前目录为准，Python 使用 `base_dir`。禁止路径穿越、链接和外部引用交换。每件最多 32 MiB，共 64 MiB，至多 8 种摘要。每个文件上限 256 个实体、12000 个面。请求上限 1 MiB、32 步，每组孔或跟踪引用上限 64 个。
- `body` 用实体内部实心点 `{"contains_mm":[x,y,z]}` 或 `{"ref":"…"}`。后者可用本次请求初始或当前实体的几何指纹。面或特征用当前 `ref`，也可以按 `kind` 加可选 `at_mm`、单位向量 `axis`、`diameter_mm` 或槽的 `width_mm` 匹配。孔和圆柱按轴线有限段选，槽按截面中心轴选，平面要求点严格在修剪后有材料的面内，外法向有方向。圆柱轴匹配允许反向。面面积形心可能落在孔内，不能直接当拾取点。零命中、多命中和错轴都拒绝。
- `references` 可填一组 `{id,body,feature}`，用于追踪后续依赖。系统逐步查回几何，记录旧新标识和实际移位，导出后再逐件查回。平面指纹包含有限轮廓，圆形特征还按轴向端点区分。改孔径和盲孔深度可保留入口引用。等数量换孔按给定列表顺序对应，数量变化时仅保留同轴可唯一找回的旧引用。影响换件的孔、面和维护接口应显式跟踪，缺失时无条件拒绝。跨文件版本先查新指纹与 `readback.references`。
- 未显式指定对应关系时，自动修复要求有限面有实交面积，或同轴特征有共同轴段。原先给出 `at_mm` 的引用还必须保有该拾取点。平面偏置后拾取点跟随平移，随后再检查改孔等操作是否切掉该点。查看 `reference_repairs` 中的 `common_area_mm2`、`common_axis_mm` 和 `pick_mm`。旧引用丢失时返回 `LOST_REFERENCE`。后续操作也会复核之前的特征指纹，失效的选择器返回 `MISSING_FEATURE`。
- `resize` 可改 `hole` 的 `diameter_mm`、盲孔或盲槽的 `depth_mm`、`boss` 的 `diameter_mm` 和 `height_mm`，以及 `slot` 的 `width_mm` 与含圆端的总 `length_mm`。各项可用 `center_mm` 横向移位，轴向坐标须在原跨度内。凸台沿底面法向生长，盲孔或盲槽保留入口端。槽限等宽直长圆槽。自由外圆 `cylinder` 仅识别。相邻共轴台阶段标为 `stepped`，不按独立通孔修改。
- `pattern` 需要 `holes` 逐个列出同轴向、同跨度的通孔选择器，`diameter_mm` 指定新孔径。可选 `centers_mm` 给出新的全部孔轴点，允许改数量和孔距。先还原原坯再钻孔，必须完整切除预期材料。与其他孔相交、开到外缘或损失无关壁时拒绝。
- `offset` 用 `feature` 指定平面，`distance_mm` 沿外法向有符号偏置。实体按修剪区域增删材料，保留内环。贯通孔深度、盲孔深度及相邻凸台露高可能变化。要求新面的面积与平移后的形心一致，反向操作能恢复原实体。
- `replace` 需要单实体 `part`，原件 `datums` 和备件 `replacement_datums` 各含 `mount`、`primary`、`clock` 三个选择器。安装平面外法向定向，第一定位孔或凸台轴心定原点，第二轴心定转角。要求定位轴垂直且与同一实面相接，原、备件定位类型、孔径和孔距一致，盲孔或凸台接合深度也须一致。结果列出局部到世界的 3×4 刚体矩阵、重定位残差和修复映射。检查换件后的实际实体交叠。未指定的配合、接口和其他约束仍需复核。
- 换件时，原拾取点仍有效就保留其世界坐标。只有原件和备件都为同一基准显式给出 `at_mm`，且失效的跟踪点与原基准拾取点重合时，才允许使用变换后的备件基准点。用 `ref` 选面不授权移动任何具体支承点。即使共用同一安装面或同一孔轴，额外支承点被新孔切掉、额外轴向点超出缩短后的孔段，均返回 `LOST_REFERENCE`。

### English

- Start with `scan` on one self-contained millimetre STEP exchange holding valid closed solids. Each occurrence is reported in world coordinates with `bbox_mm`, `centroid_mm`, `volume_mm3`, analytic `features` and candidate equal-size, equal-span `through_groups`. Product names, filenames and face indices do not select geometry. Confirm design intent before explicitly listing affected holes.
- Provide a local `.step` or `.stp` basename and lowercase byte digest for `source` and each `replace.part`. Use the request directory, the current directory for stdin `-`, or `base_dir` in Python. Directory traversal, links and external reference exchanges are rejected. Limits are 32 MiB per exchange, 64 MiB total, 8 distinct digests, 256 solids and 12,000 faces per file. Requests allow 1 MiB, 32 operations, 64 tracking references and 64 holes per group.
- Pick a `body` by a material point `{"contains_mm":[x,y,z]}` or the original or current geometric fingerprint `{"ref":"…"}`. Select features by their current `ref`, or use `kind` with optional `at_mm`, unit `axis`, `diameter_mm` or slot `width_mm`. Pick on the finite centre axis of a hole, boss or slot. A plane pick must lie strictly inside the trimmed face. Its outward normal is directed. Circular axes accept either sign. A plane's area centroid may lie in a cutout. Missing, ambiguous and wrong-axis picks stop the job.
- Track downstream dependencies with optional `references` entries `{id,body,feature}`. Each rebuild records old and recovered identifiers. A final fresh import resolves the occurrences and references again. Plane fingerprints include the finite boundary. Circular features retain an axial endpoint through diameter and blind-depth changes. For equal counts, list order establishes the correspondence to new centres. When counts change only unique surviving axes can retain old references. Specify all critical interfaces. Missing tracked geometry stops the job. For another revision use the new body fingerprints and `readback.references`.
- Automatic correspondence requires positive common trimmed area on a plane or an overlapping segment on a shared axis. A tracked `at_mm` must still lie on that feature. A declared face offset translates the pick before a later bore or other edit is checked against it. Inspect `common_area_mm2`, `common_axis_mm` and `pick_mm` in `reference_repairs`. Lost tracking gives `LOST_REFERENCE`. Earlier fingerprints are revalidated for subsequent commands. A stale selector gives `MISSING_FEATURE`.
- `resize` accepts `diameter_mm` on a `hole` or `boss`, `height_mm` on a boss, `width_mm` and end-to-end `length_mm` on a straight capsule `slot`, and `depth_mm` on blind holes or slots. Optional `center_mm` moves the profile laterally with the axial coordinate inside the old span. Bosses retain the base and blind cuts retain the opening. Free `cylinder` walls are inspection-only. Adjacent coaxial shoulders are classified as `stepped` and cannot be edited as individual through holes.
- `pattern` takes explicit through-bore selectors in `holes` with a common axis direction and axial limits. Set the new `diameter_mm`. Optional `centers_mm` replaces the entire selected set and can change the count and pitch. The original stock is restored before drilling. A clipped cut, overlap, edge breakout or loss of an unrelated wall stops the edit.
- `offset` applies signed `distance_mm` along a selected plane's outward normal. The prism follows the actual trimmed face, including inner loops. Adjacent bore depths and exposed boss heights can change. The translated face must retain its area and translated centroid. Reversing the edit must recover the original solid.
- `replace` requires a single-solid `part`. Both `datums` and `replacement_datums` contain three selectors named `mount`, `primary` and `clock`. The outward mounting normal, first locator centre and direction to the second centre define a rigid frame. Two perpendicular hole or boss axes must meet the same physical face. Locator types, diameters, pitch, and blind engagement or boss heights must agree. Inspect the local-to-world 3×4 matrix, locator residuals and repair map. The assembled replacement is checked for nominal solid interference. Other interfaces and constraints need separate review.
- Replacement retains each valid world-space pick. A lost pick may move to a transformed donor point only when both selectors explicitly give `at_mm` for the same datum role and the tracked point coincides with that original datum pick. A `ref` alone cannot relocate a support point. An additional support removed by a new hole or an additional axial pick beyond a shortened bore triggers `LOST_REFERENCE`, even on the same datum feature.

## 证据与限制 / Evidence and limits

`report.json` 内 `history[].difference` 用实际前后实体求交，分别列增料、减料和净变化。局部改型另比较两次恢复原坯的实交集。回读逐件比对包围盒、形心、体积、交集和特征。编辑件对其余件先筛包围盒，再算候选体积交叠。点位容差 0.00001 mm，方向向量距离 0.0000001，体积比较绝对容差 0.00001 mm³、相对容差 0.00000002。面接触不计体积干涉。

`history[].difference` in `report.json` measures added, removed and net volume by intersecting the actual before and after solids. Local edits also compare recovered stock by solid intersection. A fresh import checks every occurrence's bounds, centroid, volume, common solid and recognized features. Edited occurrences are screened against others by bounding boxes and then by exact common volume. Position tolerance is 0.00001 mm, direction-vector distance 0.0000001, and volume comparison uses 0.00001 mm³ absolute and 0.00000002 relative tolerance. Touching faces alone have no volumetric overlap.

| 结果 / Result | 含义 / Meaning |
|---|---|
| `OK` / 0 | 完成声明的离线几何检查，成功包含 `model.step`。Declared nominal geometry checks completed. A successful build includes `model.step`. |
| `FAIL` / 1 | 设计或几何被拒，保留失败步骤与原因，无部分改型文件。Geometry or intent rejected. Evidence retained without a partial STEP. |
| `ERROR` / 2 | 输入、来源、依赖或证据错误。Invalid input, source, dependency or evidence. |

两个结果包均含 `request.json`、`sources/` 原始字节、`report.json` 和版本化 `manifest.json`。使用原始清单摘要复验会重建整包，检查每一项内容和目录。失败包的 `verified=true` 表示该失败可复现。必须另看 `status`。默认还原世界坐标中的几何实例，原装配树、产品属性、原生特征历史、配合、约束和运动均不在内。未覆盖复杂自由曲面编辑、加工、强度、安全或原生 CAD 实测。

Both verdicts archive `request.json`, source bytes under `sources/`, `report.json` and a versioned `manifest.json`. Replay with the original pin regenerates the complete bundle and compares every file and directory. A reproducible failure also has `verified=true`. Always inspect `status`. Export preserves geometric occurrences in world coordinates. It does not recover the original hierarchy, product metadata, native feature history, mates, constraints or motion. Free-form surface editing, manufacturability, strength, safety and native CAD execution are outside this check.
