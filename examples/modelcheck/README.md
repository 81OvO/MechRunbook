# 整机模型与改版核验 · Machine geometry and revision audit

模型交付后，先用原始 STEP 的实际占据体核对零件、位置和接口，再核对相邻版本承诺的改动。这里的结果是静态几何筛查。实物材质、序列号、原生特征、配合历史、实际装配误差、运动、强度和安全仍需另验。

Use the delivered STEP geometry to check occupied regions, components and interfaces. Compare adjacent revisions against an explicit edit list. This is a static screen. Physical stock, serial numbers, native features, mate history, production tolerances, motion, strength and safety require separate evidence.

## 先试用 · Quick start

Python 3.12。计算需要可选的 `cadquery-ocp-novtk` 8，命令发现不加载内核。每个输出目录须为新目录。运行位置是含 `mechrunbook` 的源码根。Use Python 3.12 from the source root. Geometry commands need the optional `cadquery-ocp-novtk` 8 package. Discovery works without it. Choose a new output directory for each build.

```text
python -B -m mechrunbook modelcheck tools
python -B -m mechrunbook modelcheck build examples/modelcheck/fixture.json --out good
python -B -m mechrunbook modelcheck measure good/r002.step
python -B -m mechrunbook modelcheck verify good --expect-sha256 HEX
python -B -m mechrunbook modelcheck build examples/modelcheck/swap.json --out wrong
```

`HEX` 使用首次构建时另存的 `manifest_sha256`。正例把第二孔直径 4 改为 6 mm。8 mm 板上应去除 40π mm³，定位孔径向余量保持 0.10 mm。反例移动一对对称通孔，外廓、体积、重心、表面积和拓扑计数相同，两个方向实测差集各 64π mm³，返回 FAIL。Use the independently retained build digest for `HEX`. In [fixture.json](fixture.json) one port grows from 4 to 6 mm through an 8 mm plate. The removal is 40π mm³ and locator clearance stays at 0.10 mm radially. In [swap.json](swap.json) two moved through holes preserve bounds, volume, centroid, area and topology counts. The two directed differences each measure 64π mm³ and the audit fails.

## 读现有文件 · Inspect supplied files

```python
from pathlib import Path
import json
from mechrunbook import modelcheck

root = Path("exchange")
scan = modelcheck.measure(root / "prototype.STP", expect_sha256=assembly_pin)
print(scan["body_count"], scan["bodies"][0]["cylinders"])
request = json.loads((root / "review.json").read_bytes())
result = modelcheck.build(request, base_dir=root, out="audit")
proof = modelcheck.verify("audit", expect_sha256=result["manifest_sha256"])
print(proof["status"], proof["verified"], proof["failures"], proof["pending"])
```

`assembly_pin` 是独立保管的总装文件 SHA-256。若只需初查，可不传该参数。CLI 也支持 `measure FILE [--expect-sha256 HEX]`。下面用占位符表示须替换的原件摘要。The optional measurement pin is the independently retained SHA-256 of the original exchange file. Replace each placeholder below with the appropriate digest.

```json
{
  "schema": 1,
  "materials": {"alloy": 2700, "steel": 7850},
  "parts": {
    "mount": {"step":"parts/bracket.STP","sha256":"PART_DIGEST"},
    "post": {"step":"parts/pin.step","sha256":"PIN_DIGEST"}
  },
  "revisions": [{
    "id":"A",
    "assembly":{"step":"prototype.STP","sha256":"ASSEMBLY_DIGEST"},
    "instances":[
      {"id":"body","part":"mount","material":"alloy"},
      {"id":"stud","part":"post","material":"steel","xyz_mm":[12,4,-2]}
    ],
    "checks":[
      {"id":"fit1","type":"fit","a":"body","b":"stud","start_mm":[12,4,0],"end_mm":[12,4,8],
       "diameter_mm":6.2,"radial_mm":[0.09,0.11],"axis_tol_mm":0.005}
    ]
  }]
}
```

