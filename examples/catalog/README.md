# 六类目录件选型 / Catalog review

[示例数据 / Example](cell.json) 为完全合成的输送和气动分选单元。All part names, sources and values in this example are fictional. The reserved URL and demonstration digest are placeholders.

```sh
python -B -m mechrunbook catalog tools
python -B -m mechrunbook catalog review examples/catalog/cell.json
```

```python
import json
from pathlib import Path
from mechrunbook.catalog import review

spec = json.loads(Path("examples/catalog/cell.json").read_bytes())
result = review(spec)
assert result["status"] == "UNVERIFIED"
assert result["technical_matches"] == ["A+B+C+D+E+F", "A+B+C2+D+E+F"]
assert result["bom"][2]["qty"] == 2
```

## 如何读结果

示例采用假设工况与虚构目录。两组满足已列功能条件，课设按复杂度选用 C，C2 为替代。整体仍为 UNVERIFIED，退出码 3。将 `drive.tangential_N` 改为 200，所需扭矩变为 12 N·m，超过 8 N·m 可用扭矩，两组均 FAIL，退出 1。删除 C 的 `dynamic`，只保留 C2 进入技术匹配列表。把负载单位误写为 W，输入错误，退出 2。工具目录或完整通过退出 0。命令行输入 `-` 可读取标准输入。

* `candidates` 保留原值、原单位、换算倍率、归一量、逐项来源及缺项。`combinations` 给出每组的件号、核算、中间值、失败与待核项。上限的裕量为上限减实际，下限相反，相等匹配的偏差为负绝对值。已知超限或错配优先于缺项。总筛查有一组通过即 PASS，否则有待核项则 UNVERIFIED，其余为 FAIL。
* `technical_reference` 为条件匹配中复杂度之和最低者，同分按组合 ID 排序。`technical_alternatives` 列出当前 BOM 之外的技术候选。`recommended` 与 `alternatives` 按所选模式排序。无完整工程报价时只提供技术参考，`bom_for` 标识 BOM 对应组合。未形成技术匹配时不填 BOM。每组含电机和减速机各一、两套相同轴承、一个滑块和一条导轨、一个气缸、规定数量的同规格螺钉。滑块与导轨在同一行，导轨有单独型号与数量。
* 课设模式完全忽略 `prices`。工程模式须工况和入选资料为 documented，`gates.safety` 与 `gates.manufacturing` 均有来源且为 PASS，才评估完整报价。门槛可为 null 或含 `status`、`source` 的对象。明确否决禁止推荐。报价沿用[轴承示例](../verification/bearings.json)的 `prices` 结构，每条 `id` 指向候选件，导轨报价覆盖滑块与指定导轨。只合计同币种、有效期内、数量与交期满足且有记录的完整组合，按最小货币单位合计排序。结果无采购、制造或安全授权。

## 数据与计算范围

`schema=1`。按示例填写 `duty`，字段后缀表明单位。`sources` 以资料 ID 为键，记录厂商、标题、HTTPS 链接、页码或定位、访问日、原文件 SHA-256 与依据类型。日期采用 YYYY-MM-DD，不晚于 `as_of`。每件给出型号、厂商、ID、种类、复杂度 1 至 100、接口、额定点和主资料 ID。可加 `references`、`notes`。数值记录含 `value`、`unit`，可用 `source` 覆盖默认来源。用 `catalog tools` 查字段和允许换算。缺少依据应留空或填 null，缺证会阻止该组合技术通过。工具只检查资料字段与内部一致性，原始文档、摘要、转录和适用工况须独立核实。最多 128 个候选件，2048 种组合。

