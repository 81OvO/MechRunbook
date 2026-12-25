# 单支承的配合与制造审查 · Bearing support manufacturing review

~~~sh
python -B -m mechrunbook manufacture fit examples/manufacture/fit.json
python -B -m mechrunbook manufacture tools
python -B -S -m unittest tests.test_fit
~~~

~~~python
import json
from pathlib import Path
from mechrunbook.manufacture import fit

spec = json.loads(Path("examples/manufacture/fit.json").read_bytes())
r = fit(spec)
print(r["status"], r["fits"], r["stack"]["min_mm"])
spec["stack"]["terms"][0]["nominal_mm"] = 18.14
r = fit(spec)
print(r["nominal_status"], r["status"], r["failed"])
~~~

## 中文

[合成示例](fit.json) 审查一对同型轴承中的一个支承。先用嵌套的 [轴承选型原始输入](../verification/bearings.md) 复算轴、立柱与候选。candidate_id 可以指定技术匹配的备选型号。上游筛选未通过或所指定型号未匹配时，stop 为 upstream，下游停算。课设在数值转换前删除嵌套的 prices，工程缺有效报价仍允许技术复算，整体保持 UNVERIFIED。

**输入依据与尺寸**

- 顶层 source 描述设计限值、配合要求和通道测量依据。rings 记录所选型号的轴承公差依据。每个加工面需有工序、能力与来源。上述分组分别填写 basis，有任一假设就填 assumed，有完整依据才填 documented。各组的假设在 assumptions 中列出，上游证据保留在 bearings 中。工具无法核实凭证真伪。
- 轴承内径 d、外径 D、宽度 B 取所选型号的名义值。轴与孔基准取 d、D，轴肩直径 da、座肩开口 Da、两侧最大圆角半径 ra 取上游 requirements。此处 ra 是半径，表面粗糙度 Ra 用 max_ra_um 和工序 ra_um 表示。
- 名义尺寸、配合与尺寸链限值和空间量用 mm。lower_um 与 upper_um 为带符号的下、上偏差，单位 µm，前者须小于后者。两者可以同号。数值计算和闭边界比较以输入十进制的有理数进行，最后转换成显示值。轴肩和座肩同时满足目录限制，最坏组合下两者仍须保持正的挡肩高度，且 da 的最大值小于 Da 的最小值。
- 工序 tolerance_um 为能稳定达到的最小公差全宽，须不大于图样公差全宽。工序 ra_um 为保证的粗糙度上限，须不大于 max_ra_um。工序能力按各面独立判断，需外部核实材料、装夹、尺寸范围、目标中心位置、量具能力和批量稳定性。

**判定与复算**

配合以直径差计，正为间隙，负为过盈，零为恰好接触。stack.sign_B 令轴承宽度只计一次。另加 1 至 128 个不同的独立尺寸项，id 不允许 B，不区分大小写，sign 取整数 1 或 −1。负号项在求最小值时取上极限，求最大值时取下极限。示例取座深减盖伸入量再减轴承宽度。极限配合及尺寸链均须完全落入指定闭区间。

installation 和 maintenance 各按同轴直线运动的最坏圆柱包络检查。passage_min_mm 为全路径最小自由通道直径，不含设计配合的座孔本身。available_min_mm 是最小轴向净空。工具与轴承沿轴线串接，stroke_mm 为所需平移行程，另计偏心上限和预留余量。各参数须按实际动作取值。未验证工具抓取、力传递、压装力、倾斜或任意三维干涉。

nominal_status 单独比较基本尺寸的几何结果，单向偏差可使基本尺寸落在实际区间外。screening_status 按极限尺寸、工序及通道共同判定。数值通过且依据齐全为 PASS（0）。检测到不合格为 FAIL（1），非法输入为 ERROR（2），证据不足为 UNVERIFIED（3）。本例依据是假设，返回 3。将座深改为 18.14 mm 后名义间隙为 0.14 mm，最小值 0.095 mm 低于 0.1 mm 下限，返回 1。未核实形位误差、温差变形、装后游隙和现场实测，不作放行。

## Equations and synthetic results · 计算式与合成结果

