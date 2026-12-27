# 参数化零件特征树 / Parametric part feature trees

用 [轴承座](housing.json) 试改安装孔、轴套和加强筋。用 [阶梯轴](shaft.json) 试改轴颈直径与跨距。两个示例均为合成尺寸，供离线几何复核。[破边反例](invalid.json) 的孔径 6 mm，孔心离板边 5 mm，直径 12 mm 的沉孔切出板边，第三步应拒绝并保留原输入。

Edit the [pedestal](housing.json) for a mounting pattern, boss or rib change. Use the [shaft](shaft.json) to change the journal or shoulder spacing. Dimensions are synthetic. In the [negative case](invalid.json) a 6 mm hole starts 5 mm from the side. Its 12 mm head pocket breaks through the side. The third operation must fail before publication.

## 重建与回放 / Build and replay

从源码根执行。需要 Python 3.12 和 [solid 所用的 OCCT 绑定](../../docs/solid.md)。发现命令可单独运行。每次构建选择新目录。记录本次返回的 `manifest_sha256`，从可信留档将其填入核查命令。

Run from the source root with Python 3.12 and [the OCCT bindings used by solid](../../docs/solid.md). Discovery works without the kernel. Choose a new directory each time. For verification, replace `HEX` with the independently retained `manifest_sha256` from the build.

~~~sh
python -B -m mechrunbook featuretree tools
python -B -m mechrunbook featuretree build examples/featuretree/housing.json --out body-A
python -B -m mechrunbook featuretree verify body-A --expect-sha256 HEX
python -B -m mechrunbook featuretree build examples/featuretree/invalid.json --out broken
~~~

~~~python
import json
from pathlib import Path
from mechrunbook import featuretree

part = json.loads(Path("examples/featuretree/shaft.json").read_bytes())
part["parameters"].update(span=48, width=7)
resolved = featuretree.compile_tree(part)
body = featuretree.shape(part)
report = featuretree.build(part, out="spindle-B")
checked = featuretree.verify("spindle-B", expect_sha256=report["manifest_sha256"])
print(checked["geometry"]["volume_mm3"], checked["readback"]["intersection_mm3"])
~~~

基准轴承座为 16 步，约 99 448.248 mm³。基准轴为 9 步，约 31 951.815 mm³。修改轴的 `span` 后，右端、轴肩、键槽和钻孔会按各自公式一起移动。若保留老版坐标选边，检查是否仍唯一命中所需边。

The pedestal has 16 steps and about 99,448.248 mm³ of material. The initial shaft has 9 steps and about 31,951.815 mm³. Editing the span moves the end face, shoulder, key seat and pilot via their formulas. Review the intended edge after a revision, especially when using fixed pick points.

## 输入 / Request

- 根对象含 `schema="featuretree/1"`、`units="mm"`、`id`、可选 `parameters` 数值或公式表及有序 `features`。图形顺序影响结果。每步隐式使用前一实体。标识符以英文字母开头，后接英文字母、数字或下划线，最多 48 字符。特征 ID 不可重复或占用主平面名。参数名不可占用 `pi` 和函数名。
- Use the required schema, units, part ID, ordered features, and optionally a parameter table. Each step acts on the preceding body. Use unique ASCII feature names starting with a letter, then letters, digits or underscores, up to 48 characters. The three world plane names are reserved for features. Functions and `pi` are reserved for parameters.
- 参数可跨顺序引用。循环、未知、闲置参数或基准会被拒绝。所有数值字段均可用公式，沿用 [solid](../../docs/solid.md) 的受限算术及弧度制三角函数。用 `radians(30)` 转换角度。用 `resolve_parameters(table)` 求值，或用 `evaluate("pitch/2", values)` 计算单式。公式不做量纲分析。
- Forward parameter references are allowed. Cycles, missing references, unused parameters and unused datums fail. Expressions in scalar fields follow the restricted arithmetic from [solid](../../docs/solid.md). Trigonometric functions use radians. Use `radians(30)` for 30 degrees. Resolve a table with `resolve_parameters(table)`, then use `evaluate("pitch/2", values)`. No dimensional inference is performed.

| 平面 / Plane | 局部 u, v / Local u, v | 偏置和正向 / Offset and forward |
| --- | --- | --- |
| XY | X, Y | +Z |
| XZ | X, Z | +Y |
| YZ | Y, Z | +X |

每项含 `id` 和 `op`。平面类特征用 `plane` 指定主平面或已有基准，`offset` 沿上表正向累加，省略为 0。上表的 XZ 坐标遵循字母顺序，圆周正角从 u 转向 v。

Every feature has an `id` and `op`. For a planar feature, `plane` names a world plane or earlier datum. Add `offset` to its coordinate in the positive world direction shown above. The default offset is zero. Circular copies rotate from u toward v, including in the XZ plane.

| op | 定义 / Definition |
| --- | --- |
| `datum` | 相对偏置基准，必须指定 `offset`。Define a named support with a required offset. |
| `add`, `cut` | 用 `profile` 拉伸增材或切除。Use one extruded sketch to add or remove stock. |
| `rib` | 用闭合多边形做等厚加强筋。Use a closed polygonal section for a constant-thickness rib. |
| `hole` | `center=[u,v]`、`direction=1` 或 `-1`、`diameter`、`depth`。可选 `counterbore` 含较大直径与较浅深度。Drill from a planar entry, optionally followed by a wider, shallower cylindrical head pocket using the same diameter and depth keys. |
| `shaft` | `center`、`direction` 与顺序 `steps`。每段指定 `diameter`、`length`。Provide at least two consecutive cylindrical stations with changing diameters. |
| `fillet`, `chamfer` | `size` 为等半径或对称退距，`points` 是三维世界坐标选边点列表。Give the radius or symmetric setback and an array of world-space edge seeds. |

