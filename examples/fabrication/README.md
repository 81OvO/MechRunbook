# 折弯板与焊接机架 · Folded sheets and welded frames

本工具按合成尺寸离线构建 OCCT 实体，检查形状、接触和 STEP 往返。尺寸为 mm，角度为度。样例的板厚、K 因子和焊脚尺寸是假设值。制造、承载、防护效果和安全均待核实。

Build nominal solids offline with OCCT. Distances are in mm and angles in degrees. Stock dimensions, bend factors and weld sizes are synthetic inputs. No manufacturing, structural, protective or safety release is issued.

## 调用 · Run

在源码根执行。发现工具无需 OCP。构建与验证按 [solid 依赖说明](../../docs/solid.md)准备可选的 OCP 8。每次构建使用不存在的输出目录，单独保存返回的 `manifest_sha256`。

Run from the source root. Discovery works without OCP. See [the solid setup](../../docs/solid.md) for the optional OCP 8 kernel used for build and verification. Use a fresh output directory and keep the returned manifest digest independently.

~~~powershell
python -B -m mechrunbook fabrication tools
$report = python -B -m mechrunbook fabrication build examples/fabrication/guard.json --out work/guard | ConvertFrom-Json
python -B -m mechrunbook fabrication verify work/guard --expect-sha256 $report.manifest_sha256
python -B -m mechrunbook fabrication build examples/fabrication/frame.json --out work/portal
~~~

~~~python
from pathlib import Path
import json
from mechrunbook.fabrication import build, verify

request = json.loads(Path("examples/fabrication/frame.json").read_bytes())
request["revision"] = "F2"
request["parameters"].update(W=820, H=930, t=4)
report = build(request, out="work/revised")
replay = verify("work/revised", expect_sha256=report["manifest_sha256"])
~~~

| 输入 · Input | 预期 · Expected |
| --- | --- |
| [guard.json](guard.json) | SCREENED，四折一体罩板，展开 740.127432 mm · single solid, four bends |
| [collision.json](collision.json) | FAIL，回边穿入首段 · the return leg intersects the first run |
| [frame.json](frame.json) | SCREENED，三件空心构件与两条焊缝 · three hollow members and two weld solids |
| [overlap.json](overlap.json) | FAIL，横梁左端未裁，重叠 11,412 mm³ · missing left trim causes interference |

退出码 0 表示完成约定的筛查，1 表示检出冲突，2 表示输入、几何计算、依赖或证据错误。验证会从绑定的 `input.json` 重建并逐字节比对清单和所有文件。验证成功的失败样例仍返回 1。Python 可省略 `out` 做同等计算而不落盘。

Exit 0 means the stated offline checks completed, 1 indicates a detected failure, and 2 indicates invalid input, kernel, dependency or evidence errors. Verification reconstructs every file and compares the exact inventory and bytes. A reproducible FAIL still exits 1. Omit `out` in Python for the same in-memory calculation.

## 输入及结果 · Contract

公共字段为 `schema=1`、`unit="mm"`、`revision` 和 `type`。可选 `parameters` 最多含 128 个有界标量。数值字段可直接给数、用 `"$t"` 或 `"=$height-2*($r+$t)"` 引用。变量必须用到。表达式沿用 machine 的受限算术，三角函数用弧度。构件与焊缝标识符须以英文字母起始，仅含字母、数字或下划线，最长 64 字符，忽略大小写后也必须唯一。

Use `schema=1`, `unit="mm"`, a short printable ASCII `revision` and a `type`. Up to 128 numeric `parameters` can drive values such as `"$t"` and `"=$height-2*($r+$t)"`. Every parameter must be used. Formulas use the restricted machine arithmetic with trigonometric functions in radians. Member and weld IDs have up to 64 ASCII letters, digits or underscores, begin with a letter and must be unique ignoring case.

`model.step` 保留实体及其位置。每个回读实体须通过拓扑、边界、质心、体积和与原体交集的比较。钣金还核全部内外圆柱半径。输入摘要按 `api.digest(request)`，清单另绑各文件字节。使用同一软件与内核版本复算。

The STEP exchange checks each solid's topology, placement, centroid, volume and intersection with its source. Sheet checks include all inner and outer cylindrical radii. The request digest uses `api.digest(request)`. File byte hashes are recorded separately in `manifest.json`. Replay with the same package and kernel versions.

### 平行折弯 · Parallel bends

