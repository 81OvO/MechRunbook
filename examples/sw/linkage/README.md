# 曲柄滑块和上支四连杆

每条命令可独立接收原始请求文件，或用 `-` 从标准输入读取同一 JSON。见[请求、尺寸和坐标约定](plan.md)。曲柄可整周转动，固定构件只有 Base。几何按给定参数计算，滑块向内为正，摇杆相对世界 X 轴逆时针为正。

| 目的 | 命令，省略 `python -B -m mechrunbook` | Python 函数，位于 `mechrunbook.sw` |
| --- | --- | --- |
| 取一个相位的输出、销心和构件位姿 | `sw linkage-pose examples/sw/linkage/slider.json --phase 90` | `linkage_pose(request, 90)` |
| 生成离线交互简图 | `sw linkage-view examples/sw/linkage/rocker.json --out view` | `linkage_view(request, "view")` |
| 查询配合和设计自由度 | `sw linkage-plan examples/sw/linkage/rocker.json --out layout` | `linkage_plan(request, out=None)` |
| 检查已有观测 | `sw linkage-check examples/sw/linkage/slider.json --trace trace.json` | `linkage_check(request, trace)` |

在项目根目录执行。输出目录必须是新目录。计划默认只返回 JSON，加 `--out` 会另存 `linkage.json`，可交给[原生配合模板及离线预检器](../../../native/linkage/README.md)。单点返回 `SOLVED`，含 `output` 和 `output_unit`。简图返回 `OK`，打开 index.html 即可拖动 A 点、改变曲柄角、点击输出曲线定位，无需联网。图中几何是理论销心和杆件示意，不能证明实体无干涉。计划和预览均不调用 CAD。

## 离线回归

~~~powershell
python -B examples/sw/linkage/fixture.py examples/sw/linkage/slider.json trace.json
python -B -m mechrunbook sw linkage-check examples/sw/linkage/slider.json --trace trace.json
~~~

[生成器](fixture.py)使用解析值构造 `source=synthetic` 的示例。原目录和异地重开各 11 步，每步保留拖动、松手、重建三帧，另含两个起点和一个保存点，共 69 帧。预期 `record_status=WITHIN_LIMITS`、`violations=0`，总体 `UNVERIFIED` / 3。改动某帧销心或锁死输出应出现 `FAIL` / 1。非法字段、变换、摘要或采样歧义报 `ERROR` / 2。仅 API 记录须填 `source=drag_api`，即便数据有偏差，仍为“该接口未验证” / 3，差异保留在 `record_status`、`issues`、`violations` 和 `by_part`。单次局部视口成功也不能证明全行程合格。

## 采集与判定

- 采用[两次会话 TRACE 格式](../motion/README.md)，去掉 `pivots_mm`。使用原设计的 `plan_sha256`。所有姿态先转换到[约定的构件坐标](plan.md)，坐标系在采集前固定，轴向层叠偏置通过固定的局部基准换算，禁止逐帧对齐来消掉漂移。测点必须独立读取，曲柄与摇杆测点避开支承轴，连杆测点避开 A 轴，径向距离大于两倍长度公差。
- `command_deg` 是相对设计零位、保留圈数的绝对角。起点为 0°，单步小于 180° 减两倍角度公差。两次会话各有反向动作和至少一次完整连续整周，两次整周方向相反，允许先负后正。保存位置按实际姿态须离开零位，360° 的整数倍不算非零位。异地重开延续保存的圈数，最后回到 0°。实际采集应足够密，并保留连续观察以辨认多圈和死点附近的情况。整周输入不另设角度止挡。
- 用实测曲柄角重算上支或右支的理论姿态。另在关节两侧独立变换销心，核对间隙、轴向与轴线平行。滑块导向允许沿 X 平移，检查横向偏差与防转。逐帧核对固定集、自由度、配合、几何测点、重建以及重新打开后的保持。若输出运动量无法超出测量公差，须缩小测量不确定度后重新采集。
- 普通客户端实测仍需在获准的专属会话内确认实际命中、双向联动、持有与释放、重建、保存重开、文档引用和退出状态。不得向用户窗口发送输入。离线工具无法核实来源、实际文件或测量过程，始终保留 `motion_verified=false` 和 `engineering_release=false`。
