# 标准件、替代与到厂成本 / Component substitution and delivered cost

[批量夹具](batch.json)和[加工超差](rejected.json)的零件、工况、文档与报价均为自造数据。项目中应保留自己的原件与独立复核记录。All parts, duties, sources and offers in the [batch](batch.json) and [rejection](rejected.json) examples are fictional. Retain your own originals and independent review records.

~~~sh
python -B -m mechrunbook supply tools
python -B -m mechrunbook supply review examples/supply/batch.json
python -B -m mechrunbook supply review examples/supply/rejected.json
~~~

~~~python
import json
from copy import deepcopy
from pathlib import Path
from mechrunbook.supply import review, review_pins, specification_sha256, tools

spec = json.loads(Path("examples/supply/batch.json").read_bytes())
trial = review(spec)
assert trial["status"] == "UNVERIFIED"
assert trial["pricing_status"] == "SIMULATED"
assert trial["recommended"] is None
assert trial["bom_for"].startswith("D2+G2+")
assert trial["total_minor"] == 67756
assert trial["arrival"] == "2025-03-23"
course = dict(spec, mode="course")
simple = review(course)
assert simple["recommended"].startswith("D1+G1+")
assert "total_minor" not in simple
late = deepcopy(spec)
late["prices"]["need_by"] = "2025-03-20"
assert "total_minor" not in review(late)
assert specification_sha256(spec["candidates"][0]) == spec["prices"]["quotes"][0]["specification_sha256"]
assert len(tools()["kinds"]) == 8
~~~

## 中文

### 从任务到可比方案

用 `supply tools` 查看各类接口、工况字段和单位。命令行读取文件或标准输入 -，可给 --expect-sha256 HEX 校验原始字节，可给 --package DIR 读取本机原件。不联网，不改写原件。Python 对应 review(spec, package=folder)。退出码 0 表示工具发现或限定范围内通过，1 表示技术或硬条件失败，2 表示输入或执行错误，3 表示待核。两例依次退出 3 和 1。

1. 用 [catalog](../catalog/README.md) 复核原目录组合，需要时用 [knowledge](../knowledge/README.md) 留存引用。此处另提供安装接口、材料、工艺与采购条款。将设计 BOM 的每机数量写入 lines[].qty，在 builds 给整机数。保留行号与设计版次，在 scope 指明任务、工况和版本。每个选择引用唯一的厂商与型号组合，重复使用同件时沿用同一 ID。
2. 按 lines 指定 kind、choices、duty 和 interfaces。额定值带 value、unit 和可选 source，保留原值、倍率和换算值。沿用 [catalog 的单位表](../../mechrunbook/catalog/spec.py)。每个接口必须给定目标或在 links、trains 中连接。links 比较实际入选件的接口代号，trains 限定一对一的驱动与传动，并回算输入转速和扭矩。未声明的耦合由设计者另核。最多 64 行、256 个候选、每行 32 选项、2,048 个组合。
3. 读取 screens 中每行的单件检查，再读 combinations 中的配对检查。failed 是已知否决，missing 是未决项，assumptions 是假设依据。失配或超限优先。无资料留缺项，未检索到候选填空 choices。技术参考 technical_reference 按复杂度之和与组合 ID 排序。配对错位、超过额定点、制造超差均会被排除。D3 的单件额定值达到本行目标，但经传动需要 0.5 N·m，降额后仅余 0.27 N·m。
4. 工程模式要求任务来源和 safety、manufacturing 两个门槛都有依据。明确 FAIL 否决，缺项或 UNVERIFIED 阻断计价。仅有假设时可演算，输出 SIMULATED，recommended 为空。只有在已核依据和完整供货条件下才按总价、到货日、复杂度与 ID 排序。all_matches_priced 仅在全部技术匹配都有已核完整报价时为真。缺价保留技术参考，核对 bom_basis 和 bom_for。局部 PASS 不构成采购、制造或安全授权。
5. 课设模式在数值转换和业务校验前丢弃整个 prices，包括商业证据，避免将价格和交期带入报告、引用摘要和排序。课设 CLI 的 request_sha256 使用剔除后 JSON 的规范摘要，工程 CLI 使用输入文件摘要。两者的 --expect-sha256 都核原文件。通过硬条件的课设方案依复杂度和 ID 排序。假设方案可作课设选择，结论仍待核。

### 计算范围

