# 传动件与装配基准 / Drive components and assembly datums

用 Python 3.12 从项目根运行。查询尺寸和命令只需标准库。构建与复算需要 [OCP 8](../../docs/solid.md)。所有例子都是合成的名义设计，未引用供应商目录，也未接入原生 CAD。

Use Python 3.12 from the package root. Discovery and dimension queries need only the standard library. Geometry and replay need [OCP 8](../../docs/solid.md). The examples use synthetic nominal dimensions. No command starts a CAD application.

~~~sh
python -B -m mechrunbook driveparts tools
python -B -m mechrunbook driveparts describe examples/driveparts/shaft.json --detail compact
python -B -m mechrunbook driveparts build examples/driveparts/pinion.json --out wheel-B
python -B -m mechrunbook driveparts verify wheel-B --expect-sha256 MANIFEST_SHA256
python -B -m mechrunbook driveparts build examples/driveparts/left.json --out mate
python -B -m mechrunbook driveparts build examples/driveparts/thin.json --out wheel-A
python -B -m mechrunbook driveparts build examples/driveparts/broken.json --out invalid
~~~

每次给新目录，独立保存 build 返回的 `manifest_sha256`，用它替换上面的 MANIFEST_SHA256。复算从 input.json 重建，核对 part.step、result.json、manifest.json、原始输入和目录清单。保留同一版程序和 OCP。verify 的 `verified=true` 说明交付包可重建，原来的 FAIL 仍然有效。

Use a fresh directory for each build. Retain the returned `manifest_sha256` independently and substitute it for MANIFEST_SHA256. Replay with the same software and kernel versions. The verifier reconstructs from input.json, compares every file including the STEP bytes and rejects an unexpected inventory. It preserves the original screening status. An independently retained digest is essential when checking provenance.

## 改版 / Change study

| 输入 / Input | 尺寸与判定 / Dimensions and outcome |
| --- | --- |
| [thin.json](thin.json) | A 版轴孔 34 mm。键槽外角至根圆的径向余量约 2.71 mm，低于指定的 4 mm。可计算的失败保留 STEP。Revision A fails the requested minimum rim screen, exit 1. |
| [pinion.json](pinion.json) | B 版轴孔 30 mm。其余要求不变，余量约 4.68 mm，限定检查通过，退出 0。Revision B keeps the same criterion and changes the bore. |
| [broken.json](broken.json) | 轴孔 40 mm，键槽穿根，拒绝建模，退出 2。The keyway breaches the tooth root. No output is written. |
| [left.json](left.json) | 48 齿左旋，与 24 齿右旋小轮的法向模数、法向压力角、螺旋角绝对值和侧隙约定相同。The left-hand specimen shares the mating tooth system. Pair placement and contact need separate checks. |

`build` 输入含整数 `schema=1`、`revision`、`detail` 与 `spec`。可选 `minimum_rim_mm` 只用于齿轮，`maximum_axial_mm` 用于总长，螺栓计入头高。两项均核名义值。describe 接收独立部件参数，如 [shaft.json](shaft.json)。所有直线尺寸用 mm。角度字段以 deg 或 rad 为后缀。

A build request has integer `schema=1`, a revision token, a detail level and one part spec. Optional `minimum_rim_mm` checks the gear root radius less the bore radius or outer keyway corner radius. Optional `maximum_axial_mm` checks total length including any bolt head. Use `describe` with the bare part spec. Lengths are in mm and angular fields identify degrees or radians.

~~~python
from pathlib import Path
import json
from mechrunbook import driveparts

shaft = json.loads(Path("examples/driveparts/shaft.json").read_bytes())
info = driveparts.describe(shaft, detail="compact")
print(info["datums"]["journals"], info["datums"]["keyways"])
part = driveparts.shape(shaft, detail="detailed")
req = dict(schema=1, revision="S1", detail="detailed", spec=shaft)
report = driveparts.build(req, out="shaft-S1")
proof = driveparts.verify("shaft-S1", expect_sha256=report["manifest_sha256"])
assert proof["verified"] and proof["status"] == "PASS"
~~~

## 部件与坐标 / Parts and coordinates

局部右手系，轴向 +Z，轴向原点是第一端面，角度从 +X 向 +Y 递增，键槽开向 +Y。轴上平键的底面放在槽底 `floor_y_mm`，长度起点放在槽的 `z_mm[0]`。齿轮的键槽与齿相互相独立。装入示例轴时将 B 版齿轮移至 z=16，6×6×22 的键移至 y=11.5、z=18，顶部留 0.3 mm 名义间隙。需另核侧隙、公差和安装顺序。

The local frame is right-handed. Axial dimensions start at z=0 along +Z, except for the bolt head at negative Z. Angles increase from +X toward +Y. Both keyways face +Y regardless of tooth phase. The example shaft seats wheel B at z=16. A 6×6×22 key with its bottom at y=11.5 and start at z=18 leaves nominal top clearance of 0.3 mm. Fits and installation sequence require separate review.

