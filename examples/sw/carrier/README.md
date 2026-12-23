# 双轴承座参数化参考图

用 Python 3.12 标准库从一份尺寸表生成俯视图、A–A 剖视图、孔位清单、分层二维几何和体积核算。可在未安装 CAD 的电脑上运行。材料、配合、尺寸公差、形位公差及表面要求均未指定，**禁止据此加工**。

样例输入对应 [ExampleModels.cs 的 Carrier](../../../native/swexamples/ExampleModels.cs) 名义几何。两种输出相互独立。原生样例采用固定尺寸，本机原生工程图使用第一角投影。这里的独立 SVG 使用**第三角投影**，将俯视图置于剖视图上方。修改 JSON 只影响离线产物，不会调用 SOLIDWORKS、写入原生模型或更新其工程图。

## 运行

在源码根目录执行，输出目录须全新且父目录已存在。

~~~powershell
python -B examples/sw/carrier/carrier.py examples/sw/carrier/carrier.json carrier-output
python -B examples/sw/carrier/selftest.py
~~~

返回 `REFERENCE_ONLY` 后，用浏览器打开 `carrier-output/carrier.svg`。另存一份 [carrier.json](carrier.json) 修改尺寸，再传入不同的输入路径和新输出目录即可重算。举例来说，将 `width` 改为 160，`bearing_pitch` 改为 60，`mount_pitch_x` 改为 132，两个轴孔中心即移至 (±30, 0)，安装孔中心移至 (±66, ±34)。

| 输出 | 用途 |
| --- | --- |
| `carrier.svg` | A3 横向，尺寸单位 mm，剖面穿过两轴中心。图形按纸面空间自动缩放，标注数值为准，极端长宽比和微小特征请核对孔位表。 |
| `carrier.dxf` | R12 ASCII 模型空间的真实尺寸俯视轮廓。导入时指定 1 单位 = 1 mm。PROFILE 为闭合八边形，PAD 为凸台外圆，BORE、MOUNT、RELIEF 分别为轴孔、安装孔和减重孔。仅含几何，不含标注、刀路和高度。 |
| `holes.csv` | B1–B2 轴孔、M1–M4 安装孔、R1–R2 减重孔。逐孔给出中心、直径和贯通深度。轴孔深度包含凸台。 |
| `summary.json` | 名义参数、外形顶点、通孔明细、最小净距及其位置、分项体积和理论总体积。 |

## 尺寸与限制

俯视图以底板中心为原点，X 向右、Y 向上。所有参数必填，均为 0.001 至 10000 mm 的 JSON 数值，最多三位小数。孔距采用两中心之间的**全距**。孔中心和半径可落在 0.0005 mm 格点上。

| 字段 | 默认值 | 含义 |
| --- | --- | --- |
| `width`、`height`、`thickness` | 130、90、8 | X 向长度、Y 向宽度、板厚 |
| `chamfer` | 8 | 四角等长 45° 倒角，取直角边长 |
| `pad_diameter`、`pad_rise` | 24、4 | 两个同心凸台的外径和高出板面的高度 |
| `bore_diameter`、`bearing_pitch` | 10、48 | 两轴孔直径与 X 向中心距，Y 为零 |
| `mount_diameter`、`mount_pitch_x`、`mount_pitch_y` | 6、108、68 | 四安装孔直径及 X、Y 向中心距 |
| `relief_diameter`、`relief_pitch` | 16、44 | 两个减重孔直径与 Y 向中心距，X 为零 |
| `min_web` | 2 | 本例选择的最小净距，实际设计需重新确定 |

程序分别检查凸台环壁厚度、圆到直边及 45° 斜边的垂直距离、任意两处圆形特征之间的净距。轴孔按整个凸台外圆占地计算，净距恰好等于要求时允许通过。该检查仅覆盖平面投影与壁厚，无法判断螺栓装配空间、刀具可达性、载荷强度或轴承配合。错误输入在创建输出目录前拒绝，已有目录不会覆盖。

默认体积为底板扣四角后加两个凸台，再扣除 8 个通孔，即 92576 − 760π ≈ **90188.389583 mm³**。最小净距在安装孔与斜边之间，为 14/√2 − 3 ≈ **6.899495 mm**。
