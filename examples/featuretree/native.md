# SOLIDWORKS 原生特征 / Native SOLIDWORKS features

每份通过 [featuretree 构建](README.md) 的零件包都有独立的 `FeatureTree.cs`。它可编译成一个面向受控宿主的 C# 类库。生成、复核和编译均不连接 CAD。`native_status=NOT_RUN` 表示原生构建、编辑、保存和重开仍待实测。

Each [part build](README.md) includes a self-contained `FeatureTree.cs` for a supervised C# library. Generation, verification and compilation work offline. `native_status=NOT_RUN` leaves native construction, edits, saving and reopening unverified.

## 仅离线编译 / Compile offline

从源码根运行。使用可信的本机 Windows x64、.NET Framework 4.8、Python 3.12 和 [OCCT 绑定](../../docs/solid.md)。将 `MECHRUNBOOK_INTEROP` 指向获准使用的本机正式版 `api\redist\SolidWorks.Interop.sldworks.dll`。两个目标目录均须全新，编译目录位于零件包外。

Run from the source root on a trusted Windows x64 computer with .NET Framework 4.8, Python 3.12 and [OCCT](../../docs/solid.md). Set `MECHRUNBOOK_INTEROP` to an authorised local release copy of `api\redist\SolidWorks.Interop.sldworks.dll`. Use fresh sibling directories for the part and compiled library.

~~~powershell
$job = python -B -m mechrunbook featuretree build examples/featuretree/housing.json --out part-A | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
$checked = python -B -m mechrunbook featuretree verify part-A --expect-sha256 $job.manifest_sha256 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$checked.verified) { throw 'Verification failed' }
.\examples\featuretree\native-compile.ps1 -Source .\part-A\FeatureTree.cs -ExpectSha256 $checked.native_sha256 -Interop $env:MECHRUNBOOK_INTEROP -Out .\library-A
~~~

对已有包，先用另存的 `manifest_sha256` 复核。仅将复核结果里的 `native_sha256` 传给[编译脚本](native-compile.ps1)。脚本会核对 C# 源码摘要和接口库发行元数据，锁定源文件供编译器读取，将警告视为错误，生成 `FeatureTree.dll` 后结束。`COMPILED` 只表示编译通过。元数据不足以证明文件来源。源码必须来自受信任的生成器和经过复核的输入。

For an existing bundle, replay with an independently retained `manifest_sha256`. Pass the verified `native_sha256` to the [compiler script](native-compile.ps1). It checks the source hash and release metadata, holds the source open for reading, treats warnings as errors and stops after writing `FeatureTree.dll`. `COMPILED` covers compilation alone. Metadata cannot establish provenance. Use reviewed inputs and trusted source.

## 执行契约 / Worker contract

`MechRunbook.Native.FeatureTree.Build(ISldWorks app, IModelDoc2 blank, Action guard, bool defineSketches=false)` 返回有序的 `Reading[]`。只有另获授权的[隔离宿主](../../native/README.md)可以传入自己的新空白零件及所有权检查回调。必须独占、活动、未保存、可写、单配置，具有标准三基准面和原点，且无实体、片体、选中对象、草图编辑或方程。回调失去所有权时必须抛异常。构建器不自行启机、查找会话、打开文档、保存、关闭或修改全局偏好。失败可能留下部分特征或正在编辑的草图，由宿主接管清理。

The signature above returns ordered `Reading[]` observations. A separately authorised [isolated supervisor](../../native/README.md) must supply its own new part and a callback that throws if ownership changes. The part must be the sole active writable unsaved document, with a single configuration, three standard planes and the origin. Start with no solid or sheet bodies, selection, active sketch or equations. The library has no session startup, discovery, open, save, close or global preference changes. The supervisor owns recovery after any exception, including a partial tree or open sketch.