| Item · 项目 | Calculation · 计算 | Result · 结果 |
| --- | --- | --- |
| Limit size · 极限尺寸 | nominal_mm + deviation_um / 1000 | B = 13.9…14 mm |
| Shaft fit · 轴配合 | d − shaft | −0.018…−0.001 mm |
| Housing fit · 孔配合 | housing − D | 0…0.032 mm |
| Axial stack · 轴向尺寸链 | sign_B × B + Σ(sign × size) | 0.155…0.345 mm |
| Required passage diameter · 所需通道直径 | max(tool_max_mm, D_high) + 2 × (eccentricity_mm + radial_margin_mm) | 51.5 / 55.5 mm |
| Required axial space · 所需轴向空间 | tool_length_max_mm + B_high + stroke_mm + axial_margin_mm | 90 / 90 mm |
| Radial surplus · 单边径向剩余量 | (passage_min_mm − required_diameter_mm) / 2 | 0.25 / 0.25 mm |
| Axial surplus · 轴向剩余量 | available_min_mm − required_length_mm | 1 / 2 mm |

Paired results give installation first, then maintenance. 双值依次为装入和维护。

## English

The [synthetic request](fit.json) checks one support of an identical bearing pair. It first recomputes shaft, posts and candidates from the [original bearing request](../verification/bearings.md). candidate_id may identify a technically matching alternative. Failed or incomplete upstream screening or an ineligible part stops the review with stop set to upstream. Course mode discards nested prices before numeric conversion. Engineering mode still permits technical checks without an eligible offer and keeps the overall result UNVERIFIED.

**Inputs and evidence**

- The top-level source covers interface targets, limits and access measurements. Supply separate evidence for ring tolerances and each operation. Set basis to assumed for any group containing an assumption, or documented when supported. See assumptions for this review and bearings for upstream evidence. The tool cannot authenticate records.
- Bore d, outside diameter D and width B come from the chosen candidate. Shaft and housing basic sizes inherit d and D. The shaft shoulder diameter da, housing opening Da and common maximum fillet radius ra inherit the upstream requirements. The radius ra is distinct from surface roughness Ra, specified by max_ra_um and process ra_um.
- Use mm for basic dimensions, fits, stack limits and access. lower_um and upper_um are signed deviations in µm, strictly increasing and possibly of the same sign. Fractions preserve input decimals through limit comparisons before display conversion. Both abutments must meet catalog limits and retain positive shoulder heights at worst case. The largest da must remain below the smallest Da.
- Process tolerance_um is the narrowest reliably achievable full width. It must fit within the drawing tolerance width. Guaranteed roughness ra_um must not exceed max_ra_um. Verify material, fixturing, size range, centering, measurement capability and production stability separately.

**Decision and reproduction**

Diametral differences are positive for clearance, negative for interference and zero for contact. Include the bearing width once via stack.sign_B and add 1–128 independent terms with unique case-insensitive IDs other than B. Use integer signs 1 or −1. Subtracted terms contribute their upper endpoints to the minimum and their lower endpoints to the maximum. The example subtracts cover projection and bearing width from housing depth. Each complete interval must lie within its inclusive limits.

Check installation and maintenance separately using straight coaxial cylindrical envelopes. passage_min_mm is the smallest free opening over the path, excluding the intentional seat fit. available_min_mm is minimum axial clearance. The tool and bearing are in series. Enter required travel as stroke_mm along with eccentricity and reserved margins. Verify the actual motion separately, including grip, load paths, pressing force, tilt and general 3D interference.

nominal_status reports geometry at basic sizes, which can lie outside a unilateral tolerance band. screening_status uses worst-case geometry, process capability and access. PASS (0) requires sufficient evidence. A known violation gives FAIL (1), invalid input ERROR (2), insufficient evidence UNVERIFIED (3). Assumptions keep the example at 3. Changing depth to 18.14 mm gives a nominal 0.14 mm gap but a minimum of 0.095 mm below the 0.1 mm limit, hence exit 1. Exclusions include form and position errors, thermal changes, mounted internal clearance and field measurements. No result authorizes release.
