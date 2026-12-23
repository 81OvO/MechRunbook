# 用 Agent 规划可手拖的机械配合

从项目根目录选择一个示例即可调用。输入框架与输出计划都使用 JSON。

| 示例 | 设计意图 |
| --- | --- |
| [rotary.json](rotary.json) | 手拖 Shaft。Cam 刚接跟转，Wheel 按 −2 倍转角联动。 |
| [rack.json](rack.json) | 在上述传动上增加齿条。输入 +36° 时，Wheel 转 −72°，Rack 沿世界 X 方向位移 −4 mm。 |
| [screw.json](screw.json) | 只做离线规划与姿态复核。丝杠转 +90°，防转螺母和平台沿 Z 正向走 1.25 mm。 |
| [snapshot.json](snapshot.json) | 明确请求独立命名的静态快照，设计自由度为 0。 |

可独立使用 CLI。省略 `--out` 时只返回 JSON，提供新目录则另存 `motion.json` 或 `snapshot.json`。

```powershell
python -m mechrunbook sw motion-plan examples/sw/motion/rotary.json
python -m mechrunbook sw motion-plan examples/sw/motion/rack.json --out rack-plan
python -m mechrunbook sw motion-plan examples/sw/motion/snapshot.json --out static-plan
```

也可直接从 Python 调用。

```python
import json
from pathlib import Path
from mechrunbook.sw.motion_plan import plan

case = json.loads(Path("examples/sw/motion/rack.json").read_text(encoding="utf-8"))
result = plan(case)
print(result["design_dof"], result["rates"], result["plan_sha256"])
print(result["mates"])
```

## 丝杠与防转螺母

按 screw.json 规划时，父件是转轴，子件 screw 表示只能轴向平移的螺母。轴方向必须一致。lead_mm_per_rev 是每转一圈的有符号轴向位移，多头丝杠应填导程。移动量为父轴转角（度）乘导程再除以 360。负导程表示反向位移。可接在中间齿轮之后，行程检查使用整个传动链的比例。该模型假定轴线已对中、螺母有防转导向，不检查实体螺纹、回差、摩擦或同轴度。

可用 motion-pair 与 drag-check 对照实测姿态。旧版 native/motion 模板不接受这种设计，不能将其直接交给该模板建模。独立的原生演示见 [SW 示例](../advanced/README.md)。

## 输入和配合

默认 `mode=movable`。唯一固定项是机座 `base`。一个转动输入 `input` 独立可动。其余转动与滑动件均有唯一的转动传动源，刚接件可连接机座或已有部件。模型最多含 256 个机座以外的部件。标识符采用首字符为字母的 ASCII 字母、数字及下划线，最长 48 字符，不能使用 Windows 保留设备名。忽略大小写后各部件名称仍需唯一，引用需精确匹配。

| 语义配合 | 在装配中需要实现的约束 |
| --- | --- |
| `fixed` | 固定机座。只有静态快照会固定全部部件。 |
| `revolute` | 对机座同轴，保留相对转动，用止推面约束轴向位移。 |
| `prismatic` | 导向并防转，只保留沿轴线的平移。 |
| `rigid` | 相对父件保持完整刚体变换。 |
| `gear` | 齿轮配合，`ratio` 是本件与直接父件带符号的转角比。 |
| `screw` | 防转螺母的直线位移由父轴转角和带符号的 `lead_mm_per_rev` 确定。 |
| `rack_pinion` | 齿条配合，`pitch_mm_per_rev` 为父件每转一周产生的有向毫米位移。 |
| `limit_angle`、`limit_distance` | 仅限制活动范围，保留范围内的运动。 |

`axis` 是世界坐标单位向量。旋转正向使用右手定则，齿条导向必须与齿轮轴垂直。所有角度和行程以初始位置为零。`travel_deg` 和 `limits_mm` 都是包含零的严格递增区间，齿条限位必须覆盖全部传动行程。角度和长度公差必须为正，每个活动件相对零位的最大行程须超过对应公差的两倍。

`rates` 按输入轴每转一度列出各个活动件的度数或毫米数，刚接件继承父件位姿。单输入树的每条传动消去一个独立自由度。不得通过重新固定、全局变量、宏、预定相位或第二个独立输入替代配合。离线规划会拒绝未知字段、断链及环路。

## 判断边界

`PLANNED` 和 `design_dof` 描述设计意图。规划器不会打开 CAD、选择实际面和轴、确认齿形与中心距、计算干涉或证明装配可拖动。真实配合依赖几何引用、轴心、初始姿态和原生求解器。手拖后还需要独立检查各部件姿态、放手保持、重建、保存和迁移重开。

静态快照必须同时设置 `mode=snapshot` 并使用以 `_snapshot` 结尾的独立名称。`rates` 在此模式仅记录原设计的传动关系，不能作为动态验收依据。两种模式都返回 `native_status=NOT_RUN` 和 `motion_verified=false`。

`plan_sha256` 绑定除该摘要自身以外的全部计划字段。保留原始数值格式，使用输出的计划文件传递给后续工具。每次修改案例后重新生成计划。
