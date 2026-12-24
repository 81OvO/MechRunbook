# 水平往复轴的四类联动选型

[完整输入](axis.json) · [公式和数值边界](METHOD.md) · [计算内核](../../mechrunbook/sizing/engine.py)

目标是找出哪些电机、滚珠丝杠、固定端轴承单元及减速器可以一起工作。内置目录为虚构演示数据，型号、额定值和分值不代表任何厂商、实物试验或报价。结果仅用于初筛。只需 Python 3.12 标准库。

## 从源码根目录运行

~~~powershell
python -m mechrunbook sizing tools
python -m mechrunbook sizing select examples/sizing/axis.json --out study
python -m mechrunbook sizing verify study
~~~

打开 study/report.html。也可用 MechRunbook.ps1 启动。省略 --out 时输出包含全部组合的 JSON，不写文件。输入路径可用 - 从标准输入读取，Windows PowerShell 可写 --stdin。输出目录必须是新目录。Python 调用方式如下。

~~~python
from mechrunbook import artifacts
from mechrunbook.sizing import select

request = artifacts.read_request("examples/sizing/axis.json")
request["duty"]["stroke_mm"] = 15
result = select(request)
print(result["motion"]["shape"], result["feasible_count"])
if result["feasible_count"]:
    print(result["combinations"][0]["ids"])
~~~

| 返回码 | 含义 |
|---|---|
| 0 | 有可行组合，或已列出命令 |
| 1 | 输入有效，但没有可行组合。保留所有淘汰原因。复算这个目录也返回 1 且 verified 为 true。 |
| 2 | 输入、文件、版本或复算不符。检查 JSON 中 error.message。 |

输出包含 input.json、selection.json、combinations.csv、checks.csv、report.html 和最后写入的 manifest.json。CSV 含 UTF-8 字节序标记。以 position 关联两张表。接口相等性不计算裕量，CSV 对应位置为空。verify 从 input.json 重新计算并逐字节比较五项输出和清单，要求相同版本与可复现的运行环境。它能发现输入与结果不一致。核查文件来源还需对照独立保存的摘要。

## 调整工况

复制 axis.json，按下表改变 duty 的值。所有字段必填，字段名包含单位。四个目录分别为 motors、screws、bearings 和 reducers。每个数组内的 id 唯一，cost_points 是越低越优的相对代价。示例使用 source 为 illustrative 的演示口径。只需复核一套时，在各数组中仅保留该型号。

| 键 | 含义 | 标称值 |
|---|---|---:|
| stroke_mm | 单程行程 | 350 mm |
| mass_kg | 直线移动总质量 | 45 kg |
| speed_mm_s | 峰值速度上限 | 250 mm/s |
| accel_mm_s2 | 加减速度绝对值 | 3000 mm/s² |
| dwell_s | 每端停留时间 | 0.35 s |
| forward_n / return_n | 运动时抵抗去程、回程的力 | 320 / 90 N |
| radial_n | 固定端总径向载荷，需计入自重 | 120 N |
| span_mm | 丝杠两支承的跨距 | 800 mm |
| life_h | 按循环时钟计的基本额定寿命目标 | 15000 h |

速度峰值为速度上限与 √(行程 × 加速度) 的较小者。一个完整周期包含两次单程和两端停留。15 mm 短程将自动得到三角速度曲线。将移动质量单独增至 1500 kg 可观察无解。删除丝杠的 eta_back 则应在计算前报告缺失字段。

## 读懂结果

1. 每种组合先比对电机轴与减速器输入、减速器输出与丝杠驱动端、固定端轴颈与轴承孔径。尺寸一致仅代表名义直径兼容。
2. 按各段实际运动方向求轴向力、丝杠转速及正驱或反拖转矩。丝杠侧和减速器侧独立判断功率方向。转子与输入端惯量参与加速峰值，反射外惯量比用于电机匹配。峰值看最大绝对值，均方根按包含停留的时长加权。
3. 核对名义直径与转速之积、丝杠转速、简支临界转速、压杆稳定性、静额定载荷和两种基本额定寿命。寿命的等效载荷按实际转数加权。固定端按给定的成组等效轴承参数计算。浮动端的转速和径向承载须另核。
4. 全部硬约束通过才能入选。上限项利用率为需求除以能力，寿命项为目标除以估算寿命。裕量百分比为 100 × (1 − 利用率)。可行组合按总代价、最大利用率、四个型号的固定字典序升序排列。某项裕量再大也不能抵消其他项超限。

建模假设为水平轴、对称匀加减速、无停留保压、恒定分段阻力和指定转速范围内的恒转矩能力。制造选型还需厂商转矩曲线、温升及过载持续时间、制动回馈、轴向预紧、润滑与寿命修正、轴承组配、联轴器和安装精度等资料。本例不计算这些项目，也不对安全或采购做放行。
