# 配合诊断与运动意图

`sw mate-diagnose` 在请求给出的装配位置，检查输入能否带动预期的零件、运动方向和速度比是否一致、应刚接的两件是否还会相对滑动或转动。它读取装配请求和单独编写的运动意图，只用 Python 标准库。**结果限于当前位姿的一阶运动学。** 它不打开模型，不操作 SolidWorks，也不将单点结论延伸到全行程。

## 先看一个自由度正确的错误装配

[双层摆臂](../laminated.json) 把加强板 `Doubler` 贴在输入臂 `Input` 上。中心孔同心与端面重合还允许相对转动，所以 `Index` 将两件的侧面平行对齐。[反例](cases/laminated-grounded.json) 只改了 `Index` 的第一侧，把输入臂换成机座。两份设计都能让输入转动，且都只有一个瞬时自由度。错误装配中加强板相对机座静止，无法跟随输入。

在项目根目录运行。第一条应得到 `OK` 和退出码 0，第二条应得到 `FAIL` 和退出码 1。

~~~powershell
$mr = '.\MechRunbook.ps1'
$ex = '.\examples\sw\mates'
$d = "$ex\diagnostics"
& $mr sw mate-diagnose "$ex\laminated.json" --intent "$d\laminated.json"
& $mr sw mate-diagnose "$d\cases\laminated-grounded.json" --intent "$d\laminated.json"
~~~

第二条的 `incompatible_mates` 指向 `Index`，`responses` 显示加强板角速度增益为 0。若改为删去 `Index`，输入停住时加强板仍可以绕孔自转。此时报告 `uncontrolled_dof=1`，加强板的增益留空，避免把任意一种可能的运动当成唯一答案。

## 独立复核

| 请求 | 意图 | 应看到的结果 |
| --- | --- | --- |
| [四杆](../rocker.json) | [曲柄输入](rocker.json) | 曲柄 1 rad/s 时，摇杆约 +0.200333357 rad/s，连杆约 −0.082686298 rad/s。连杆上 A 点沿 −X 运动，速率 20 mm/s |
| [滑台](../guide.json) | [X 向移动](guide.json) | 无侧移或转动，行程参数 5 至 90 mm |
| [传动指示臂](../gear.json) | [名义反向传动](gear.json) | 输出角速为输入的 −2 倍 |
| [双层摆臂](../laminated.json) | [同步转动](laminated.json) | 两件角速相同，共同点无相对滑动 |
| [改反向标志](cases/gear-reverse.json) | [沿用原传动意图](gear.json) | 自由度仍为 1，输出变为 +2，`wrong_direction` 定位到 `Transmission` |
| [改比率分子](cases/gear-ratio.json) | [沿用原传动意图](gear.json) | 自由度仍为 1，输出变为 −3，`wrong_ratio` 定位到 `Transmission` |

四杆例的意图可以独立复算。以 O 为平面原点，A = (0,20)，D = (80,0)，B 是以 A、D 为圆心、半径均为 80 mm 的两圆的上交点。取曲柄角速为 +1，A 点速度为 (−20,0)。将 B 点速度分别写为摇杆绕 D 转动的速度、A 点速度加连杆绕 A 转动的速度，联立即得到表中两个角速。

~~~python
import json
from pathlib import Path
from mechrunbook.sw import mate_diagnose

folder = Path("examples/sw/mates")
def read(path):
    return json.loads((folder / path).read_bytes())

for name in ("rocker", "guide", "gear", "laminated"):
    report = mate_diagnose(read(name+".json"), read("diagnostics/"+name+".json"))
    assert report["status"] == "OK"
    print(name, report["instantaneous_dof"], report["responses"])
~~~

复跑测试可使用 `python -B -S -m unittest tests.test_mate_diagnose`。测试另含已知死点、换坐标系、自由转动、轴向滑脱、重复配合、错误转轴、输入互不独立等情况。

## 运动意图的写法

所有方向和测点使用**当前装配坐标系**。原请求中选面的坐标仍按各零件自身坐标系填写。建议先根据设计独立确定运动关系，再检查实际配合。若直接从待检配合复制比率和方向，检查可能漏掉设计错误。

- `schema` 取 1，`base` 填固定实例。其余实例各在 `inputs` 或 `followers` 中出现一次。输入数就是设计自由度，可有多个相互独立的输入。
- `rotation` 指定单位 `axis` 和轴线上一点 `point_mm`，该点速度应为零。角速度按右手定则为正。`translation` 指定单位 `axis`，该件只沿此方向移动。每个输入依次取 +1 rad/s 或 +1 mm/s，其余输入取 0。
- 从动件另给 `gains`，按输入顺序写出上述单位工况下应有的带符号角速或平移速度。若方向随位姿变化，应针对所检位姿提供数值。对既转又移的从动件使用 `twist`，给出单位角速方向 `axis`、测点 `point_mm`、角速 `gains` 和每个单位工况下测点的三维速度 `point_gains`，例如[四杆连杆](rocker.json)。
- `rigid_pairs` 列出不应相对运动的实例对，没有则填空数组。对每一对检查全部允许运动中角速度是否相等，并在同一个空间点比较速度。这样两件即使局部原点不同也可以正确检查刚接。
- 可选的 `limits` 列出应存在的全部限距配合，逐项给 `mate`、`min_mm`、`max_mm`。省略时不核对设计端点值。限距保留行程方向，若恰在端点则列入 `limit_boundaries`。这里没有模拟撞停或计算单侧允许速度。

## 如何解读报告

每件运动件有三个局部原点在装配坐标系中的速度分量和三个角速度分量。先把选面几何转换到装配空间，再由同心、端面、侧向、限距和传动关系建立速度约束。通过消元求出约束秩和零空间。再增加单位输入条件，检查从动关系是否唯一。最后将意图指定的速度代入每个配合的约束，列出直接冲突的配合。

| 字段 | 用法 |
| --- | --- |
| `instantaneous_dof`、`input_rank` | 比较总瞬时自由度与可独立驱动的输入数。自由度正确时仍要检查从动关系 |
| `mate_ranks` | 按声明顺序记录每个配合带来的秩增量。已有同心后，轴向止推只增加一个约束是正常的。完全不增秩可能是冗余或奇异位姿，限距的自由行程另行检查 |
| `uncontrolled_dof`、`responses` | 所有输入保持不动时机构剩下的自由度，以及能唯一确定的单位输入响应 |
| `incompatible_mates` | 与设计速度直接冲突的配合 ID、实例对和输入。欠约束时可能没有直接冲突，需要同时查看 `issues` |
| `issues` | 具体问题和有关实例。这里的 `mates` 包含相关配合，便于排查，不能据此直接删除所有列出的项 |
| `stationary_at_pose` | 当前从动件速度为零。若设计在此处也应瞬时静止，可以通过局部检查。若设计要求非零输出，则报告偏差。需要在邻近位置复核死点、分支或约束问题 |

齿轮使用与离线预检器一致的名义关系。以同一公共轴向为正，`reverse=0` 时第二件相对第一件的角速比为 `−numerator/denominator`，`reverse=1` 时取正值。真实实体顺序和原生方向仍需校准。消元前按行最大系数缩放，主元阈值为 1e−9。速度比较的绝对容差为 1e−8，增益比较另用 1e−7 相对容差。接近奇异位置或尺度差过大时，应换邻近位姿交叉核验。

`OK`、`FAIL`、`ERROR` 的退出码分别为 0、1、2。前两者仅表示局部检查是否符合意图。输入结构错误或起始几何不相容会触发 `ERROR`。导入件的真实面、实际全程、手拖、重建、重开和干涉均须另行核实。