- STEP 或 STP 路径相对输入 JSON 所在目录，API 使用 `base_dir`。用 / 分隔。禁止回退、链接和网络引用。只读可信的本地交换件。单个零件可有多个封闭实体。演示可用 `{"solid":...}` 包装 [solid](../../docs/solid.md) 特征定义，并以 `{"compose":[...]}` 提供各项的 part、xyz_mm 与 rotation，先合成 STEP 再回读。该来源标为 COMPOSED。独立已交付总装采用 IMPORTED 路径。
- STEP paths are relative to the input JSON, or `base_dir` in Python. Use / separators and trusted local files. Backtracking, links and network references are excluded. A part may contain several closed solids. For synthetic work use `{"solid":...}` with the [solid](../../docs/solid.md) feature language. A `{"compose":[...]}` assembly with part, xyz_mm and rotation exports a STEP and reads it back. This is COMPOSED evidence. Use an IMPORTED assembly for independent delivery checks.
- 长度为 mm。每个实例以唯一 id 引用局部零件。可选 `rotation` 是三个行向量组成的右手正交阵，默认单位阵。世界坐标为旋转后加 `xyz_mm`，默认零。材料表给定 kg/m³，均质假设。用实测实体体积和形心复算质量与重心。每版可给 `mass_kg`、`center_mm`、`bom`。BOM 每条含 part、material、quantity。每个零件和材料组合只列一次。
- Lengths use mm. Each unique instance id references a local part. The optional proper 3×3 rotation uses rows. Rotate local coordinates, then add xyz_mm. Defaults are identity and zero. The material table declares uniform density in kg/m³. Mass and center of mass use measured volumes and centroids. Optional per-revision targets are `mass_kg`, `center_mm` and `bom`, with one part, material and quantity entry per distinct stock combination.
- 后续版的 `changes` 应精确列明相对上版变化。未列项目须保持。每条含 id、kinds 数组。geometry、material、pose 可组合，added 或 removed 单用。geometry 可附 `regions_mm`，每项为局部坐标轴对齐范围 [xmin,ymin,zmin,xmax,ymax,zmax]。将实测实体逆变换回局部，双向差集扣除允许区域，剩余改料超过阈值即失败。无区域时只限到实例。材料变化仅核声明。仅改名不能证明几何改变。
- A later revision lists the exact expected `changes` from its predecessor. Unlisted items must remain unchanged. Each id has a kinds array combining geometry, material and pose, or a single added or removed entry. Optional geometry `regions_mm` use local [xmin,ymin,zmin,xmax,ymax,zmax] boxes. Measured solids are transformed back into local coordinates. Each directed difference is trimmed by all allowed boxes. Residual material above threshold fails. Without boxes the allowed scope is the instance. Material checks compare declarations. A renamed part alone cannot establish changed geometry.

## 复核方法与界限 · Method and limits

1. 读取全部可转移根，检查封闭壳、拓扑、自交和正体积。面数、壳数、退化边、欧拉示性数、柱面和有界平面写入各版明细。按外廓、重心、体积筛选，逐候选检查壳数、欧拉示性数、面积及双向实体差集，再求唯一一一匹配。实体顺序、文件名和摘要均不能证明对应关系。相邻版本还会检测总占据体相同而内部实体分界移动的情况。
   Read all transferable roots and inspect closed shells, topology, self-intersections and positive volume. Each revision records face and shell counts, collapsed edges, Euler characteristic and analytic face data. Filter by bounds, centroid and volume. Check shell count, Euler characteristic, area and two solid differences for every candidate. Require a unique bijection independent of traversal order, name and file digest. A moved partition inside unchanged combined stock is also checked across revisions.
2. `orientation_status` 单列。仅当面积形心相对体积形心的向量及其中心惯性张量映射在数值裕量内明确不共线，才判朝向可区分。这是充分条件。圆轴绕轴转角等不可见自由度保留待核。实例设置 `require_unique_pose:true` 可要求朝向有证据。无法区分的朝向变更、实例互换或存在多个对应关系均阻断相应结论。
   Orientation has a separate status. Two intrinsic vectors provide a sufficient test for a distinguishable orientation. The area-centroid offset from the volume centroid and its image under the central inertia tensor must be clearly noncollinear. Axial spin may be invisible. Use `require_unique_pose:true` on an instance to require this evidence. Unresolved orientation changes, interchangeable identity during a move or multiple valid assignments leave the associated claim unverified.
3. `checks` 使用总装世界坐标和唯一 id。plane 核 a 的有界面上 point_mm、外法向 normal，可给 area_mm2。cylinder 核 a 的完整直圆柱段起止轴心、diameter_mm 及 role 为 bore 或 shaft。fit 在 a 上取孔段，在 b 上取完整覆盖该段的轴，核两端轴偏差、名义径向余量区间和考虑倾斜的保守下界。clearance 在 a、b 间核最近距离 range_mm 和相交体积。圆柱段须能由一个完整解析面识别。截断面、多候选和非解析几何可能无法判定。
   Checks use assembly coordinates and a unique id. A plane tests point_mm on the bounded face of a, outward normal and optional area_mm2. A cylinder tests a complete straight segment by axis endpoints, diameter_mm and role bore or shaft. A fit locates this bore on a and a shaft on b covering the full bore. It checks both end offsets, nominal radial range and a conservative clearance bound for tilt. Clearance tests the closest distance range_mm and common volume of a and b. Cylinders require a single full analytic face. Trimmed or split faces, multiple candidates and nonanalytic representations may be inconclusive.
4. 默认 `interference:"all"` 对静态总装所有实体两两筛查。外廓可能交叠时求实体交集。选择 `"listed"` 时只做显式检查，干涉覆盖不完整。计算容差为位置 10⁻⁵ mm、实体差集与交叠 10⁻⁶ mm³、质量比较取绝对 10⁻⁹ kg 与相对 10⁻⁷ 中较宽者。精细几何受内核公差限制。筛查不代替公差分析、全程接触或实际检验。
   Default `interference:"all"` screens all static solid pairs and intersects candidates with overlapping bounds. `"listed"` limits work to explicit checks and leaves interference coverage incomplete. Numerical tolerances include 10⁻⁵ mm for position, 10⁻⁶ mm³ for solid differences and overlap, and the larger of 10⁻⁹ kg or 10⁻⁷ relative for mass. Kernel precision limits small features. Tolerance analysis, moving contact and physical inspection remain separate.

