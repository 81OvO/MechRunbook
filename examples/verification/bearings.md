# 两端同型径向轴承 · Identical radial bearings at both supports

~~~sh
python -B -m mechrunbook verification bearings examples/verification/bearings.json
python -B -m mechrunbook.verification tools
python -B -S -m unittest tests.test_bearings
~~~

~~~python
import json
from pathlib import Path
from mechrunbook.verification import bearings

spec = json.loads(Path("examples/verification/bearings.json").read_bytes())
r = bearings(spec)
print(r["technical_matches"], r["recommended"], r["status"])
spec["mode"] = "course"
r = bearings(spec)
print(r["recommended"], r["alternatives"], r["status"])
~~~

## 中文

[合成输入](bearings.json) 没有实际供应商或报价。工程模式下 A、B 均匹配，C 外径为 56 mm，超过所需的 50 mm。没有有效报价，故无工程推荐。课设模式选复杂度较低的 B，A 为可替代型号。两次结果均因假设保留 UNVERIFIED。示例载荷包络取偏载左端的 420 N，寿命包络取居中工况的 1,000 万转。

**适用条件**

每个支承各用一个相同型号的单列深沟球轴承，内圈旋转，脂润滑，纯径向稳态载荷。嵌入 [span 原始输入](span.md) 后重新计算支承反力，正常工作转速由 requirements.rpm 给出，每转一个弯曲循环。每一工况是独立方案，两端及全部工况分别取最大反力和最长需求寿命，保守组合后校核每只轴承。基本额定寿命 L10 对应单只轴承群体的 90% 可靠度。未计算整机联合可靠度、累积损伤、冲击、轴向载荷、最小载荷、温升、润滑寿命、污染、配合后的剩余游隙及局部接触。复核实际工况是否适合基本额定寿命公式。