轮廓可用 `{"kind":"circle","center":[0,0],"radius":"D/2"}` 或 `{"kind":"polygon","points":[[0,0],[8,0],[0,5]]}`。多边形自动闭合，允许末点重复首点。拉伸设置正向 `forward`、反向 `reverse` 或同时设置两者，均为非负距离。也可单独用 `to_face=[x,y,z]` 选取实体上平行于草图的终止面。指定点须在面内，截面须与该面有实际面积交叠。

Use the circle or polygon profile shown above. Polygon closure is implicit. An explicit repeat of the first vertex is accepted. Set nonnegative `forward` and/or `reverse` distances. Alternatively use `to_face=[x,y,z]` alone. The point must pick the interior of an existing parallel planar face with positive-area overlap at the stop.

到面阵列以该组特征开始前的实体为共同选面依据。Each copy of a pattern uses the same stop face as selected on the solid before the first instance.

在 `add`、`cut`、`hole` 和 `rib` 上使用 `pattern`。可放一个对象或按顺序组合成数组。每一级会复制前一级的全部实例。数量包含原件，圆周阵列等分一整圈。镜像时 `axis` 表示要翻转的坐标，`at` 省略为 0。

Attach a single pattern or ordered pattern list to those four operations. Each stage copies all instances generated so far. Counts include the seed. Circular patterns divide a full turn evenly. For a mirror, reflect the named coordinate about its value at `at` (default zero). For example, the last pattern maps u to 8−u.

~~~json
[
  {"kind":"linear","count":2,"delta":[0,20]},
  {"kind":"circular","count":"n","center":[0,0]},
  {"kind":"mirror","axis":"u","at":4}
]
~~~

## 证据与限制 / Evidence and limits

- `compile_tree` 解析参数与步骤，`shape` 返回单一 OCCT 实体。执行时每步都必须改变材料，且保持单一有效实体。高层钻孔会核对入口面积与理论去除体积。贯孔深度写实际厚度。穿越空腔或曲面切入应使用普通 `cut`。选边容差 10⁻⁶ mm，避开顶点、接缝及重复的相切轮廓。内核可能沿相切边延伸。
- `compile_tree` resolves expressions and operations. `shape` returns one OCCT solid. Each operation must change material and leave one valid solid. Holes must reproduce the complete planar entry and nominal removal. Use actual stock thickness for through holes. Use an ordinary cut for a curved entry or an interrupted section. Pick edge interiors within 10⁻⁶ mm, away from seams, vertices and repeated tangent contours. Blends may propagate along tangent edges.
- 最多 1 MiB 规范输入，256 个参数，256 个特征及 256 个展开步骤。每式最多 512 个 ASCII 字符，结果绝对值不超过 10⁷。长度和半径至少 10⁻⁵ mm。每个多边形至多 128 个顶点，单步至多 64 个选边点。
- Limits are 1 MiB of canonical input, 256 parameters, 256 features and 256 expanded steps. Each formula accepts at most 512 ASCII characters. Scalar magnitude is at most 10⁷ and the minimum length or radius is 10⁻⁵ mm. Each polygon accepts at most 128 vertices. Each edge treatment accepts at most 64 seeds.
- `request.json` 保存规范化可编辑输入。`result.json` 记录依赖、展开操作和实测值。`model.step` 与重读实体及其交集做比较，体积相对容差 10⁻⁷ 或绝对容差 10⁻¹² mm³，体心与包围盒向量差分别至多 10⁻⁵ mm。`manifest.json` 绑定四件文件的 SHA-256。使用同版环境串行复核，重新生成全部文件并逐字节比对。清单摘要应另行保管。
- The canonical request preserves the editable tree. The report lists dependencies, resolved operations and measurements. Compare the exchanged STEP and its common volume against the original. Volume tolerance is 10⁻⁷ relative or 10⁻¹² mm³ absolute. Centroid and bounds vector differences must each stay within 10⁻⁵ mm. The manifest binds all four payloads with SHA-256. Replay serially in the same software environment for an exact file comparison. Keep the pin independently.
- [原生说明](native.md) 介绍 `FeatureTree.cs`。它用实际草图、凸台、切除和边处理 API 逐步构建。阵列、台阶、筋和到面距离会先展开为独立数值特征。高层关联保存在输入树里，STEP 只交换实体。离线编译及几何通过时仍标注 `native_status=NOT_RUN`。不得据此放行制造或安全。
- See the [native worker](native.md) for `FeatureTree.cs`. It builds sketches, bosses, cuts and edge treatments via native APIs. Patterns, shoulders, ribs and face stops expand to separate numeric features. Edit the original request to retain high-level dependencies. STEP carries the solid only. Native status stays `NOT_RUN` after offline compilation and geometry checks. No manufacturing or safety release is implied.

退出码 0 表示声明的离线操作完成，2 表示输入、建模或回放错误。Exit code 0 means the stated offline operation completed. Exit code 2 flags input, geometry or replay errors.
