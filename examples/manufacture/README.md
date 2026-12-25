# 底板与双横板焊件 · Plate and twin-rib drawings

[轴承座配合、工艺和拆装空间 / Bearing seat fits, machining and access](fit.md)

[焊件](welded.json)有三件、两行 BOM、四条焊缝。先打开 `assembly.svg` 找气泡 2，再打开 `rib.svg` 核对横板规格和每套两件的数量。独立[底板](plate.json)只有一张 `base.svg`，焊缝表只含表头。

The [weldment](welded.json) has three components, two BOM rows and four weld runs. Start with balloon 2 in `assembly.svg`. Open `rib.svg` to check the dimensions and quantity of two per set. The [standalone plate](plate.json) has one drawing, `base.svg`, and a weld table with only a header.

## 出图与复验 · Build and verify

在仓库根目录用 Python 3.12 标准库运行。每次生成选择一个新目录。两种输入都支持把文件名换成 `-` 从标准输入读取 JSON，最多 65536 字节。

Run from the source root with Python 3.12. Choose a new directory for each build. Both design and measurement JSON inputs may be read from stdin using `-`. Each input can contain up to 65536 bytes.

~~~sh
python -B -m mechrunbook manufacture tools
python -B -m mechrunbook manufacture build examples/manufacture/welded.json --out twin
python -B -m mechrunbook manufacture verify twin
python -B -m mechrunbook manufacture build examples/manufacture/plate.json --out plain
python -B -m mechrunbook manufacture verify plain
~~~

`input.json` 记录规范化后的输入。`results.json` 将图号、零件实例、焊缝和检查项关联起来。`bom.csv` 给出每套成品零件的尺寸与数量，`welds.csv` 列出各焊缝的根部坐标、侧别、焊脚和长度，`inspection.csv` 给出成品检验限值。SVG 为 A3 第三角法示意图，按标注读数，禁止量图。CSV 使用 UTF-8 BOM，导入时将图号、版次与材料列设为文本。

`input.json` contains the normalized design. `results.json` links drawing numbers to instances, weld runs and inspection criteria. `bom.csv` lists finished dimensions and quantities per set. `welds.csv` lists each root position, side, leg and run length. `inspection.csv` contains finished-part limits. The A3 SVG sheets use schematic third-angle views. Read the written dimensions. When importing the UTF-8 CSV files, keep part codes, revisions and materials as text.

`verify` 从目录内输入重新计算，逐字节比对图纸、表格、JSON 和 `manifest.json`。要识别整包替换，须另外保留并核对初次生成时返回的 `manifest_sha256`。工艺或几何修改后请另升版次，生成新目录并重新检验。

`verify` regenerates every sheet, table, JSON file and `manifest.json` from the enclosed input and compares the bytes. Retain the original `manifest_sha256` separately to detect substitution of an entire package. When changing a design, update its revision, generate a fresh folder and check again.

## 图样与单位 · Dimensions and units

| 输入 / Field | 约定 / Meaning | 范围 / Range |
| --- | --- | --- |
| `schema` | 整数 / integer | 1 |
| `drawing` | 图号前缀，首字母大写 / family beginning with A–Z | `[A-Z][A-Z0-9-]{0,11}` |
| `revision` | 共用版次 / shared revision | `[A-Z0-9]{1,3}` |
| `material` | 共用材料代号 / material label for all parts | `[A-Z][A-Z0-9.-]{0,11}` |
| `length_mm`, `width_mm`, `thickness_mm` | 底板 X、Y、Z / base extents | 30–3000, 5–1000, 1–200 mm |
| `lower_mm`, `upper_mm` | 成品长度下、上偏差，公差带宽度须大于零 / lower and upper deviations with positive span | −5…0, 0…5 mm |
| `ra_um` | 成品底面最大 Ra / maximum underside Ra | 0.05–50 µm |
| `ribs` | 单板取 `null`，焊件提供下列四项 / null for one plate, otherwise all four fields below | — |
| `ribs.offset_mm` | 各中心面距相邻端面 / center offset from the nearer end | 1–1500 mm |
| `ribs.thickness_mm`, `ribs.height_mm` | 横板沿 X 的厚度、沿 Z 的高度 / rib thickness X, height Z | 2–100, 5–500 mm |
| `ribs.leg_mm` | 连续等腿角焊缝的焊脚尺寸 / equal leg of continuous fillets | 1–20 mm |

