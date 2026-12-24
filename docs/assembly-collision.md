# 干涉、间隙与装配顺序 · Interference, clearance and installation order

按实例 ID 指定要求。重复使用同一零件的两个实例可以有不同的接触要求。下例是装配请求中的三个字段，向量、距离和体积的单位分别为 mm、mm、mm³。

~~~json
{
  "clearance_mm": 0.5,
  "contacts": [["base", "runner"]],
  "sequence": {
    "after": {"runner": ["base"]},
    "approach": {"runner": [0, 0, 40]},
    "steps": 8
  }
}
~~~

## 如何读结果

`collision.pairs` 每帧为每对不同实例保存一条记录，帧从 0 起。程序将最终的实体按各级变换放置到世界坐标系。含几何容差的轴对齐包围盒给出保守的距离下界 `lower_bound_mm`。下界大于间隙要求加 1 mm 时，`distance_mm` 留空，避免把下界当成实测距离。其他情况用 OCP 求形体距离。两盒可能相碰时，先求布尔交，累加各个公共实体的体积。计算失败会报错。两实例朝向和相对位移与上一帧完全相同时复用计算结果。

| classification | 几何判据 | 未列入 contacts | 已列入 contacts |
|---|---|---|---|
| INTERFERENCE | 检出正的公共实体体积 | 失败 | 失败 |
| CONTACT | 未检出公共实体，距离不超过 0.0000001 mm | 失败 | 允许 |
| CLEARANCE | 距离超出接触区，但小于要求 | 失败 | 允许 |
| GAP | 距离达到要求且超出接触区 | 通过 | 通过 |

`contacts` 仅许可接触或不足间隙，不要求持续贴合，也不能豁免穿透。此规则对运动和插入都生效。接触区宽度是数值分类阈值，不能替代加工公差。内核可能无法分辨接近形体容差的微小穿透或间隙，临界情形须另行分析。正间隙按输入要求直接比较。

## 安装规划

- `after` 列出先决实例。需要底座先装时显式指定。装配树描述运动坐标系，安装顺序独立求解。
- `approach` 给出实例相对第 0 帧终位的世界坐标起始偏移，姿态固定，每次仅移动一个实例。整数 `steps` 取 1 至 128，默认 8。在 `i = 0 ... steps-1`，偏移为 `approach × (steps-i) / steps`。终位由第 0 帧的两两校核覆盖。例中沿 Z 先后检查 +40、+35、…、+5 mm，最后检查 0 mm。
- 每次模拟都把其余实例单独当作已在终位。如果移动 A 被 B 阻挡，则 B 必须在 A 之后安装。将这些边与显式先决条件合并后求拓扑序，同一时刻可选的实例按 ID 排序。阻挡记录 `blockers` 给出首次失败的偏移、几何量与失败次数。能靠调整先后次序避开阻挡时，阻挡记录本身不会判错。
- 可选 `order` 必须恰好列出每个实例一次。若提交顺序违反依赖，报告 `ORDER_VIOLATION`，保留提交顺序并另列 `sequence.feasible_order`。若依赖成环，报告 `ORDER_CYCLE` 和未能排入的实例，候选顺序为空。`phase` 区分运动与顺序问题。即使存在候选顺序，终位干涉仍会导致整案失败。

`sequence` 可以为空对象，`unchecked` 始终列出没有给定插入路径的实例。通过仅适用于给定位置、姿态、直线方案和采样点。稀疏采样会漏掉中途碰撞，`continuous` 始终为假。两块边长 2 mm 的立方体沿 X 安装，若移动件起点在 8 mm，终点在 0 mm，另一件固定在 4 mm，只验两端无法发现中间重叠。分四段可在第 2 个分点检出 8 mm³ 重叠。未验证夹具、工具可达性、柔性变形、其他路径或现场安全。

## English

Use instance IDs in the three fields shown above. `collision.pairs` contains every unordered pair at every solved frame, starting at zero. A tolerance-expanded world bounding box provides the distance lower bound in mm. If this exceeds the requested clearance by more than 1 mm, the exact distance stays null. Closer pairs use a shape distance query. Where the boxes can meet, the kernel first computes a non-destructive common and sums all solid volumes in mm³. Unchanged orientations and identical relative translation permit reuse across adjacent frames.

A detected positive common volume is always `INTERFERENCE`. With no detected common solid, a distance up to 1e-7 mm is `CONTACT`. A larger distance below the required gap is `CLEARANCE`. Otherwise the pair is classified as `GAP`. Both contact and insufficient gap fail unless explicitly permitted by an unordered entry in `contacts`. The exception also applies during insertion. It does not enforce mating, and a positive overlap still fails. Near the kernel's shape tolerances, small penetrations or gaps may be indistinguishable. Treat borderline values as requiring further review.

`after` specifies prerequisites independently of the kinematic tree. Specify base-first requirements explicitly. `approach` gives the starting world offset from frame zero, in mm. Move just one instance at fixed orientation. Sample its offset at `(steps-i)/steps` times the starting vector for each i from zero through steps minus one. The seated configuration is checked in frame zero. Use 1–128 subdivisions, default 8. A seated B blocking the path of A forces installation of A before B. Topologically sort all such constraints and the declared prerequisites, breaking ties by ID. Each blocker stores its first failed sample and the total failed sample count. A blocker that can be avoided by reordering does not by itself fail the assembly.

Optional `order` must be a permutation of all instances. The submitted order is preserved even on `ORDER_VIOLATION`. See `sequence.feasible_order` for the proposed order. A cycle yields `ORDER_CYCLE` and no candidate. A candidate does not override a collision in a motion frame. Review `issues` by phase and inspect `unchecked` for omitted insertion paths. An empty sequence object gives no insertion-path evidence. Both motion and installation tests sample discrete poses. A collision between samples can go undetected. The result makes no continuous, tooling, deformation, production or safety claim.
