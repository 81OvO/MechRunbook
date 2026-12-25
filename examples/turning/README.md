# 阶梯轴和通孔套审图 / Turned parts for design review

[轴套示例 / Example pair](pair.json) uses hypothetical process and measurement capabilities. 示例中的材料状态、工艺能力和量具分辨率均为演示假设，尚未经工厂确认。

```sh
python -B -m mechrunbook turning tools
python -B -m mechrunbook turning build examples/turning/pair.json --out turned
python -B -m mechrunbook turning verify turned --expect-sha256 HASH
```

将 HASH 换成首次构建后独立保管的 `manifest_sha256`。Python 3.12 构建与复验需 [OCP](../../docs/solid.md)。命令行输入可换为 `-` 读取标准输入。每次修订都改版次，在新目录重新构建。Use the original, independently retained SHA-256 digest in place of HASH. Build and verify require Python 3.12 and OCP. Supply `-` for stdin. Revise the editable inputs and build each new revision in a fresh directory.

```python
import json
from pathlib import Path
from mechrunbook import turning

request = json.loads(Path("examples/turning/pair.json").read_bytes())
study = turning.review(request)  # no OCP needed
assert study["fits"]["FIT"]["max_mm"] == 0.041
made = turning.build(request, "turned-api")
checked = turning.verify("turned-api", expect_sha256=made["manifest_sha256"])
assert checked["verified"] and checked["screening_status"] == "PASS"
```

## 示例手算与复核

* 套孔 20.005 至 20.021 mm，轴颈 19.980 至 19.993 mm。最小直径间隙为 20.005 − 19.993 = 0.012 mm，最大间隙为 20.021 − 19.980 = 0.041 mm。两件的基本尺寸都是 20，故公称差为零。判据使用极限尺寸，公称差仅供参考。
* 两件共用左侧贴合面时，轴端伸出量为 `AX.L2 − BU.L1 − BU.L2`。最小值 41.970 − 36.020 − 5.870 = 0.080 mm，最大值 42.030 − 35.980 − 5.830 = 0.220 mm，恰好达到两个边界。将 `BU.L1.upper_mm` 加到 0.021，最小值降至 0.079，`chains.END` 失败。将 `AX.D2.upper_mm` 改为 0.009，最差间隙为 −0.004，`fits.FIT` 失败。
* `build` 保存每件的 STEP、A3 第三角法 SVG 与毫米制 1:1 DXF。SVG 标注控制审图，括号内总长只供参考。DXF 的 MERIDIAN 层是沿 +X 旋转的闭合半剖轮廓，可用于重新建模。另存 `input.json`、逐项核算与几何复核 `result.json`、检验计划 `inspection.csv` 和 `manifest.json`。检验状态为 NOT_MEASURED，不能据此填写实测值。
* 退出 0 表示工具目录或筛查通过，1 表示已保留失败设计，2 表示输入、几何或证据错误。复验失败方案时，`verified=true` 表示交付物可重现，仍以 FAIL 和退出 1 报告设计问题。不得用重新计算的摘要替换原始凭据。

## 输入和适用边界

以示例为完整字段模板。顶层 `schema=1`，1 到 16 件，`fits` 与 `chains` 可为空列表。图号最多 12 个英数字、下划线或连字符，以字母开头。版次最多 4 个英数字。标题、材料、材料状态和工艺使用可打印 ASCII，分别最多 28、20、32、48 字符。`basis` 记录能力来源或假设。