- `type="sheet"`。截面从 XY 原点沿 +X 起步，转角绕 +Z，正角为左转。沿 +Z 拉伸 `width_mm`。按切点之间的实际直段长列出 `runs_mm`，首尾为自由端至切点长。两段之间逐个列 `bends`，每项给 `inside_radius_mm` 和带符号的 `angle_deg`。支持 1 至 12 折，每折绝对转角 1° 至 175°。所有直段和半径均须为正。
- `thickness_mm` 为恒定板厚 t。半径 r 为内半径。令 θ 为绝对转角的弧度值。中性层弧长 BA = θ(r + Kt)，外侧退距 S = (r + t) tan(θ/2)，折弯扣除量 BD = 2S − BA。展开总长等于直段总长加各段 BA。K 为用户输入的 `k_factor`，范围 0 至 1。几何恒厚实体按 r + t/2 计体积，K 偏离 0.5 时与展开坯料体积不同，两者分别列示。
- `fold_order` 可给从 1 起的折序置换，默认按截面顺序。每步固定上游，按中性层长度不变逐折转动，角增量不大于 10°。每个姿态用解析包围盒预筛，再对候选段做实体距离及相交体积检查。相邻段共边。隔一段只查接触，更远的段另查 `clearance_mm`。间距不大于 0.000001 mm 按接触处理。首个失败姿态中止折序计算，`final_issues` 独立保留终态检查。终态接触时 STEP 分段输出供诊断。
- `flat.dxf` 为毫米制矩形板坯，X 轴沿展开方向。仅 `CUT` 是轮廓，`TANGENT` 标注弯曲区边界，`BEND_UP` 和 `BEND_DOWN` 标注正负转角的中心线。`bends.csv` 给出折序、角度、半径、弧长、扣除及坐标。折序抽样会漏检采样间碰撞，模具、压机、回弹、材料和工序适用性未验证。

The XY section starts at the origin along +X. Positive turns go counterclockwise about +Z. `width_mm` is the +Z extent. Use tangent lengths in `runs_mm`, including the two free-end lengths, and one signed angle and inside radius per bend. Supply 1–12 bends with absolute turns of 1–175°. The blank length is the sum of runs and neutral-axis allowances θ(r + Kt). Outside setback is (r + t) tan(θ/2) and deduction is twice the setback minus the allowance. θ uses radians here. The constant-thickness folded geometry uses r + t/2 and can differ in volume from the K-based blank.

The optional one-based `fold_order` defaults to path order. During each bend the upstream side stays fixed and the neutral arc length stays constant. Poses are sampled at increments of at most 10°. Candidate segments undergo solid distance and overlap checks. Direct neighbours share edges. Segments with one intervening segment are checked for contact only. More distant pairs also require `clearance_mm`. Gaps at or below 0.000001 mm count as contact. Sampling stops at the first failure. Final geometry is checked separately and a self-contacting final state exports diagnostic segments. Between-sample motion, dies, machinery, springback and material behaviour are outside scope.

Read `flat.dxf` along X in mm. Only `CUT` denotes the blank perimeter. `TANGENT` bounds the bends, and `BEND_UP` and `BEND_DOWN` mark positive and negative bend centres. Consult `bends.csv` for dimensions and sequence.

### 空心构件和焊缝 · Hollow members and seams

- `type="frame"`。可给 2 至 32 个 `members` 及至多 64 条 `welds`。构件以 `start_mm`、`end_mm` 确定名义中心线。垂直于它的 `width_axis` 给出截面宽度正向，截面高向由轴向叉乘宽向得到。`section_mm` 为外宽、外高和壁厚。采用理想直角矩形空心截面。
- `trim_mm=[a,b]` 为首末端沿中心线向内裁除的长度。`mitre_deg=[α,β]` 是各切面绕截面高向的斜切参数，绝对值不超过 70°。以沿宽向距中心的有符号距离 u 和中心线名义长度 L 表示，起止轴向位置为 a + u tan α 与 L − b + u tan β。`cutlist.csv` 分开列中心净长、长短边和涵盖两端斜切的最小毛料跨度。未加锯缝、工艺余量或套裁。
- 每条直线等脚角焊缝有起止点、`leg_mm` 和有序构件对 `members=[A,B]`。`a_dir`、`b_dir` 从焊根分别沿 A、B 表面指向焊趾，二者与焊缝轴互相垂直。用三角棱柱建实体，将两个完整焊脚面分别与指定构件外壳求交，要求接触面积达到焊脚长乘焊缝长度。检查焊接连通性、构件与焊缝间的实体交叠。`welds.csv` 记录位置、长度、名义喉厚及实算接触面积。未验焊接可达性、强度、变形和工艺。

Provide 2–32 `members` and up to 64 `welds`. A member's nominal centreline runs from `start_mm` to `end_mm`. Its perpendicular `width_axis` orients the [outer width, outer height, wall] section. Height follows axis cross width. For signed transverse offset u, the cut planes are at a + u tan α and L − b + u tan β along the centreline. Use inward trims [a,b] and signed mitre angles [α,β] within ±70°. The cut list distinguishes net centre length, edge lengths and minimum stock span. Corners are sharp. Kerf and nesting are excluded.

Each equal-leg fillet is a triangular prism with a root segment and two leg directions pointing along the surfaces of the named members. `a_dir`, `b_dir` and the root axis must be mutually perpendicular. The full contact rectangles are intersected with the assigned shells. The screen checks seating, weld connectivity and solid overlap. `welds.csv` includes nominal throat and measured contact areas. Weld access, distortion and strength require separate evaluation.

## 原生代码 · Native code

[离线编译和校验](../../native/fabrication/README.md)只检查原生构建库及参数计划。原生状态为 `NOT_RUN`。独立件支持局部截面建模，板宽有单独的驱动尺寸编辑路径。其他改版需重新构建。没有原生自动展开、焊件特征、自动装配或实机验收。

[Offline compilation and validation](../../native/fabrication/README.md) covers a native part builder and parameter plans. The sheet width has an explicit driving-dimension edit path. Other changes require regeneration. Native sheet-metal flattening, weldment features, automatic assembly and host testing are outside this path.