尺寸及 Ra 最多三位小数。输入字段须与示例一致。坐标原点为底板最小 X、Y、Z 角，实例位置取各自最小角。图号后缀 `-00` 表示装配，`-01` 表示底板，`-02` 表示横板。示例的底板成品长度为 239.9 至 240.2 mm，含两端，底面 Z=0 的 Ra 上限为 1.6 µm。两块横板沿 Y 与底板齐平，中心面在 X=50 和 190 mm。四道焊缝在 Z=12 mm，沿 Y 从 0 延伸到 80 mm，根部 X 依次为 46、54、186、194 mm。横板两侧各有一道焊脚为 4 mm 的角焊缝，总长 320 mm。

Use up to three decimal places for design dimensions and Ra. Match the example fields exactly. The origin is the minimum X, Y, Z corner of the base. Each instance position identifies its minimum corner. Suffixes `-00`, `-01` and `-02` identify assembly, base and rib respectively. In this example the finished length is 239.9–240.2 mm inclusive. The underside at Z=0 has a maximum Ra of 1.6 µm. Both ribs span the full width and sit at X center planes 50 and 190 mm. Four fillet roots at Z=12 mm run from Y=0 to 80 mm at X=46, 54, 186 and 194 mm. There is one 4 mm leg fillet on each side of each rib, totaling 320 mm of weld.

设半占宽 `p = rib thickness / 2 + leg`。当底板为最短允许长度时，焊趾仍须与端面和相邻焊趾有正间隙。因此 `offset > p` 且 `2 × (offset + p) < length + lower`。焊脚不得超过底板厚、横板厚或横板高。该几何筛查假设端距固定、横板为公称尺寸，未作完整公差累积分析。

With half-footprint `p = rib thickness / 2 + leg`, the weld toes must clear each other and both ends at minimum length. Require `offset > p` and `2 × (offset + p) < length + lower`. The leg cannot exceed either plate thickness or the rib height. This geometric screen holds end offsets and rib sizes fixed. A full tolerance stack remains open.

## 检查读数 · Check readings

下例生成两组模拟读数并绑定同一份图样。首组恰好达到长度和 Ra 上限，第二组的长度超出 0.001 mm。请在前述 `twin` 的上级目录执行 Python 代码，把读数文件放在图样目录外。

Run this Python example alongside `twin`. It binds two synthetic samples to the same drawing set. The first lies exactly at both upper limits. The second exceeds the length limit by 0.001 mm. Keep the reading files outside the drawing folder.

~~~python
import json
from hashlib import sha256
from pathlib import Path

digest = sha256(Path("twin/manifest.json").read_bytes()).hexdigest()
for name, length in [("edge", 240.2), ("long", 240.201)]:
    sample = dict(schema=1, manifest_sha256=digest, length_mm=length, ra_um=1.6)
    Path(name + ".json").write_text(json.dumps(sample), encoding="utf-8")
~~~

~~~sh
python -B -m mechrunbook manufacture inspect twin edge.json
python -B -m mechrunbook manufacture inspect twin long.json
~~~

`inspect` 先复验整包，再检查成品长度和底面 Ra 两个读数。单位分别为 mm、µm，读数大于零且不超过 1000000，最多六位小数。两项均在范围内返回 `PASS/0`，越界返回 `FAIL/1`。输入无效、读数引用不同版本的图样或包复验失败返回 `ERROR/2`。`verified` 仅指文件复验通过。

`inspect` first replays the package, then tests final length in mm and underside Ra in µm. Each reading must be positive, at most 1000000 and have at most six decimal places. Both readings in range give `PASS/0`. A reading beyond its limit gives `FAIL/1`. Invalid data, a mismatched drawing digest or a failed replay give `ERROR/2`. The `verified` flag covers file replay alone.

## 接口与边界 · API and scope

~~~python
import json
from pathlib import Path
from mechrunbook.manufacture import build, export, verify

spec = json.loads(Path("examples/manufacture/welded.json").read_bytes())
assert verify("twin") == build(spec)
revised = dict(spec, revision="B", width_mm=90)
assert build(revised)["weld_total_mm"] == 360
files = export(revised)  # dict[str, bytes]
~~~

本工具离线生成评审图和表格，无需 CAD。示例材料与工艺数值属于演示假设。BOM 不含毛坯余量、焊材及损耗。焊接工艺评定、强度与变形、未注公差、表面测量方法及不确定度均需另行确定。结果不能作为标准符合性证明、实测记录或投产放行依据。

This offline generator produces drawings and tables for review. It uses illustrative material and process data. Stock allowances, filler and waste are outside the BOM. Welding qualification, strength, distortion, general tolerances, surface measurement procedures and uncertainty require separate review. The output provides no standards certification, physical measurements or production release.