1. 每件按 +X 顺序给 1 至 4 个 `segments`。段号和尺寸名最多 6 个字母、数字、下划线，以字母开头。`length`、`od`、`id_mm` 引用 `dimensions`，实心件全部 `id_mm=null`。相邻段共用一个连续圆柱时必须引用同名直径。每个分段界限至少有一处真实台阶。各段长度独立，跨度从上一端面或台阶平面量至本段右侧平面。
2. `nominal_mm` 为基本尺寸，`lower_mm`、`upper_mm` 为带符号的偏差，最多三位小数。每项 `ra_um` 为粗糙度上限。长度项的 Ra 管该段右侧平面，包括同一位置的内外台肩，`left_ra_um` 管左端面。`chamfer` 引用统一的轴向倒角尺寸，外圆两端和通孔两端均按相对轴线 45° 加减 `angle_tol_deg`。A 为 `datum_axis` 圆柱轴线，B 为 `datum_face` 指定的 left 或 right 端面。B 相对 A 的垂直度、另一端相对 B 的平行度、其余圆柱分别相对 A 的全跳动均给毫米上限。仅一个圆柱时 `runout_mm=null`。
3. 配合按同公称直径、不同件的孔减轴计算。尺寸链中每一项只引用一次独立段长，符号为整数 1 或 −1，负项交换两端再取负。判定包含上下界。签发前须复核装配接触面、实际受力与温度、形位和基准传递对功能间隙的影响。
4. `capability` 以最小壁厚、相邻段有效搭接、端面和台肩剩余宽度、圆柱有效长度、最小可加工公差带宽、可达 Ra 和形位下限筛查。倒角按最大轴向尺寸乘最大角正切估计径向切除。内孔刀杆与量具分别从两端尝试，要求至少一端能伸到该圆柱全深，通道能容纳杆径和双侧余量，且前方孔径下限能通过目标孔径上限。外圆径向进给，夹在两侧高台肩之间时还检查径向伸达与槽宽。分辨率要求不大于公差带宽、单向上限或 Ra 上限的十分之一，属于这里采用的规划假设。
5. STEP 按基本尺寸建模，逐面复核圆柱、锥面和端面，比较边界、质心、交集体积及母线积分体积。再读取图中文字、尺寸、基准、剖面、端视半径和 DXF 母线核对。必须另做人眼审图，核查字体、标注遮挡和印刷比例。方肩根部圆角或退刀槽、去毛刺、夹具与刀柄干涉、测量不确定度、粗糙度取样长度及现场能力均待复核。仅供审图，未经制造或安全放行。

## Worked checks and scope

The 20.005 to 20.021 mm bore and 19.980 to 19.993 mm journal leave 0.012 to 0.041 mm diametral clearance. Both basic diameters are 20 mm. The zero basic difference is informational. The acceptance check uses the two clearance extremes. With the sleeve seated on the shoulder, the shaft projects by `AX.L2 − BU.L1 − BU.L2`. Limits are 41.970 − 36.020 − 5.870 = 0.080 mm and 42.030 − 35.980 − 5.830 = 0.220 mm. Raising `BU.L1.upper_mm` to 0.021 fails the lower limit by 0.001 mm. Setting `AX.D2.upper_mm` to 0.009 gives a worst clearance of −0.004 mm.

* Use schema 1, one to sixteen parts, and explicit lists of fits and chains. Either list may be empty. Use unique part IDs of up to twelve letters, digits, hyphens or underscores starting with a letter and alphanumeric revisions of up to four characters. Use printable ASCII for title, material, condition and process, with respective limits of 28, 20, 32 and 48 characters. Record the source or assumption in `basis`.
* Define one to four segments in +X order. Each segment names an independent length, OD and bore dimension. Use null for all bores on a solid. Segment and dimension IDs begin with a letter and have up to six letters, digits or underscores. Reuse the same diameter reference for continuous adjacent cylinders. Each station must have a physical shoulder. Dimension deviations are signed and use up to three decimals in mm. A length's Ra limit applies to its right-hand plane or coplanar shoulders. The left end has its own limit. All end chamfers share an axial leg, Ra limit and angular tolerance about 45° to the axis.
* Datum A uses a named cylinder axis. Datum B is the left or right end plane. Specify perpendicularity of B to A, parallelism of the opposite end to B, and separate total runout of every other cylinder relative to A. Set runout to null if A is the only cylinder. Fits subtract the shaft from the hole at equal basic sizes on distinct parts. Each chain uses distinct length references with integer signs +1 or −1. Negating a band exchanges its limits. All acceptance windows are inclusive.
* Check the minimum wall, shoulder overlap, remaining lands, tolerance width, achievable Ra and geometric controls using the declared capabilities. Maximum radial chamfer cut uses the largest axial leg and angle. For each straight boring tool or gauge, at least one end must offer full reach, diameter plus two radial margins and no smaller upstream bore at the specified extremes. A recessed OD also needs radial reach and enough slot width. Planning assumes a minimum 10 to 1 ratio of tolerance span or upper limit to measurement resolution.
* The STEP uses basic dimensions. Check each plane, cone and cylinder, envelope, centroid, intersection and integrated volume. The A3 third-angle SVG controls review. Check the numeric labels, datums, section and end radii against the design and the closed MERIDIAN on the 1:1 mm DXF. Verify the visual layout separately. Review `input.json`, `result.json`, `inspection.csv` and `manifest.json`. All planned inspections remain NOT_MEASURED.
* Exit 0 covers tools or successful screening. Exit 1 retains failed designs. Exit 2 reports an input, geometry or evidence error. A failed design can replay successfully with `verified=true` and still exit 1. Review actual contact, thermal and form effects, datum realization, root relief, deburring, holder and fixture interference, inspection uncertainty, surface sampling length and shop capability before use. No manufacturing or safety release.
