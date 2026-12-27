# 多实体、放样和曲线扫掠 / Multiple solids, lofts and guided sweeps

从项目源码根目录使用 Python 3.12。构建与复算使用 [solid 的 OCCT 依赖](../../docs/solid.md)。每次构建用新目录，把首次返回的 `manifest_sha256` 另存为可信摘要。

Run from the source root with Python 3.12. Build and replay use the [optional OCCT dependency](../../docs/solid.md). Choose a fresh directory and retain the returned manifest digest independently.

```powershell
python -B -m mechrunbook shapeops tools
$r = python -B -m mechrunbook shapeops build examples/shapeops/duct.json --out run-duct | ConvertFrom-Json
python -B -m mechrunbook shapeops verify run-duct --expect-sha256 $r.manifest_sha256
```

```python
import json
from pathlib import Path
from mechrunbook import shapeops

request = json.loads(Path("examples/shapeops/rail.json").read_bytes())
report = shapeops.build(request, out="run-rail")
print(report["status"], report["checks"][0]["angle_deg"])
replay = shapeops.verify("run-rail", expect_sha256=report["manifest_sha256"])
```

| 输入 / Input | 预期 / Expected | 测量 / Measurement |
|---|---|---|
| [duct.json](duct.json) | SOLVED | 三截面空心过渡件，三条测线上最小材料弦长约 2.5 mm。Three-station duct, minimum sampled material chord about 2.5 mm. |
| [thin.json](thin.json) | FAIL | 仅壁厚与版次改变。0.8 mm 小于 2 mm。Only wall and revision change. The 0.8 mm chord misses the 2 mm limit. |
| [rail.json](rail.json) | SOLVED | 导轨驱动偏心带材，截面形心转约 +40.04°。An auxiliary curve twists an offset strip, with about +40.04° turn between section centroids. |
| [partition.json](partition.json) | SOLVED | 分割、镜像、平移、重组。两实体相距 3 mm。Split, mirror, translate and rejoin. Output separation is 3 mm. |
| [overlap.json](overlap.json) | FAIL | 圆柱全埋于方块，交叠 72π mm³。A fully embedded cylinder occupies 72π mm³ inside the box. |

## 请求和特征

`schema=1`，`units="mm"`，`revision` 为 1 至 64 字符的非空版次。世界坐标系为右手系，角度用度。特征数组 `features` 按顺序执行，最多 128 项。每项有 `op` 和唯一的 `id`。名称以英文字母起始，仅含英文字母、数字、下划线，最多 64 字符，实体名禁止仅大小写不同。引用只指向已生成的实体。可选 `parameters` 最多 128 个，采用 [solid](../../docs/solid.md) 的有限标量表达式。检查条件都用数值，和设计参数分开。所有参数与实体都须被使用。

- `box`、`cylinder`、`extrude`、`revolve`、`transform`、`fillet` 及 `cut`、`common`、`fuse` 沿用 solid 字段。布尔操作使用 `base` 和 `tool`，必须使基体体积发生可测变化并得到单个连通有效实体。
- `split` 用经过 `origin`、法向 `axis` 的无限平面分割 `base`。负侧命名为 `id`，正侧命名为 `positive`。恰有两块且体积和与原件的相对差不超过 10⁻⁶。两侧都可继续引用。
- `derive` 保留 `base`，生成由其驱动的副本。可依次按 `mirror=true` 镜像、按 `angle` 旋转、按 `shift` 平移。镜像面法向及旋转轴向均取 `axis`，经过 `origin`，默认 +Z 和世界原点。
- `loft.sections` 接受 2 至 24 个平面截面。每项含 `origin`、`profile`，可选正交的 `axis`、`x_dir`，默认 +Z、+X。二维闭合轮廓从首点开始，之后为点或含 `via`、`to` 的三点弧。最多 64 项，末端自动闭合。OCCT 会自动对齐截面边，`ruled=true` 使相邻截面间形成直纹面。尖点和开轮廓不支持。
- `sweep` 用二维 `profile` 沿 `path` 扫掠。路径与可选导轨 `guide` 各由 2 至 32 个不同的三维点插值。起始截面垂直于路径。局部 X 取导轨方向，或投影给定的 `x_dir`。无导轨时默认取投影后的 +X 或 +Y，采用修正 Frenet 标架。有导轨时按路径法平面与辅助曲线的交点控制标架，导轨不要求接触截面。17 个参数站上要求单交点、同向递进。扫掠曲面拟合误差须不大于 0.0001 mm。

`outputs` 列出 1 至 16 个实体。所有输出两两自动检查体积交叠，单纯接触允许。需要设计余量时显式添加间隙检查。`checks` 可为空或含至多 128 项，每项有独立 `id`、`kind` 和下表字段。检查可引用中间实体，连同输出最多导出 32 件。

## Request and features

Use `schema=1`, `units="mm"`, a printable 1–64 character `revision`, right-handed world coordinates and degrees. The ordered `features` array accepts 1–128 operations. Every `op` has a distinct `id` of 1–64 ASCII letters, digits and underscores, starting with a letter. Avoid case collisions. Refer only to earlier bodies. The optional `parameters` object accepts up to 128 named numbers for restricted [solid expressions](../../docs/solid.md). Use literal numbers in inspections. Unused parameters or bodies are rejected.

