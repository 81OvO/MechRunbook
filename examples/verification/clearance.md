# 直线行程两端余量 · Axial end clearances

## 本机复算

用 Python 3.12 在源码根目录运行。输入路径可换成 `-` 从标准输入读取。Python 接口为 `from mechrunbook.verification import clearance`，调用 `clearance(request)` 即可得到同一份判定。脚本只读输入，保留给定行程，不修改 CAD 和控制器。

~~~sh
python -B -m mechrunbook verification clearance examples/verification/clearance-missing.json
python -B -m mechrunbook verification clearance examples/verification/clearance.json
python -B -S -m unittest tests.test_clearance
~~~

| 输入 | 判定 | 含义 |
| --- | --- | --- |
| [未给余量参数](clearance-missing.json) | FAIL / 1 | [轴系示例](../sw/axis/stroke.md)保留 ±65 mm。负端名义间距为 6 mm，正端为 0 mm。正端已经接触，不能满足非接触条件。两端最坏间距均待定 |
| [完整合成算例](clearance.json) | PASS / 0 | 另一组几何和行程。负端名义间距 1 mm，扣除 0.1、0.2、0.3 mm 后恰好达到 0.4 mm 要求。正端名义间距 2 mm，扣除后为 1.15 mm，高于 0.75 mm 要求 |

合成算例仅供核算公式，请勿将其输入用作轴系的实际设计值。复算实际项目时，复制第一个文件，按同一基准定义几何和行程，分别填入下表四项。未知项填 null 或省略该键。仅在有依据时显式填 0。

### 输入与公式

输入为 `schema` 等于整数 1 的 JSON 对象。长度均用 mm。令 `moving_mm=[a,b]` 为位移 q=0 时的运动件两端坐标，`stops_mm=[L,R]` 为两固定挡面的内侧坐标，`travel_mm=[u,v]` 为闭行程。要求 a<b、L<R、u≤v。沿正轴移动 q 后两端为 a+q、b+q。负端间距递增，正端间距递减，最小值分别为 a+u−L、R−b−v。

分别在 `lower` 和 `upper` 中输入各端的非负界值。各项按同时发生且缩小间距的方向累加，输入前应避免重复计入同一效应。

| 字段 | 含义 |
| --- | --- |
| `tolerance_mm` | 尺寸、装配和定位偏差合计可使间距减少的最大值 |
| `deflection_mm` | 两侧相对变形可使间距减少的最大值 |
| `overshoot_mm` | 到达该端后可能继续向外运动的距离上界，含制动超调 |
| `required_gap_mm` | 扣除前三项损失后仍需保留的最小净空 |

最坏间距 = 名义间距 − 公差损失 − 变形损失 − 超调。通过条件为最坏间距严格大于 0 且不小于要求净空，两个端点均须通过。剩余量 `margin_mm` 为最坏间距减要求净空，单凭剩余量为零不能判断是否接触。仅当四项全给时才报告剩余量。

| 输出 | 复核方法 |
| --- | --- |
| `nominal_gap_mm`、`nominal_kind` | 原行程下的带符号最小间距。负、零、正依次为 PENETRATION、CONTACT、SEPARATE |
| `worst_gap_mm`、`kind` | 任一损失未知则间距为 null。负值为 PENETRATION，零为 CONTACT，正值低于要求为 SHORTFALL，足额为 CLEAR，尚不能分类为 INCOMPLETE |
| `missing`、`budget_complete` | 列出所有缺项，缺任意一项均不通过。端点对象可省略。其内部字段可省略或填 null |
| `gap_upper_bound_mm`、`violation_proven` | 仅扣除已知损失得到最坏间距的上界。如果此上界已不大于零或低于已知要求，现有数据已足以拒绝。false 仍可能缺参 |

支持数值绝对值至 10⁶ mm，非零输入最小绝对值为 10⁻⁹ mm。沿用其他校核命令的数值输入范围。按接受的十进制数作有理数运算，`exact_nominal_gap_mm` 和 `exact_worst_gap_mm` 以分数字符串给出，显示小数可能有舍入。CLI 限制输入为 1 MiB，拒绝浮点转换改变十进制数值的输入。缺几何、键名未知或重复、区间错序、负预算和非有限数均返回 ERROR / 2。Python 接口对非法输入抛出 ValueError。

