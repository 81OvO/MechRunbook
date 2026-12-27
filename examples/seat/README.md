# 螺接承压工装 / Bolted pressure fixture

先核对坐标、板厚、两级装配和检测力，再按下列顺序联算。使用 Python 3.12。建模与复算需要 [OCP](../../docs/solid.md)。所有操作离线。Windows 启动器使用 MECHRUNBOOK_OCP 指向可信的 OCP 父目录，数值求解另按 [connection](../connection/README.md) 设置。

The fixture origin is midway between the two support bases. X follows the long edge, Y follows the feed direction and Z points up. Use a fresh folder at each build. The drawing ledger is a design record. Native SOLIDWORKS evidence has a [separate procedure](../sw/bridge/README.md). No command here opens a CAD application.

~~~sh
python -B -m mechrunbook seat tools
python -B -m mechrunbook seat build examples/seat/plate.json --out fixture
python -B -m mechrunbook seat verify fixture --expect-sha256 MANIFEST_SHA256
python -B -m mechrunbook seat audit examples/seat/plate.json --drawing fixture/drawing.json
python -B -m mechrunbook seat build examples/seat/shallow.json
python -B -m mechrunbook seat link examples/seat/plate.json --line examples/seat/line.json --settings examples/seat/settings.json --condition trip
~~~

## 改型与审图 / Revision and drawing checks

- [设计](plate.json) 固定压头上止点，行程为空载限距。按当前 gauge_mm 重建，initial_mm 只记录改前厚度。若要对比改前，请另建版本，提供互不相同的原厚度和现厚度。孔坐标按支座中心和 ±bolt_y_mm，M6×25 头部 Ø10 高 6，沉孔 Ø11 深 6.5，支承孔以 Ø6 深 16 和 Ø5 深 20 表达。螺钉长 ±0.20，沉孔深 ±0.10，螺纹深度 ±0.30，头高上偏差 0.10。假设两件位置度均为 Ø0.15 且装配基准已对齐，未包含装配找正误差和附加涂层。先装紧固件再装顶架。工具只核立柱侧向间距。[加厚反例](shallow.json) 旋入不足。
- Each local part has a feature JSON usable with the solid command. STEP files use a fixed header epoch and stable product/occurrence identifiers. The B-rep round trip compares volume, centroid, bounds, common material and drilled axes. Home-position intersections are checked for all 45 pairs. Threads, socket recesses and edge breaks are idealized. The assembled STEP is an exchange model. Editable mates require the separate native workflow.
- 保管原始 manifest.json 字节的 SHA-256，再用 verify 逐件重建。A3 图按 100% 比例检查。audit 对比记录内的版次、来源、特征、标注、数量和选定图元位置。inspect 可单独检查实测纸面片段。输入为 drawing.json 内某一项 paper 页对象，含 boxes_mm 文字矩形 [xmin,ymin,xmax,ymax]、leaders_mm 引线和 protected_mm 边线 [x1,y1,x2,y2]，均按 ID 索引。gap_mm 为要求的最小净距。坐标同向即可，不能混用 PDF 点和 mm。
- Inspect checks rectangular text extents against finite segments, text overlap and strict interior crossings of leaders with protected edges. It does not read arbitrary SVG or PDF files, detect every obstruction, validate standards, or replace review at print scale. A successful record check cannot authenticate external measurements or substituted image bytes. Use verify for the complete generated set.

## 联算 / Load transfer

Use [line.json](line.json) and [settings.json](settings.json) as a matched example. Link recomputes the [line](../transferline/README.md), checks source and units, material density, post height, hole spacing, head position, part, force, preload, bolt pads and tolerances. The linked sweep adds the cap and sleeve to all normal and specified stopping intervals. Axial head clearance, cap contact, coaxial sleeve fit and the minimum moving mass of the head are assessed separately. Use the returned connection only when screening_status is PASS. Trip is an equivalent peak, with no dynamic impact. The fitted screw and full three-dimensional contact have different levels of detail. The equivalent seat is 6.5 mm below the plate top. Local removal of material at the four holes, thread and bearing strength are outside this calculation.

~~~python
from pathlib import Path
import json
from mechrunbook import seat, transferline, connection

folder = Path("examples/seat")
read = lambda name: json.loads((folder / (name + ".json")).read_bytes())
a, line = read("plate"), read("line")
assert line["station"]["source_sha256"] == seat.layout(a)["input_sha256"]
case = seat.link(a, line, read("settings"))
if case["connection"] is not None:
    result = connection.solve(case["connection"])
    print(result["status"], result["failed"], result["pending"])
~~~

返回 0 表示说明或限定记录检查完成，1 表示检查失败，2 表示输入、依赖或复算错误，3 表示工程仍未验证。变更后应从设计重新生成相关几何、工况和引用，不能只替换摘要。材料、疲劳、实际配合、制造与安全均未放行。