| 类别 | 判据与限制 |
| --- | --- |
| drive、transmission | 额定点以指定电压、转矩、转速与降额率核算。传动输入转速为输出转速乘速比，扭矩为输出扭矩除以速比和工作效率。峰值、制动扭矩与最高效率单列，不能替代连续额定值。 |
| support | 纯径向球轴承。以降额基本动载 C、等效径向载荷 P 和转速 n 计算 L10 小时数 (C/P)³×10⁶/(60n)，另核静载与转速。关节轴承和复合载荷需另算。 |
| pneumatic、hydraulic | 核工作压力、速度、行程和额定力上限。以 MPa 乘 mm² 和效率估算伸出力，回程扣除杆面积。也可成组填 force_pressure、force_extend、force_retract 代替几何力，须与工况压力相同，再乘效率。另核限力、缓冲、流量和动态载荷。 |
| fastener | 核螺纹和等级，长度减夹持厚度应在啮合范围内，保证应力乘应力面积应覆盖含安全系数的拉力。另核拧紧、滑移、剥扣和疲劳。 |
| material、process | 核坯料长宽、厚度、屈服下限与加工包络和误差。可限定材料数据厚度分组 (thickness_above, thickness_through]。工艺能力、焊接资格、批次证书与实测仍须查证。 |

### 本地证据

sources 和 prices.sources 分别索引技术与商业记录。按示例填厂商或出具方 maker、标题、版本、页码、适用条件、来源、查阅日、有效起止和 scope。日期按 YYYY-MM-DD 双端含当日。若采用内部复核截止日期，应在 conditions 标明依据。适用性与实际时效需人工确认。缺少依据留空或 null，示例 assumed 仅用于训练。

documented 另需 filename、原文件 sha256、原文短引 excerpt 和 review_sha256。二进制原件另配经核的 UTF-8 页文本 extract 及 extract_sha256。文件名限证据目录下单个常规文件，累计读取上限 128 MiB。工具核对文件摘要、原文短引和复核摘要，无法鉴别文件真伪或自动证明提取与转录无误。先由复核人校读，分别用 review_pins(spec) 和 review_pins(spec, commercial=True) 计算每条记录的复核摘要，与依据共同保留。重新核查后才能更新摘要。换件、改载、更改门槛或报价会使相应旧摘要失效。报价的 specification_sha256 用 specification_sha256(card) 固定型号、接口与额定值。每份报价的 source 指向卖方证据。

### 数量和总额

每行的净量为 qty × builds + spares，毛量为净量除以 (1 − loss_bps / 10000) 向上取整，再按同件合并。每 SKU 独立发货，总量至少满足毛量和 minimum，按 pack 整包进位。仅在 max_extra 明确允许、库存满足时考虑多购。tiers 按 from_qty 递增，适用阶梯单价覆盖全部订量。例中两行紧固件合计安装 18 件、备品 1 件、损耗 1 件，毛量 20 件。允许多购 4 件后选 24 件，每件 65 分。货值 1,560 分、关税 39 分、运费 115 分、税 86 分，该行共 1,800 分。

货币用单一 currency 的整数最小单位。关税基数为货值。货值、关税、setup_minor、freight_minor 之和为税基。两次按万分率分别四舍五入。零收费也要明填。不同币种、收货地、规格错配，报价在下单日无效，库存不足或超期均不参与计价。到货日为 as_of 加门到门日历天数 lead_days，整组日期取并行订单最晚到货日。各件独立择一供应商，未考虑拼单运费、分批采购、汇率和串行工艺排程。零件或条款缺证时检查 missing_terms、order_reviews 和每组 supply.missing，禁止将缺项计作零元。

## English

### Review a build

Use supply tools for mandatory ports, duty fields and units. Read a file or stdin (-) with supply review. --expect-sha256 HEX checks the original bytes. --package DIR points to local evidence files. The API is review(spec, package=folder). The tool makes no web requests or changes to the originals. Exit codes are 0 for discovery or a scoped pass, 1 for a failed criterion, 2 for bad input or execution error and 3 for unresolved evidence. The two examples exit with 3 and 1.