只检查一个刚性平移件与两固定挡面。两侧相对截面应持续有横向重叠，挡面限定可用空间。负间距表示越过挡面。中途障碍、任意三维实体、接触力和制动过程本身需另行校核。本工具不核实输入来源，不作制造或安全放行。

## Local replay

Run the commands above at the source root with Python 3.12. Replace the input path with `-` for stdin. The Python API is `from mechrunbook.verification import clearance` followed by `clearance(request)`. The check preserves the supplied travel and changes no CAD or controller settings.

- [Missing budgets](clearance-missing.json) returns FAIL / 1. At the original ±65 mm travel of the [axis example](../sw/axis/stroke.md), the nominal gaps are 6 mm and 0 mm. The upper end touches the stop, so noncontact is already impossible. Both worst gaps remain unknown.
- [Synthetic example](clearance.json) returns PASS / 0. Its lower gap is 1 − 0.1 − 0.2 − 0.3 = 0.4 mm, exactly the positive target. Its upper gap of 2 mm falls to 1.15 mm against a 0.75 mm target. This separate geometry and its assumptions illustrate the calculation only. Supply independently justified values for a real design.

### Inputs and decision

Use a JSON object with integer `schema` equal to 1. Express all distances in mm in the same coordinate frame. Set `moving_mm=[a,b]` at zero displacement, `stops_mm=[L,R]` for the two inward-facing planes, and `travel_mm=[u,v]` for the closed translation interval. Require a<b, L<R and u≤v. The body occupies [a+q,b+q] at displacement q. The two gaps vary linearly with opposite slopes, so their minima are a+u−L and R−b−v.

For each of `lower` and `upper`, supply four nonnegative values. Use `tolerance_mm` for the combined dimensional, assembly and positioning loss, `deflection_mm` for relative deformation, and `overshoot_mm` for outward motion beyond the endpoint including braking overshoot. Bound each loss in the closing direction. Take the three adverse limits together and avoid double counting. Subtract their sum from the nominal gap. Require the remaining gap to be strictly positive and at least `required_gap_mm` on both sides. The reported `margin_mm` subtracts this target from the worst gap. A zero margin alone does not resolve contact.

`nominal_gap_mm` and `nominal_kind` describe the signed nominal minimum as PENETRATION, CONTACT or SEPARATE. For `worst_gap_mm`, `kind` distinguishes PENETRATION, CONTACT, SHORTFALL for an insufficient positive gap, CLEAR for a positive gap meeting the target and INCOMPLETE when classification needs more data.

Omit a side object or omit individual unknown fields or mark them null. Use explicit zero only when justified. Any omission produces FAIL / 1 with `budget_complete=false` and a `missing` list. An unknown loss leaves the worst gap null. Any missing term leaves the margin null. Subtracting only known losses gives `gap_upper_bound_mm`, an upper bound on the worst gap. If this bound is nonpositive or below the known target, `violation_proven` is true. A false value can still indicate incomplete information.

Input magnitudes are limited to 10⁶ mm, with a minimum nonzero magnitude of 10⁻⁹ mm. Decisions use rational arithmetic on accepted decimal values. For reproducible comparisons, read the fraction strings `exact_nominal_gap_mm` and `exact_worst_gap_mm`. Displayed decimals may round. The CLI accepts up to 1 MiB and rejects decimal values that change on float conversion. Missing geometry, unknown or duplicate keys, invalid intervals, negative budgets and nonfinite values return ERROR / 2. Invalid Python inputs raise ValueError.

Scope is a single translating body between two fixed planes with transverse overlap at the relevant faces. Negative clearance indicates crossing a limiting plane. Internal obstacles, general 3D shapes, contact loads and the braking dynamics themselves require separate analysis. Input sources are unverified. No result grants production or safety approval.