- `box`, `cylinder`, `extrude`, `revolve`, `transform`, `fillet`, `cut`, `common` and `fuse` follow solid. Booleans use `base` and `tool`, must measurably change base volume and must yield one valid connected solid.
- `split` partitions `base` by a plane through `origin` normal to `axis`. The negative half receives `id` and the positive half receives `positive`. Both are reusable. The two volumes must sum to the original within 10⁻⁶ relative error.
- `derive` retains `base` and creates a driven copy. It applies a plane reflection if `mirror=true`, rotation by `angle`, then translation by `shift`. Plane normal and rotation axis use `axis` through `origin`, defaulting to +Z through world zero.
- `loft.sections` accepts 2–24 planar sections with `origin`, `profile` and optional orthogonal `axis` and `x_dir` (defaults +Z and +X). A closed local 2D profile starts at a point followed by points or three-point arcs with `via` and `to`, up to 64 entries, with implicit closure. OCCT matches edges across stations. Set `ruled=true` for ruled spans. No punctual or open profiles.
- `sweep` carries a 2D `profile` along `path`. Interpolate 2–32 distinct 3D points per path or optional `guide`. The first section is normal to the path. The projected `x_dir` overrides the initial radial direction. Without a guide, default to projected +X or +Y and a corrected Frenet frame. With a guide, its normal-plane intersection controls orientation without contact. The rail must cross once and progress forward at 17 sampled stations. The surface fitting error limit is 0.0001 mm.

List 1–16 final solids in `outputs`. All output pairs are screened for positive-volume overlap. Touching is allowed unless a clearance is specified. Supply 0–128 `checks` with independent IDs, a `kind` and the following fields. Intermediate witnesses and outputs are limited to 32 distinct solids together.

## 量测与适用范围 / Measurements and limits

| kind | 字段 / Fields | 判据 / Criterion |
|---|---|---|
| thickness | body, min_mm, lines | 1 至 64 条直线各含 through 与 direction。实体相交点排序，逐段判别内外，量最薄材料弦。Each line gives a point and direction. Classify intervals between intersections and compare the shortest material chord. |
| surface | body, min_radius_mm, grid | 每面取 3 至 15 阶 UV 网格，默认 5，检查修剪面内法向、切向夹角及最大绝对主曲率。Sample trimmed interiors for normals, tangent conditioning and principal curvatures. Reciprocal peak magnitude gives minimum sampled radius. Flat surfaces have null radius. |
| clearance | a, b, min_mm | 无实体交叠且最短距离达标。Require zero common volume and at least the specified solid distance. |
| overlap | a, b, min_mm3 | 要求正交叠体积，可检查布尔融合前的嵌入量。Require positive common volume to check engagement before fusion. |
| turn | body, origin, axis, stations_mm, min_deg, max_deg | 两个递增轴向位置各取一个闭合截面，按右手系求两面积形心绕轴有向夹角。Measure the signed principal turn of two section area centroids about the given axis at increasing offsets. |

核验从 `model.step` 回读最终实体，从 `body-<id>.step` 回读分体及中间检查件。对照体积、面积、质心、包围盒及双向边界顶点。体积和面积相对限差 2×10⁻⁶，质心及包围盒向量差、顶点边界分类容差 0.0002 mm。每件做拓扑及自交检查。尺寸下限比较考虑 0.0000001 mm 数值余量，角度余量 0.000001°。这些是离线数值判据。斜向弦长、拟合截面、离散导轨与有限曲面采样无法保证全局法向壁厚、连续曲率或几何连续等级。运动、实机、强度、流体、制造和安全另验。

Final probes use the reimported `model.step`. Per-body and intermediate witnesses use `body-<id>.step`. Compare volume and area within 2×10⁻⁶ relative error, centroid and bounds vectors within 0.0002 mm and boundary vertices in both directions at 0.0002 mm. Check topology and self-intersections. Numerical comparisons allow 10⁻⁷ mm for length and radius minima and 10⁻⁶ degrees for angles. Oblique chords, fitted plane sections and sampled guide and surface checks cannot establish global normal thickness, continuous curvature or seam continuity. Motion, host execution, strength, fluid behavior, manufacturing and safety require separate evidence.

`input.json` 保存请求，`result.json` 保存特征历史与测量，`manifest.json` 逐件绑定字节。复算先核原摘要、版本与输入，再重建并逐字节核对完整目录。`input_sha256` 是规范对象摘要。缺件、额外文件、摘要或内容改变均拒绝。跨内核版本的字节一致性未验证。

`input.json` stores the request. `result.json` records the feature history and measurements. `manifest.json` binds all files. Retain the original manifest digest. Replay pins the version and input, rebuilds, then compares inventory and all bytes. `input_sha256` hashes the canonical request object. Missing, extra or changed files are rejected. Byte identity across kernel versions is unverified.

| 退出码 / Exit | 状态 / Status | 含义 / Meaning |
|---|---|---|
| 0 | SOLVED 或 OK | 指定计算已完成，或工具发现成功。Declared calculations or discovery completed. |
| 1 | FAIL | 有限值越界或输出交叠。A limit failed or outputs overlap. |
| 2 | ERROR | 输入、拓扑、内核或证据错误。Invalid input, geometry, kernel or evidence. |
| 3 | UNVERIFIED | 无确定截面、测线未命中或曲面采样不足。Ambiguous section, missed line or insufficient surface coverage. |

`verified=true` 仅表示复算一致，仍保留失败和待核项。Replay preserves failed and inconclusive verdicts.