| 原始意图 / Intent | 原生结果 / Native implementation |
| --- | --- |
| 设计基准、双向距离 / Datums and extents | 按物理法向识别主平面，非零偏置生成 `MRP_` 平面。模型坐标按实际草图变换投影。Principal planes are identified by their normal. Nonzero offsets create `MRP_` planes. Projection uses the sketch transform. |
| 圆或多边形、增材或切除 / Circle or polygon, add or cut | `MRS_` 草图和 `MRF_` 特征。长度在 API 边界由 mm 转 m。Named sketches and blind extrusions support one or two directions, with depths converted from mm to m. |
| 孔、沉孔、阶梯轴、筋 / Holes, pockets, shoulders and ribs | 分段圆形凸台、切除或多边形拉伸，每步可单独编辑。Each step becomes an individually editable cylindrical boss, cut or polygon extrusion. |
| 镜像、阵列、到面 / Mirrors, patterns and face stops | 展开为独立步骤和已求出的盲孔或拉伸深度。Each copy becomes a separate feature. A face stop becomes the resolved blind depth. |
| 倒圆、倒角 / Fillet and chamfer | 按模型坐标选唯一边，允许沿相切轮廓延伸。Native constant-radius fillets and equal-setback chamfers use unique world-space edge picks with tangent propagation. |

`defineSketches=false` 保留可编辑的草图几何，允许欠约束或全约束状态。显式开启时，调用 `FullyDefineSketch`，以原点为水平及竖直尺寸基准，并应用水平、竖直、重合关系。要求结果码 0、全约束状态 3 和非空的草图尺寸清单。两种模式均拒绝悬空、过定义和破损关系。参数依赖、统一孔数、跨特征镜像、终止面引用和设计约束保留在原输入。联改规格时重新生成零件包。原生自动标注不会重现原设计的约束图。

The default keeps editable sketch entities and accepts underdefined or fully defined sketches. The opt-in branch calls `FullyDefineSketch` with the origin as both dimension datums and horizontal, vertical and coincident relations. It requires result code 0, fully constrained status 3 and at least one sketch dimension. Both modes reject dangling, overdefining and broken relations. Retain the input for dependency-aware edits to sizes, counts, mirrors and face references, then regenerate the bundle. Native automatic dimensions do not reproduce the design constraint graph.

## 回读与边界 / Readback and limits

每一步都要求完整重建成功、无待重建标记、特征无警告或错误且未压缩，只留一个实体且无片体。记录实际名称、特征 ID、尺寸名、草图状态、关系数、面数、体积、增减材量、体心和六个极值。最终再回查已命名特征。量测基准来自该步的 OCCT 实体。

Each step requires a complete rebuild with no pending work, healthy unsuppressed features, one solid and no sheets. Readback records names and IDs, dimension names, sketch status, relation and face counts, volume, material change, centroid and six extrema. Named features are checked again at the end. Each step uses its own OCCT solid as the comparison target.

| 核查 / Check | 容差 / Tolerance |
| --- | --- |
| 体积 / Volume | `max(1e-5 mm³, 1e-7 × volume)` |
| 每步增减 / Step change | 同号，`max(1e-5 mm³, 1e-6 × abs(change))`，same sign required |
| 体心、极值 / Centroid and extrema | 每坐标 / per coordinate `1e-5 mm` |
| 原生选边 / Native edge pick | 唯一命中 / unique hit within `1e-5 mm` |
| 偏置、拉伸深度、倒圆半径、倒角退距 / Offset, depth, radius, setback | `1e-6 mm` |

上述容差仅用于软件交叉检查。体积、体心和极值相同仍可能有局部形状差别。实际模板、尺寸求解、边链延伸、重建、交互编辑和异地重开须另验。离线结果不授予启机、工程、制造或安全放行。

These tolerances are software checks. Equal mass properties and extrema can hide local differences. Actual templates, sketch solving, edge propagation, rebuilds, interactive edits and relocated reopening still need separate evidence. Offline results confer no host, engineering, manufacturing or safety approval.