1. Use [catalog](../catalog/README.md) for the original component checks and [knowledge](../knowledge/README.md) for citations. Bring per-machine quantities into lines[].qty and machine count into builds. Retain the design line IDs. Identify the revision and operating conditions in scope. Repeated uses of the same maker and model share one candidate ID.
2. Each line declares its family, choices, duty and fixed interface targets. Ratings carry original value, unit and optional source, using the [catalog conversions](../../mechrunbook/catalog/spec.py). Fix each required port or join it through links or trains. Links compare actual selected interface codes. Trains pair one drive per transmission and recompute the drive duty. Check any undeclared coupling separately. Limits are 64 lines, 256 candidates, 32 choices per line and 2,048 combinations.
3. Read screens for individual checks, combinations for pairings, failed for known rejection, missing for gaps and assumptions for hypothetical evidence. A known violation takes priority. Leave unavailable ratings absent and use empty choices for a missing family. The technical_reference minimizes summed line complexity, then combination ID. D3 meets the local motor duty but the transmission needs 0.5 N·m at the input, above its derated 0.27 N·m.
4. Engineering mode requires evidence for the brief and both safety and manufacturing gates. FAIL vetoes a choice. Open gates block pricing. Assumed data allow an illustrative calculation with SIMULATED and no recommended order. Supported complete sets rank by total, arrival, complexity and ID. all_matches_priced reports whether all technical matches have complete reviewed supply. Inspect bom_for and bom_basis before using a BOM. A scoped PASS gives no procurement, manufacturing or safety authorization.
5. Course mode discards the entire prices branch, including commercial evidence, before numeric conversion or domain validation. The course CLI request_sha256 covers the remaining canonical JSON. Engineering uses the input byte digest. Both modes check --expect-sha256 against raw bytes. Rank by summed complexity and ID only. An assumed selection remains UNVERIFIED.

### Technical limits

| Families | Scope |
| --- | --- |
| drive, transmission | Compare voltage, derated continuous torque and speed at the stated operating point. Required input speed equals output speed times ratio. Input torque equals output torque divided by ratio and working efficiency. Peak torque, brake holding torque and maximum efficiency remain separate. |
| support | Radial ball bearing basic life in hours is (C/P)³ × 10⁶/(60n) with derated dynamic capacity C, radial equivalent load P and rpm n. Also check static load and speed. Rod ends and combined loads need separate analysis. |
| pneumatic, hydraulic | Check pressure, speed range, stroke and rated load limit. Multiply MPa by piston area in mm² and efficiency, subtracting rod area on return. A complete force_pressure, force_extend, force_retract group can replace geometry at the same pressure. Apply efficiency once. Verify pressure limiting, cushioning, flow and dynamics separately. |
| fastener | Check thread, grade and engagement after subtracting grip. Proof stress times stress area must cover factored tension. Verify tightening, slip, thread stripping and fatigue separately. |
| material, process | Check blank dimensions, minimum yield, machine envelope and maximum process error. A material range may specify (thickness_above, thickness_through]. Verify process qualification, welding, batch certificates and measurements independently. |

### Local evidence

Keep technical sources and commercial prices.sources separate. Each entry gives maker or issuer, title, version, page, conditions, origin, access date, validity interval and scope. Use inclusive YYYY-MM-DD dates. Identify any internal review cutoff in conditions. Check applicability and continued validity independently. Leave gaps absent or null. The assumed examples are for instruction.

Each documented entry adds filename, raw sha256, a short verbatim excerpt and review_sha256. Binary originals need a checked UTF-8 page extract with its extract_sha256. Use simple filenames directly under the evidence directory. The aggregate read limit is 128 MiB. Digest and excerpt checks cannot authenticate the publisher or validate a transcription. After human review, use review_pins(spec) for technical records and review_pins(spec, commercial=True) for commercial records. Retain those pins with the originals. Changes to components, loads, gates or offers invalidate related pins. Recheck the affected claims before refreshing them. Use specification_sha256(card) to bind the quoted model, interfaces and ratings. Each quote source identifies the seller's record.

### Quantities and delivered price

For each row add spares to qty × builds, divide by (1 − loss_bps / 10000), round up and then pool by SKU. Each SKU ships independently. Round the larger of minimum and gross demand up to a pack multiple. Consider additional packs only within explicit max_extra and available stock. Ascending from_qty breaks apply to all units. The two bolt lines require 18 installed, one spare and one loss allowance. The permitted extra pack yields a lower total for 24 units at 65 cents each. Merchandise is 1,560 cents, duty 39, freight 115 and tax 86, giving 1,800 cents.

Use integer minor units in a single currency. Assess duty on merchandise. Assess tax on merchandise plus duty, setup_minor and freight_minor. Round each levy half up using basis points. Enter zero charges explicitly. Exclude wrong currency, destination or specification, invalid offers on the order date, insufficient stock and late arrivals. Add door-to-door calendar lead_days to as_of. The latest parallel delivery sets the batch date. Choose one vendor per SKU. Consolidated freight, split purchases, exchange rates and serial production scheduling lie outside this model. Inspect missing_terms, order_reviews and each combination's supply.missing. Unknown charges never become zero.

