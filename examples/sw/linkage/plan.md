# 平面闭环机构的配合与采样

Agent 可以单独生成装配意图，或复用一份有效计划查询任意相位。两个示例都只有一个可手拖的曲柄自由度。

| 输入 | 构件与输出 | 曲柄 90° 的预期值 |
| --- | --- | --- |
| [slider.json](slider.json) | 曲柄 25 mm、连杆 100 mm。滑块从外止点向内为正。 | 28.175416 mm |
| [rocker.json](rocker.json) | 机架 100 mm、曲柄 20 mm、连杆 85 mm、摇杆 70 mm。取上支，摇杆相对世界正 X 轴逆时针计角。 | 113.132987° |

在项目根目录直接调用 Python 接口。

```python
from pathlib import Path
import json
from mechrunbook.sw.linkage import plan, sample

request = json.loads(Path("examples/sw/linkage/slider.json").read_text(encoding="utf8"))
spec = plan(request)
print(spec["joints"], spec["plan_sha256"])
pose = sample(spec, 450)
print(pose["phase_deg"], pose["output"], pose["bodies"]["Rod"])
```

## 输入与坐标

`schema` 固定为 1。`name` 采用 ASCII 字母开头的标识符，最长 48 字符，允许其余位置使用数字与下划线。名称不得为 Windows 保留设备名或以 `_snapshot` 结尾。参数为 `[数值, 单位]`，接受 um、mm、cm、m。角度和长度公差分别使用度与毫米，要求大于零且分别小于 90° 与曲柄长度。输入不接受驱动方程、宏、相位锁定、额外配合、采样步数或周期。

世界 XY 平面内，Z 正轴按右手定则旋转。零位时曲柄沿正 X 轴。每个 `bodies` 值是 `[原点 x 毫米, 原点 y 毫米, 角度]`，`points_mm` 的坐标均为世界坐标。曲柄角度保留输入的整圈计数，例如 450° 与 90° 给出相同的输出位置。连杆与摇杆的角度由各自的纵向局部 X 轴决定。

| 构件 | 原点 | 局部 X 轴 | 约束 |
| --- | --- | --- | --- |
| Base | O | 世界正 X | 唯一固定构件 |
| Crank | O | O → A | O 为输入转轴 |
| Rod | A | A → B | 两端转动副，B 点闭合 |
| Slider | B | 世界正 X | 只沿 X 平移，B 在 A 右侧 |
| Rocker | D | D → B | 在 D 点与机架铰接，B 位于机架上方 |

每份计划都有机座、曲柄、连杆，以及滑块或摇杆。四个平面低副分别约束两个自由度，故理论自由度为 3 × 3 − 4 × 2 = 1。`joints` 的 `first_mm` 和 `second_mm` 分别是两构件自身坐标系内的参考点。转动副的两处局部点变换后重合。滑动副 Guide 约束两条沿 X 的导向线重合，同时约束转动，允许两个参考点沿 X 方向相对移动。真实装配应在 O、A 及输出支承处确定轴向位置，末端 B 的闭合避免重复施加轴向止推。

## 有效域与验收边界

长度范围是 10⁻⁶ 至 10⁹ mm，比例与奇异裕量使用最长杆长的 10⁻⁹ 倍。滑块要求连杆长于曲柄。四杆的机架、曲柄、连杆和摇杆分别记为 d、a、b、c，要求 d − a > |b − c| 且 d + a < b + c，两侧均保留裕量。这样曲柄可整周转动且两种装配支路不会在共线位置合并。

滑块由连杆摆角求解。四杆使用海伦公式计算三角形面积，独立求出连杆与摇杆方向。每次采样都重建约束、校验摘要，并检查从连杆和输出件两侧计算的 B 点是否一致。摘要绑定标准化毫米尺寸、配合意图、公差及状态。修改请求后需重新规划。

`PLANNED`、`design_dof=1` 和采样结果属于几何计算。`native_status=NOT_RUN` 和 `motion_verified=false` 明确保留未实测状态。实际装配仍需验证几何引用、原生配合、手拖后保持、干涉、保存与重开。