### 多实体与改动区域 · Multi-body checks

对同一实例的前后版逐实体求实测交集。把允许区从原实体及对应交集分别扣除。一个原实体被窗口切成多个片段时，这些片段仍属同一实体。保留区的一一匹配使用交集覆盖量，允许 STEP 顺序改变。新增或去掉的材料与仍在原位但所属实体发生变化的材料分开计算。即使存在合法增料，也会检查原分界。证据不足、分体内部实质交叠导致归属不清或预算耗尽会保留待核，已确认的失败仍然有效。

The audit intersects each measured member with members in the other revision. It subtracts all allowed boxes from each solid and from every intersection. Fragments clipped from a single member retain their original membership. Coverage of the retained stock must support a unique one-to-one match, regardless of STEP order. This distinguishes added or removed stock from reassigned stock even during a simultaneous edit. Overlapping interiors, inadequate evidence or depleted work budgets leave uncertain claims unresolved. Proven failures remain in the result.

- `outside_stock_mm3` 是允许区外实际增料和去料之和。`outside_transfer_lower_bound_mm3` 是允许区外必然改变归属的材料体积下界。相交体积矩阵的每行和每列最多各保留一项，分别累计各行和各列中最大项以外的体积，取两者较大值。`outside_mm3` 是前两项之和，含分体归属时同样为下界。`partition_changed` 在多实体比较尚未完成时可为 null。
- `outside_stock_mm3` sums additions and removals outside the allowed region. `outside_transfer_lower_bound_mm3` bounds reassigned stock there. A bijection retains at most one entry per row and column of the intersection matrix. Sum all but the largest entry per row, repeat for columns and use the larger bound. `outside_mm3` adds both stock and transfer terms and is likewise a lower bound for multi-body changes. An unfinished member comparison can report null for `partition_changed`.
- `clearance` 先检查包围盒可能有正体积交集的实体对。存在交叠时净距为零，完全包含也一样。其余情况取各实体对净距的最小值。只指定接口模式下也执行此检验。`overlap_pairs` 列出已检得的体对，`overlap_mm3` 是体对交叠量之和，同一实例内部相交可能造成重复计量。`overlap_complete:false` 表示已查到冲突但还有未完成的体对。
- `clearance` first tests solid pairs whose bounds can enclose a positive common volume. Any overlap, including full containment, sets gap to zero. Otherwise the gap is the minimum pair distance. This applies in listed mode too. `overlap_pairs` lists measured clashes and `overlap_mm3` sums pair contributions. Overlapping members within one instance can count the same material more than once. `overlap_complete:false` marks an established clash with further pairs unresolved.

每份请求最多 12 版，每版 512 个实例、512 个总装实体、1024 条接口检查。单文件 STEP 上限 48 MiB，原件共 96 MiB，规范化 JSON 上限 2 MiB，输出包上限 192 MiB。每实体不超过 4096 面。可选 `budget` 可下调累计上限 `booleans:4096`、`candidates:2048`、`faces:30000`、`distances:8192`、`clearance_pairs:262144`。预算超限待核。静态上限以外的输入会拒绝。这些计数不限制内核单次调用耗时或内存。只处理可信本地文件。

Each request supports up to 12 revisions. Each revision may have 512 instances, 512 assembly solids and 1024 interface checks. Limits are 48 MiB per STEP, 96 MiB of sources, 2 MiB of canonical JSON, 192 MiB per bundle and 4096 faces per solid. Optional `budget` lowers cumulative caps of 4096 booleans, 2048 candidates, 30000 faces, 8192 distances and 262144 clearance pairs. Exhausted work budgets give UNVERIFIED. Hard input limits reject unsupported requests. Operation counts cannot bound the time or memory of one kernel call. Use trusted local files.

构建输出含 input.json、导入原件副本、逐版 STEP 和 JSON、instances.csv、result.json、manifest.json。预算不足时可能只有部分证据。验证时使用受信摘要，重新计算并逐件核对。拒绝改件、旧版工具结果、缺件和多余文件。退出码 0 表示指定计算完成，1 几何或声明不符，2 输入、文件或摘要错误，3 待核。已有失败优先。`verified:true` 只表示复算一致。

A bundle contains input.json, imported sources, per-revision STEP and JSON, instances.csv, result.json and manifest.json. Exhausted budgets can leave partial evidence. Verify with the trusted pin to recompute the complete inventory and reject edits, stale tool versions, missing files and extras. Exit codes are 0 for completed checks, 1 for mismatches, 2 for invalid inputs, files or pins, and 3 for unresolved checks. Recorded failures take precedence. `verified:true` means a matching replay.