| kind | 规格字段 / Spec fields | 形体与基准 / Geometry and datum |
| --- | --- | --- |
| gear | See [pinion.json](pinion.json) | 紧凑档为分度圆柱，详细档为渐开线齿。Bore and optional through keyway in both levels. |
| shaft | `segments` of `diameter_mm, length_mm`, optional `keyways` of `z_mm, length_mm, width_mm, depth_mm` | 1 至 64 段、最多 32 个槽，每槽位于单段。Absolute slot start. Depth from journal OD toward the axis. |
| key | `width_mm, height_mm, length_mm` | 平键底面 y=0，X 对称。Square ends. |
| bearing | `bore_mm, outer_mm, width_mm` | 精简环或两滚道与滚珠的组合。Detailed compound has two grooved rings and separate balls with clearance. No cage. |
| seal | `bore_mm, outer_mm, width_mm` | 精简环或唇形截面。Nominal lip without deformation or leakage prediction. |
| washer, shim | `bore_mm, outer_mm, width_mm` | 两档均为实际环体。Full annulus at both levels. |
| bolt | `diameter_mm, length_mm, across_flats_mm, head_height_mm` | 杆从 z=0 起，头在负向。Seat at z=0. Detailed hex head and chamfered end. |
| nut | `bore_mm, across_flats_mm, width_mm` | 详细六角形。Compact nuts and bolt heads use the circumscribed cylinder. Threads are omitted. |
| support | `bore_mm, width_mm, span_mm, height_mm, pitch_mm, hole_mm` | 以轴心为截面中心，宽沿 Z、跨距沿 X、高沿 Y。Mounting holes along Y at x=±pitch/2, z=width/2. |

轴、键、支承、垫圈和调整片两档保留相同安装形体。其余件的 compact 档用于布置，缩减的几何会改变质量或间隙。轴承球径、滚道和密封截面由包络尺寸按示例比例生成。没有材质、等级、寿命、采购、制造或安全认证。

Shafts, keys, supports, washers and shims preserve their full mounting geometry at both levels. Other compact models are layout representations whose volumes and clearances can differ from the detailed parts. Bearing internals and seal sections follow illustrative geometric proportions. No material, grade, lifetime, procurement, manufacturing or safety qualification is implied.

## 齿形与回读 / Tooth form and exchange checks

未变位全齿高外圆柱齿轮。齿数 12 至 160，法向模数 0.2 至 20 mm，法向压力角 14 至 30°，默认 20°。齿宽 0.1 至 1000 mm，齿宽上总扭角至多 90°。`helix_deg` 在 0.001 至 40° 时用 `right` 或 `left`，零度用 `spur`。右旋沿 +Z 正扭。`phase_deg` 是齿宽中面第一齿中心角，默认 0°。当量齿数低于 2/sin²(法向压力角)、齿顶过薄或根部齿槽闭合均拒绝。无孔时 `bore_mm=0`，可选 `keyway` 由宽度和孔顶向外深度给出。

For an unshifted full-depth external gear, let z be tooth count, m the normal module and β the helix magnitude. Pitch diameter d=mz/cos β. Tip diameter is d+2m and root diameter is d−2.5m. The transverse pressure angle satisfies tan αt=tan αn/cos β. The signed twist across width b is ±2b tan β/d radians. The first tooth is centered at `phase_deg` in the midplane. A positive turn along +Z is right-handed. A spur gear uses `helix_deg=0` and `hand="spur"`. The undercut screen uses z/cos³ β. Supply 12–160 teeth, 0.2–20 mm normal module, 14–30° normal pressure (default 20°), 0.1–1000 mm width and up to 90° total twist. Nonzero helix is 0.001–40°. Use zero bore for solid stock.

`backlash_mm` 是同约定齿轮副在分度圆处的总横向侧隙，默认 0.04 mm，每件齿厚减去其一半。详细档按渐开线滚动参数与轴向连续转角构造双向 Bézier 曲面，齿根需要时用直径向过渡，未生成滚刀圆角、修缘或鼓形。读回后检查两侧全部齿面的分度圆交点、每面 25 个采样点和端面间扭转。采样误差不代表加工精度或连续啮合验证。

`backlash_mm` defaults to 0.04 mm. Enter the pair's total transverse backlash on each gear. Each tooth gives up half that amount at the pitch circle. Detailed geometry uses tensor-product Bézier approximations of the involute and axial rotation. A short radial transition avoids the singular tangent near the base circle. There is no generated cutter fillet, profile shift, relief or crowning. STEP checks include topology, volume, centroid, bounds, cylindrical and slot datums, every pitch crossing, 25 samples per flank and signed face twist. Sampling does not certify machining precision or meshing across a full cycle.

退出码 0 表示已完成所列计算，1 是设计筛查失败，2 是输入、依赖或证据错误，3 供待核状态使用。Exit 0 covers the stated computation, 1 a failed screen, 2 invalid input, dependency or evidence, and 3 a pending check. Native execution, manufacturing and safety remain unverified.
