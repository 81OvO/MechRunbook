# 原生局部件构建库 · Native part builder

`Build.ps1` 仅编译，`Check.exe` 仅作离线合成检查。两者均不启动、探测或连接 CAD。请先按[模块说明](../../examples/fabrication/README.md)用独立保留的清单摘要完成 Python 复算。使用新的本地绝对编译目录和已获许可的发行版互操作库。不分发厂商文件。

Compile with a licensed local release interop assembly and a fresh absolute build directory. The validator is built without an interop reference. Neither command opens a CAD session. Verify each [fabrication package](../../examples/fabrication/README.md) against its independently retained manifest digest first.

~~~powershell
# $Interop and $New are absolute paths. $Before and $After are verified directories.
& ./native/fabrication/Build.ps1 -Interop $Interop -Out $New
$a = (Get-Content -Raw -LiteralPath (Join-Path $Before manifest.json) | ConvertFrom-Json).files.'native.json'
$b = (Get-Content -Raw -LiteralPath (Join-Path $After manifest.json) | ConvertFrom-Json).files.'native.json'
& "$New/Check.exe" "$Before/native.json" --expect-sha256 $a
& "$New/Check.exe" "$Before/native.json" --expect-sha256 $a --width-edit "$After/native.json" $b
~~~

`--expect-sha256` 在此处绑定 `native.json` 文件字节。程序检查文件、版本、单位、状态、轴向和轮廓。按弦多边形面积加带符号圆弓形面积复核板件体积，按对称梯形的中央槽比例复核空心构件体积。两版板件的截面、身份及坐标系必须相同，只有板宽发生变化才接受 `--width-edit`。0 表示离线检查通过，2 表示拒绝。不得把 `CHECKED` 当作实际重建。

Here the pin is the byte digest of `native.json`. The checker validates the prepared state, mm units and orthogonal frames. It recomputes planar area using chord polygons and signed circular segments and subtracts the symmetric slot volume from a tapered member. A width edit requires the same sheet ID, placement and complete section with a different extrusion depth. Exit 0 indicates an offline check, 2 a rejection. A blocked plan stays blocked.

## 接口与边界 · Interface and limits

- `Fabrication.dll` 的 `MechRunbook.Fabrication.Builder.BuildPart` 只接收受控执行方传入的未保存空白零件、所有权检查回调、已核计划字节、文件摘要和构件 ID。要求首参考面为局部 XY。局部轮廓使用毫米制直线和三点弧。拉伸生成折弯板、构件或焊缝，偏置切除形成通孔，强制重建后读取实体体积。坐标系由 `origin_mm`、`x_axis`、`z_axis` 给出，Y 为 Z 叉乘 X。
- `Builder.EditSheetWidth` 仅用于上述未保存的同一块板。输入为同一执行边界和两份有摘要的计划。核对原始体积与唯一深度尺寸后写入新尺寸，重建并回读尺寸及体积。截面、折弯半径、壁厚、支架跨度或端部变化须重新运行 Python 生成新计划，再从空白零件重建。
- 库不负责宿主隔离、授权、文档所有权判定、装配定位执行、保存或重开。上述责任保留给另行授权的受控执行方。无原生钣金自动展开、焊件特征、工艺验证或真人操作证据。任何失配均须停止，保留失败。

The library accepts only a caller-owned blank unsaved part, an ownership guard callback, pinned plan bytes and a piece ID. The first reference plane must be local XY. Each outline entry is an endpoint [x,y], optionally followed by a through point [viaX,viaY]. `BuildPart` constructs line and arc sketches, blind extrusions and offset hollowing cuts in local coordinates. It forces a rebuild and checks volume. Placement metadata gives origin, X and Z. Y is Z cross X.

`EditSheetWidth` checks the original volume and unique depth dimension, applies the revised width, rebuilds and reads back both. Changes to the section, radius, wall or trim require a fresh plan and part. A separately authorized runner would have to enforce host isolation, ownership and all document lifecycle controls. No assembly placement, save, reopen, native automatic flattening, weldment feature, usability or host result is claimed.
