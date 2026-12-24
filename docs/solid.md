# 自由实体建模 / Parametric solids

用[示例](../examples/solid/profile.json)组合带圆弧的筋板、边缘圆角、旋转凸台、贯通孔和横向盲槽。输入只描述几何。设计者选择尺寸、材料、加工基准和检验要求。结果供几何评审，不能据此放行制造。

The [example](../examples/solid/profile.json) combines an arc-ended web, an edge round, a turned boss, a through bore and a blind side recess. The designer chooses dimensions, material, datums and acceptance criteria. A successful build is a geometry check only.

## 运行与修改 / Build and revise

Python 3.12+，构建和复查使用可选的 Open CASCADE 绑定。测试环境为 `cadquery-ocp-novtk==8.0.1.1.0`。在配置好依赖的可信环境中，从源码根目录运行以下命令。使用隔离 PowerShell 启动器时，另将会话变量 `MECHRUNBOOK_OCP` 设为包含 `OCP` 子目录的可信绝对路径。

Use Python 3.12+ in a trusted environment with the optional Open CASCADE bindings for build and verify. Tested with `cadquery-ocp-novtk==8.0.1.1.0`. Run from the source root. For the isolated PowerShell launcher, set the session variable `MECHRUNBOOK_OCP` to the absolute, trusted parent directory of `OCP`.

```sh
python -B -m mechrunbook solid tools
python -B -m mechrunbook solid build examples/solid/profile.json --out part-A
python -B -m mechrunbook solid verify part-A
```

```python
from pathlib import Path
import json
from mechrunbook.solid import shape, build, verify

recipe = json.loads(Path("examples/solid/profile.json").read_bytes())
recipe["parameters"]["bore"] = 8
body = shape(recipe)  # OCCT TopoDS_Solid
revision = build(recipe, "part-B")
check = verify("part-B", expect_sha256=revision["manifest_sha256"])
print(check["volume_mm3"], check["readback"]["intersection_mm3"])
```

孔径从 6 增至 8 mm，贯穿长度 20 mm。理论去除体积增加 140π mm³。示例原实体约 13184.60736 mm³，修改后约 12744.78438 mm³。保留旧目录，修改配方另建新目录。复查时可用独立留存的清单摘要 `--expect-sha256 HEX` 锁定交付版本。

Increasing the diameter from 6 to 8 mm removes another 140π mm³ over 20 mm. Expect about 13184.60736 mm³ initially and 12744.78438 mm³ after revision. Keep each build in a new directory. Pin a delivery with an independently retained `--expect-sha256 HEX`.

## 配方 / Recipe

`schema` 取整数 1，`parameters` 是可选数值表，`features` 为有序特征数组，`result` 指定唯一结果。每项有唯一 `id` 和 `op`。只能引用前序特征，所有特征必须参与结果。标识符以英文字母开头，后续可用英文字母、数字和下划线，全长至多 64 个字符。参数不可闲置或占用函数名和 `pi`。长度单位 mm，旋转角单位度。数值可写成算式，如 `"thickness + 2"` 和 `"r*cos(radians(30))"`，沿用受限算术，三角函数以弧度计。位置、方向、尺寸均可参数化。

Use integer `schema` 1, optional numeric `parameters`, ordered `features` and one `result` ID. Each feature has a unique `id` and an `op`. Reference only earlier features and use every feature in the result. Names start with an ASCII letter followed by ASCII letters, digits or underscores, up to 64 characters total. Use every parameter and avoid reserved function names and `pi`. Dimensions are in mm and rotation angles in degrees. Scalar expressions such as `"thickness + 2"` and `"r*cos(radians(30))"` use restricted arithmetic with trig functions in radians. Locations, directions and dimensions all accept expressions.

| op | 字段与约定 / Fields and conventions |
| --- | --- |
| `box` | 从局部原点沿正向延伸 / Positive local `size` [x, y, z] from origin |
| `cylinder` | 以原点为底面中心 / Bottom center at origin, `radius`, `height` along axis |
| `extrude` | 沿正法向拉伸 / `profile`, positive `height` along axis |
| `revolve` | 径向与轴向截面 / `profile` in radius and axial position, `angle` in (0, 360], default 360 |
| `transform` | 对 `base` 先旋转后平移 / Rotate `base` about axis through origin by `angle` (default 0), then apply global `shift` (default zero) |
| `cut`, `fuse`, `common` | `base` 与 `tool` 的差、并、交 / Difference, union, intersection of `base` and `tool` |
| `fillet` | `base` 上按点选边，等半径圆角 / Constant `radius` on `base` with world-space edge seed `points` |