按 [JTEKT 5-2-2 基本额定寿命](https://www.jtekt.co.jp/products/bearing/en/support/bearing-knowledge/5-2000.html) 设置保守的重载边界。若 P > 0.5 C 或 P > C₀，接触面可能发生塑性变形。此时 domain_issues 标记超界原因，L10_cycles、L10_hours 及寿命判据均为 null。没有其他已知不匹配时该型号为 UNVERIFIED，静载或接口等独立判据不通过仍为 FAIL。两个边界均含等号，缺任一额定值也不计算寿命。实际选型应核对具体厂家的限制，并按型号与工况另查防止轻载打滑所需的最小载荷。

**目录和接口**

- 每个品牌和完整型号只建一个候选，1 至 128 个。固定 id，按非报价因素填写正整数 complexity。将至多 32 份同款来源列入 records，填写 basis、HTTPS 网址、查阅日、表格定位、摘要及单位。查阅日不晚于 as_of，日期用 YYYY-MM-DD。统一转换成 mm、N、rpm，units 填 mm,N,rpm。注明原值、单位转换、适用条件和可复查位置。来源事实由外部人员核对，工具不联网。含假设的组填 assumed，有充分依据时填 documented。
- sources 将每项参数映射到从 0 开始的记录下标。缺参数可省略或填 null。同款来源可互补，冲突值不取平均。缺来源字段的记录不能用来否决或批准候选。独立可证的不匹配仍判 FAIL。missing、conflicts 和 failed 分别记录资料缺口、矛盾和未通过判据。
- 轴承 d 直接匹配轴径。D、B 与固定座孔和安装宽度相等。轴肩直径 da、座肩孔径 Da、两侧最大圆角 ra 须满足下表，设计几何须 d < da < Da < D。防护形式按 requirements.protection 允许列表逐字匹配，普通径向游隙标记 CN。名义安装尺寸不能代替公差、接触面或装配空间校核。

**决策与退出码**

- technical_matches 列出轴承自身通过数值判据的标识。上游轴与立柱的筛选未通过时不作推荐。screening_status 表示整体数值初筛。某候选资料不全或相互矛盾时不入选，保留其他可选型号。全部明确失配或上游失败时为 FAIL（1）。证据不足、判据不适用、所选方案仍含假设、工程无有效报价时为 UNVERIFIED（3）。无上述问题则为 PASS（0）。非法输入为 ERROR（2）。任何推荐仅供复查，不批准采购、制造或安全放行。
- 工程模式可省略 prices，缺价不能入选。提供时指定同一结算币种、最大交期天数和 quotes，每个候选至多一份。下表给出字段。只比较技术筛选通过、报价依据充分、在有效期内且按时可供两件的同币种报价。总额为两倍含全部费用的单价。课设模式在筛选前丢弃顶层 prices，按复杂度升序。两种模式主指标同值按固定 id 升序，ties 列出最优并列组（含首选），alternatives 按顺序列出其余可选项。

## Checks · 判据

| Check · 核验 | Condition · 条件 |
| --- | --- |
| Design load and required revolutions · 设计载荷与需求转数 | P = max(R_left, R_right) across all duties, N = max(cycles) |
| High-load applicability · 重载适用范围 | 2P ≤ C_N and P ≤ C0_N |
| Basic rating life · 基本额定寿命 | L10_cycles = 10⁶ (C_N / P)³ ≥ N, L10_hours = L10_cycles / (60 rpm) |
| Static safety · 静载安全系数 | C0_N / P ≥ requirements.static_factor |
| Speed · 转速 | requirements.rpm ≤ grease_rpm |
| Abutments and fillets · 挡肩与圆角 | da_min_mm ≤ da_mm ≤ da_max_mm, Da_mm ≤ Da_max_mm, ra_mm ≤ ra_max_mm |

| Engineering quote fields · 工程报价字段 | Required evidence · 所需依据 |
| --- | --- |
| id, basis, source | Candidate id, documented basis, traceable offer and supply reference · 候选标识、已记录依据、可定位的报价及供货凭证 |
| issued, valid_until | issued ≤ as_of ≤ valid_until, inclusive · 有效期含首尾日 |
| currency, unit_minor | Three uppercase currency letters matching prices.currency, positive integer all-in minor units per piece · 同币种三位大写代码、含全部费用的单件最小货币单位正整数 |
| available, lead_days | At least two units within prices.max_lead_days, whole counts and days · 数量与交期均为整数，期限内至少两件 |

## English

The [synthetic example](bearings.json) contains fictional data. A and B match. C has a 56 mm outside diameter against a required 50 mm. Engineering mode has no eligible quote and makes no recommendation. Course mode picks the simpler B, with A as the alternative. Assumptions keep both results UNVERIFIED. The envelope combines 420 N on the left in the offset case with 10 million revolutions in the center case.

**Scope**

Use one identical single-row deep groove ball bearing per support. Assume rotating inner rings, grease lubrication and steady pure radial load. Supply the original [span request](span.md) for recomputation. Each rotation gives one bending cycle at requirements.rpm. Duties are independent alternatives. Combine the greatest reaction at either end with the longest duty as a conservative envelope for each bearing. Basic rating life L10 corresponds to 90% reliability for an individual bearing population. Confirm applicability separately. Exclusions include system reliability, cumulative damage, shocks, thrust, minimum load, heat, grease life, contamination, mounted residual clearance and local contact.

The conservative high-load limits follow [JTEKT section 5-2-2 on basic rating life](https://www.jtekt.co.jp/products/bearing/en/support/bearing-knowledge/5-2000.html). When P > 0.5 C or P > C₀, permanent contact deformation may invalidate the life estimate. The candidate then reports domain_issues and null values for L10_cycles, L10_hours and the life check. Its status is UNVERIFIED unless an independent check such as static safety or mounting fails. Equality is within both limits. Missing either rating also prevents a life calculation. Confirm the actual manufacturer's restrictions and check the minimum load needed to avoid skidding for the specific bearing and duty.

**Evidence and interfaces**

- Enter 1–128 candidates with stable IDs and positive integer complexity scores independent of commercial terms. Group up to 32 records under each distinct brand and full designation. Supply an HTTPS URL, access date no later than as_of, table locator, summary and units. Use YYYY-MM-DD. Normalize values to mm,N,rpm and state original units, conversions and applicable conditions. Declare assumed for any assumption and documented only for supported data. The tool runs offline and cannot authenticate evidence.
- Each sources entry lists zero-based record indices. Omit missing properties or use null. Complementary records can fill gaps. Conflicting values remain unresolved. Records lacking source metadata cannot establish compliance or rejection. Independent known mismatches still fail. Inspect missing, conflicts and failed separately.
- Bore d must equal shaft diameter. D and B must match the housing bore and mounting width exactly. Use d < da < Da < D and the tabulated limits for shaft shoulder, housing abutment opening and maximum fillet on either side. Match the allowed protection labels exactly and require CN normal radial clearance. Check fits, contact surfaces and installation space separately.

**Selection and exit codes**

- technical_matches reports bearing-only numerical matches. An upstream span failure or unsupported domain blocks recommendation. screening_status covers the combined numerical screen. Missing or contradictory data block the affected candidate. An upstream failure or rejection of every candidate gives FAIL (1). Insufficient coverage, assumptions in the selected design or no eligible engineering quote give UNVERIFIED (3). Otherwise the result is PASS (0). Invalid input gives ERROR (2). No result authorizes purchasing, manufacturing or safety release.
- In engineering mode, prices is optional. Omit unavailable offers. Only technically eligible parts with documented, current, same-currency offers for two pieces delivered within the deadline compete. Enter at most one quote per candidate using the fields above. Minimize twice the all-in unit amount. Course mode discards top-level prices before screening and minimizes complexity. Both break ties by ascending id. ties includes all joint winners, including the first. alternatives lists the remaining eligible options in order.
