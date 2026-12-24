# 零件审查图 · Part review sheet

将一个[参数实体](../../docs/solid.md)的**完整输入**放入 [part.json](part.json) 的 `solid` 字段。用同一输入制作 STEP 和审查图，核对两包中的输入、版次与三向尺寸。改图时另建目录。使用 Python 3.12 和上述实体指南中的可选 OCP 8 环境，命令从项目根目录运行。

~~~sh
python -B -m mechrunbook drawing tools
python -B -m mechrunbook drawing render examples/drawing/part.json --out sheet
python -B -m mechrunbook drawing verify sheet
~~~

打开 `sheet/drawing.svg`。示例耳板外形为 100 × 52 × 14 mm。两个内圆柱面的轴线平行 Z 轴，中心的 X、Y 坐标分别为 (20, 20) 与 (80, 20) mm，直径为 8 和 16 mm。将 `pitch` 从 60 改到 80 后，长度应为 120 mm，大孔中心移至 (100, 20) mm。若改变坐标基准，需重新解释坐标值。

- 必填 `schema` 为 1。图号 `number` 和版次 `revision` 允许英文字母、数字和 `_./-`，分别最多 20 和 8 位。标题 `title` 和可选 `notes` 的每一行最多 46 列，宽字符占两列。最多五行注记，内容由设计者提供，程序不验证公差、选材或工艺声明。
- A3 横幅，第三角投影。正视沿 Y 正向观察，俯视沿 Z 负向，右视沿 X 负向。三张正投影视图共用自动比例，实线为可见边，虚线为隐蔽边。轴测图单独定比例，仅显示可见边。曲线经消隐后离散成折线。用标注值复核，勿量取屏幕或纸面长度。
- 标注的 X、Y、Z 总尺寸取自最终实体的包围盒。表中 INT、EXT 为内外圆柱面，星号表示角度跨度不足一圈。中心坐标按 XYZ 顺序略去轴向。斜向轴线见 JSON。上表最多列八面，`result.json` 保留全部识别出的解析圆柱面和轴线参数范围。分割面、圆角或侧槽也可能形成圆柱面，轴向范围不能证明钻孔深度或贯穿性。
- 生成时另存 `input.json`、`result.json` 和 `manifest.json`。保留独立的 `manifest_sha256`，可在核验命令末尾加 `--expect-sha256 HEX`，将 HEX 换成该摘要。复核在同一版本与内核环境重建实体并逐字节比对四件。跨内核差异可能导致复核失败。退出码 0 表示命令完成，2 表示输入、依赖或复验错误。仅供设计审查，不构成制造或安全放行。

## English

Use Python 3.12 with the optional OCP 8 environment in the [solid guide](../../docs/solid.md). Run the commands above from the source root. Put the same complete recipe used for STEP generation into `solid`. Compare the two saved recipes, revisions and dimensions. Each run needs a fresh folder. The API takes a dictionary and an output path.

~~~python
import json
from pathlib import Path
from mechrunbook import drawing

request = json.loads(Path("examples/drawing/part.json").read_bytes())
request["solid"]["parameters"]["pitch"] = 80
request["revision"] = "B"
job = drawing.render(request, "sheet-b")
drawing.verify("sheet-b", expect_sha256=job["manifest_sha256"])
~~~

The original lug measures 100 × 52 × 14 mm. Its two internal cylinders have diameters of 8 and 16 mm and centers at (20, 20) and (80, 20) in the XY plane. Revision B above increases the length to 120 mm and moves the second center to (100, 20). Use the model origin for these coordinates.

Use schema 1. The drawing number and revision accept ASCII letters, digits and `_./-` up to 20 and 8 characters respectively. The title and each of up to five optional note lines can use 46 columns, counting wide characters twice. Supplied notes remain unverified.

The landscape A3 SVG uses third-angle views from −Y, +Z and +X at a common automatic scale, plus a separately scaled visible isometric view. Hidden edges are dashed. Curves are sampled after hidden line removal. Read dimensions from the solid bounds. Do not scale the print. The face table shows up to eight analytic internal or external cylinders, with partial angular spans marked by an asterisk. Coordinates follow XYZ excluding the axial direction. Use `result.json` for the full list and oblique axes. Face splits and blends affect counts. Axial parameter limits cannot establish depth or through holes.

Retain the reported manifest digest independently and add `--expect-sha256 HEX` to verify the pin. Verification rebuilds the sheet and checks the exact bytes of the input, measurements, SVG and manifest. Use matching application and kernel versions. Exit 0 reports completed execution and exit 2 indicates an input, dependency or replay error. No manufacturing, tolerance or safety approval is implied.