原点 `origin` 默认为 [0,0,0]，方向 `axis` 默认为 [0,0,1]。盒体、拉伸、旋转体使用垂直于方向的 `x_dir`，默认 [1,0,0]。拉伸的局部第二轴为 `axis × x_dir`。旋转体沿 `x_dir` 取非负半径，沿 `axis` 取轴向坐标。旋转按右手定则。所有方向向量归一化。

The default `origin` is [0,0,0] and `axis` is [0,0,1]. For boxes, extrusions and revolutions choose a perpendicular `x_dir`, default [1,0,0]. Extrusion uses `axis × x_dir` as the second in-plane direction. Revolution takes a nonnegative radius along `x_dir` and axial position along `axis`. Rotations follow the right-hand rule. Directions are normalized.

轮廓由一个二维起点和后续端点组成。端点数组表示直线，`{"via":[6,4],"to":[5,8]}` 表示经指定中间点到终点的圆弧。末端自动以直线闭合，也可以最后一段显式返回起点。每次使用单一无自交外环，孔和凹槽用后续差集构造。圆角种子点须在目标边内部，匹配距离 10⁻⁶ mm，内核可能沿相切边扩展。避免选公共顶点和圆柱接缝。

Start a profile with a 2D point. Each following point adds a line, or use `{"via":[6,4],"to":[5,8]}` for a circular arc through an intermediate point. The closing segment defaults to a line. An explicit return to the first point is also valid. Use one simple loop and subtract holes and pockets afterward. Select fillets with points inside the intended edges to within 10⁻⁶ mm. The kernel can propagate along tangent contours. Avoid shared vertices and cylinder seams.

## 证据与边界 / Evidence and limits

- `input.json` 保存可编辑配方。`result.json` 记录逐特征参数、体积、体心、包围盒 [xmin,ymin,zmin,xmax,ymax,zmax] 和面数。`model.step` 是中性实体交换文件，原生特征历史未嵌入。`manifest.json` 保存三个文件的 SHA-256。
- `input.json` retains the editable recipe. `result.json` tracks resolved inputs, volume, centroid, bounds [xmin,ymin,zmin,xmax,ymax,zmax] and face count per feature. `model.step` exchanges the solid without native feature history. `manifest.json` records the three file hashes.
- 每个特征须生成单一有效实体。布尔操作对基体的体积改变须超过 max(10⁻¹² mm³, 10⁻¹¹ × 基体体积)。STEP 回读后比较实体和交集的体积、体心与包围盒。体积相对容差 10⁻⁷，绝对容差 10⁻¹² mm³。体心与包围盒向量差的模分别不超过 10⁻⁵ mm。
- Each feature must produce one valid solid. A boolean must change the base volume by more than max(10⁻¹² mm³, 10⁻¹¹ × base volume). STEP readback and its intersection with the original must each reproduce volume within relative 10⁻⁷ or absolute 10⁻¹² mm³ and centroid and bounds vectors within 10⁻⁵ mm each.
- 复查按同版环境重建。先比较 STEP 数据，允许写入时间与内核产品流水号不同，再回读原件并逐字节核对清单和报告。跨内核或跨版本可能拒绝。未独立留存摘要时，仅验证内部一致性。生成期间应串行运行，内核导出时短暂抑制当前进程的 OCCT 控制台统计，结束即恢复。
- Replay with the same software versions. Verify compares regenerated STEP bytes except writer time and product serial, rereads the original, and checks the complete manifest and report byte for byte. A different kernel or software version may fail. Without an independent digest, verification checks internal consistency only. Run serially. STEP export briefly filters OCCT console statistics inside the process and restores the prior levels.
- 输入上限为 1 MiB，至多 256 个特征、256 个参数、每个轮廓 512 项，每次圆角 128 个选点。标量绝对值不超过 10⁷，尺寸至少 10⁻⁵ mm。内核还可能拒绝几何退化、过小边、自交和无法求解的圆角。CLI 成功返回 0，输入、几何或证据错误返回 2。失败时按 `features[index]` 和标识符定位，保留原始输入与错误，再修改重建。
- Limit input to 1 MiB, 256 features, 256 parameters, 512 entries per loop and 128 points per fillet. Scalar magnitude is limited to 10⁷ and dimensions must be at least 10⁻⁵ mm. The kernel may reject degenerate geometry, short edges, self-intersections or unsolved blends. CLI exit codes are 0 for success and 2 for input, geometry or evidence errors. Locate failures by zero-based `features[index]` and ID. Retain the original failure before revising.
