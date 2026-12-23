# 用两根齿条和一根轴组合传动

一个滑条输入，通过共轴的两个节圆，带动另一个滑条。两个滑条复用同一零件文件。轴与机座之间允许相对转动，两只轮与轴之间禁止相对转动。目标是输入 1 mm 时，输出沿同向移动 2.5 mm。

| 文件 | 独立表达的内容 |
|---|---|
| [discover.json](discover.json) | 五份零件定义、六个实例及初始位姿，只有 Bed 固定 |
| [plan.json](plan.json) | 按装配坐标选取轴线、面与直边，指定配合顺序 |
| [intent.json](intent.json) | 输入方向、从动件速度、两组轴毂固联要求 |

## 按正常入口试跑

在工程根目录运行，选择一个全新本地工作目录。以下命令使用 Python 标准库与 .NET Framework 离线校验器，不会启动 SOLIDWORKS。

~~~powershell
$ex = '.\examples\sw\mates\transmission'
$mr = '.\MechRunbook.ps1'
$d = Join-Path ([IO.Path]::GetTempPath()) ('transfer-' + [guid]::NewGuid().ToString('N'))
& $mr sw mate-catalog "$ex\discover.json" --out "$d\geometry"
& $mr sw mate-compose "$ex\discover.json" --catalog "$d\geometry\catalog.json" --plan "$ex\plan.json" --intent "$ex\intent.json" --out "$d\design"
& $mr sw mate-prepare "$d\design\request.json" --out "$d\job"
.\native\mates\Build.ps1 -Out "$d\validator"
& $mr sw mate-validate "$d\job\job.json" --validator "$d\validator\MateCheck.exe" --simulate --expect-dof 1
~~~

预期 mate-compose 返回 COMPOSED，diagnosis.status 为 OK。mate-validate 返回 VALIDATED、6 个实例、12 个配合、瞬时自由度 1。两只圆盘表示理想节圆传动，齿条用长条表示。轮外径与节圆直径分开。模型没有齿形，未计算齿面接触、强度和冲程极限。

也可以从 Python 直接组合。对于生成件，省略 catalog 时会内部生成几何目录。

~~~python
import json
from pathlib import Path
from mechrunbook.sw import mate_compose

folder = Path("examples/sw/mates/transmission")
def read(name):
    return json.loads((folder / (name + ".json")).read_bytes())

result = mate_compose(read("discover"), read("plan"), intent=read("intent"))
assert result["status"] == "COMPOSED"
for row in result["diagnosis"]["responses"]:
    print(row["instance"], row["gains"])
~~~

## 选择几何

计划包含 schema=1、entities 和 mates。entities 给每个几何引用一个名称。必须指定 instance 和 surface。平面用 plane，圆柱面用 cylinder，直边用 line。可选条件在装配坐标系中表达，均须同时满足。

| 筛选条件 | 解释 |
|---|---|
| direction | 世界坐标中的单位方向。平面取外法线，轴和直边匹配时允许反号，输出按指定正方向组织。齿轮齿条两端都要求填写。 |
| through_mm | 平面上的一点、圆柱轴线上的一点或有限直边上的一点。不能用无限延长线代替直边。 |
| radius_mm、area_mm2、length_mm | 圆柱半径、面面积或直边长度。不同类型只允许适用字段。 |

例如 InRackEdge 通过 [80,28,6]，沿 +X。若去掉 through_mm，将有四条平行边符合方向，工具会报告歧义。加入定位点即可筛选出唯一一条。指向同一文件的两个实例分开匹配。每个选择器还要在局部坐标中唯一复核，目录次序不影响结果。

mate-catalog 只适用于已知的矩形板、圆盘和圆孔。矩形板另列 12 条有限直边。导入件必须提供对应 [discover 作业](../../../../native/mates/README.md) 的 catalog.json。mate-compose 核对规范化发现作业的 SHA-256、文件与实例，目录中的 faces 同时容纳面和边。作业摘要无法验证目录来源，原生宿主仍须在实际零件上重新解析引用。导入件另存请求会记录本地源路径，请勿外发。

## 组合与核验

每项填写 id、kind、a、b。两侧通过名字引用 entities。普通配合沿用[配合参数](../README.md)并由程序根据世界方向生成 alignment。还可以组合两个常用关节。

- revolute 把两根同心轴与端面重合展开为两项配合。用 seat_a 和 seat_b 指定同一对实例各自的轴向端面。保留绕轴转动。
- shaft_hub 同样展开为两项配合，其中同心配合显式锁转。两种组合的配合名会加 _axis 和 _seat 后缀，最终标识符仍须符合长度约束。轴向定位若由第三个零件承担，可像样例一样分别声明 concentric_locked 和端面配合。

rack_pinion 要求 a 是齿条直边、b 是轮或轴的圆柱面。实际节圆直径 pitch_diameter_mm 独立给出，范围大于零且不超过 10000 mm。reverse 为整数 0 或 1。先配好导轨和支承，传动关系不承担支承。齿条只能直移，轮只能绕固定轴旋转。直边方向与轴向垂直。直边引用的局部字段为 point_mm、direction 和 length_mm，重开时允许端点次序反向，不能换成另一条平行边。

名义关系为 v = s × D × ω / 2，其中 v 用 mm/s、ω 用 rad/s。reverse 为 0 时 s 为 +1，为 1 时 s 为 −1。例中两个节圆直径分别为 20 和 50 mm，输入每走 1 mm，轴及两轮转 0.1 rad，输出位移为 50 / 20 = 2.5 mm。把输出的 reverse 改成 1 并保留 intent，预期退出码 1、wrong_direction，且不导出请求。移除某只轮的锁转会出现额外自由度。其他输入错误或选边歧义返回 ERROR 和退出码 2。

**验证边界**　指定 --intent 才会额外拦截与独立运动要求不符的方案。离线结论限于指定姿态与名义正方向。实际 SW 的实体顺序和方向约定仍须通过拖动、位姿测量、保存重开及退出检查确认。程序集编译和故障模拟均无法证明这些项目已通过。