| 部位 | 计算及边界 |
| --- | --- |
| 电机和减速机 | 同厂商且组合表电机型号一致，核相数、电压、频率、轴径和额定输出转速。仅同步转速时 `speed_basis=synchronous`，实际带载速度待验。扭矩为 100 N × 0.05 m × 1.2 = 6 N·m，电机需求约 54.98 W。效率取设计与已给目录值中较小者。可选 `radial_N`、`axial_N` 须对应目录给定作用点。 |
| 轴承 | 直接联轴，按单个轴承最坏径向力核静载、转速、装配肩、圆角、密封及游隙。球轴承基本寿命为一百万转乘以降额动态额定载荷与径向力之比的三次方。超出半动态额定值或静额定值时暂停寿命外推。 |
| 滚珠导轨 | 单块水平载荷，径向寿命按目录基准里程乘以降额动态额定载荷与等效载荷之比的三次方。静力矩分轴验算。可给 `block_length_max_mm` 和气缸 `stroke_max_mm` 的绝对上限。往返里程为 2 × 81 × 1000000 mm = 162 km，轨长至少 72 + 81 + 2 × 20 = 193 mm。 |
| 双作用气缸 | 同时检查安装型式、可选孔距 `mount_pitch_mm`、行程、压力与速度上下界。推拉力采用缸径和杆径计算的压强乘有效面积，与目录力按压力线性折算值取小，再降额。末端动能用全部运动质量计算，4 kg × (0.25 m/s)² ÷ 2 = 0.125 J，对比降额缓冲能力。 |
| 滑块连接螺钉 | 核规格、螺距、等级、孔深。啮合等于螺钉长度减夹持厚度，可选对称偏差 `length_tolerance_mm` 与 `grip_tolerance_mm` 相加。例中为 9.7 至 10.3 mm。预紧力加外分离力均分值，按降额抗拉下限和安全系数筛查，有数据再核屈服。剩余总夹紧力乘摩擦系数和降额系数核抗滑。 |

`derate` 为保留比例，大于 0 且不大于 1。以上仅筛查给定稳态工况。另核起停、转差、温升、润滑、联合力矩与偏载、安装精度、实测游隙、气路与侧载、螺纹脱扣、疲劳及拧紧工艺。理论额定寿命不能代替现场寿命。

## English reference

Run the commands above, or pass `-` to read JSON from stdin. This sample gives two conditional matches and exits 3 because its catalog and loads are assumed. Course mode selects C by summed complexity, with C2 as an alternative. At 200 N tangential force both combinations need 12 N·m against an 8 N·m limit and exit 1. Removing C's dynamic rating leaves only C2 eligible. A load in W is an input error and exits 2. Tools or full success exit 0.

Use schema 1 and follow the example for duty values and units. Each source records the manufacturer, title, HTTPS URL, page or locator, access date, original content digest and basis. Use ISO calendar dates up to the review date. Each card identifies a unique maker and model, part ID, kind, complexity from 1 to 100, interfaces, ratings and source. It can also cite supplementary references and notes. Retain the original value and unit for each rating and optionally override its source. Use `catalog tools` for supported fields and conversions. Missing facts may be omitted or null. A missing rating, reference or evidence field keeps the affected combination unverified. Catalog transcription, conditions and file digests require independent confirmation. Maximum 128 cards and 2048 combinations.

* A combination links one AC motor to its specified gearhead and a directly coupled roller on two identical bearings. The motor model and maker must match the pair table. Check supply, speed, shaft and capacity at one operating point. A synchronous speed alone leaves loaded speed open. At 70 rpm, 6 N·m and 80% efficiency, motor demand is 54.98 W. Optional shaft radial and axial forces must apply at the documented point.
* Apply retained capacity factors in (0,1]. Bearing life uses one million revolutions times the cubed ratio of derated dynamic rating to the worst radial load per bearing. Suppress extrapolation above half the derated dynamic rating or above the derated static rating. The single ball guide uses the cited base distance and factored radial load, with separate static moment limits. At maximum stroke 81 mm, a million round trips cover 162 km. With a 72 mm maximum block and two 20 mm margins the rail needs 193 mm.
* Check mounting style and optional square pitch, stroke, pressure and velocity. Calculate extend and retract areas separately. Limit theoretical force by any supplied table values scaled to working pressure, then derate. Compare kinetic energy of all moving mass with derated cushioning energy. Check carriage screw grade, thread, pitch and tapped depth. Apply the sum of symmetric length and grip tolerances to the nominal engagement. The sample range is 9.7 to 10.3 mm. Check tension including preload and the per-screw share of separating load. Slip capacity is remaining clamp times friction times the retained fraction.
* Inspect each candidate's conversions and each combination's checks, margins, failures and pending evidence. A known failure takes precedence over a missing check. A technical match enables a reference BOM. Its guide line includes the designated rail. Use `bom_for` to trace selection and `technical_alternatives` for other matches. Course mode disregards prices. Engineering cost requires documented inputs, passed safety and manufacturing gates and complete documented quotes in one currency, valid at review time, within stock and lead limits. Use the quote format in the linked bearing example, with a single combined block and rail quote. Rank eligible sets by totals in minor currency units. The result authorizes no order or release.
* Review acceleration, slip, heat, lubrication, combined loads, mounting, residual clearance, air supply, side loads, thread stripping, fatigue and installation separately. Basic rating life is a calculation under stated assumptions. No installed service life has been verified.
