# 从计算到装配审查 / From calculation to assembly review

[示例输入](review.json)沿用[既有装配示例](../assembly/drive.json)的底板、轮和滑块，展示如何把计算、选型、装配、实体和图纸放进同一份可复算交付。两运动件之间的传动关系由输入给定。示例不含实现该关系的真实传动副，不能证明设备可制造或可运行。

The [input](review.json) reuses the deck, wheel and block in the [assembly example](../assembly/drive.json). It connects calculations, selection, assembly, solids and drawings in one review package. The motion constraint is imposed mathematically. A physical transmission and its performance remain outside this exercise.

带版次与四组证据的设计修订见[整机复核](../machine/integrated.md)。See [integrated reviews](../machine/integrated.md) for revisions tied to geometry and evidence.

## 运行 / Run

从源码根目录执行。使用已配置可选 OCP 的 Python 3.12+ 环境。每次选择新目录，并独立留存返回的清单摘要。

Run from the source root with Python 3.12+ and the optional OCP dependency available. Use a fresh directory and retain the returned manifest digest separately.

```sh
python -B -m mechrunbook design tools
python -B -m mechrunbook design run examples/design/review.json --out review-A
python -B -m mechrunbook design verify review-A
```

在复查命令后加 `--expect-sha256 HEX` 可锁定留存版本。用下列 Python 示例修改起始位置并复查新版本。

Append `--expect-sha256 HEX` to verify against a previously recorded digest. This Python example changes the starting position and checks a new revision.

```python
import json
from pathlib import Path
from mechrunbook import design

request = json.loads(Path("examples/design/review.json").read_bytes())
request["calculation"]["inputs"]["start_mm"] = 13
result = design.run(request, out="review-B")
verified = design.verify("review-B", expect_sha256=result["manifest_sha256"])
print(verified["status"], verified["mass_kg"])
```

## 手算对照 / Independent checks

| 项目 / Item | 原始输入 / Original | 修改后 / Revised |
| --- | --- | --- |
| 起点 / Start X | 10 mm | 13 mm |
| 终点 / Final X | 28 mm | 31 mm |
| 所需板长 / Minimum deck length | 78 mm | 84 mm |
| 选中板长 / Selected length | 80 mm | 100 mm |
| 端距 / End margin | 6 mm | 13 mm |

- 对称底板所需长度为 2 × (起点 + 行程 18 + 滑块半宽 6 + 最小端距 5)，单位 mm。示例按课设规则从 72、80、100 mm 中筛选满足条件的候选，再按给定复杂度择简。`$section.length_mm` 将计算结果绑定到实体参数 `L`。示例候选和复杂度均为假设。
- The centered deck needs 2 × (start + 18 travel + 6 half-width + 5 minimum margin), in mm. Course mode filters the illustrative 72, 80 and 100 mm choices by feasibility and ranks survivors by assigned complexity. The reference `$section.length_mm` sets the solid parameter `L`.
- 每度移动 18/180 = 0.1 mm，`=-$ratio.mm_per_degree` 进入约束方程。两个关节和一条独立关系留下一个自由度。五个指令位置的滑移量依次为 0、4.5、9、13.5、18 mm。核查只覆盖离散样本。
- Travel per degree is 18/180 = 0.1 mm. The expression `=-$ratio.mm_per_degree` links the coefficient to the relation. Two joints and one independent equation leave one degree of freedom. Sampled displacement is 0, 4.5, 9, 13.5 and 18 mm. These checks are discrete.
- 原始总质量为 [(80 × 24 × 6 + 12 × 12 × 7) × 2700 + π × 5² × 7 × 7800] × 10⁻⁹ ≈ 0.038113874 kg。依据名义尺寸和假设密度。
- The nominal mass above uses dimensions in millimetres and assumed densities in kg/m³. The revised deck adds 20 × 24 × 6 × 2700 × 10⁻⁹ kg.

## 查阅与失败复查 / Inspect and replay failures

`calculation/` 保存计算依据与校核，`assembly/` 保存求解后的几何输入、位姿、干涉检查、装配顺序、BOM 和首帧 STEP。每个零件各有一份 `parts/<ID>/model.step` 和一份 `drawings/<ID>/drawing.svg`。在 `sheets` 中逐件指定图号、标题、版次和可选注记。实体取自装配的同一份零件定义。

Review calculations and checks under `calculation/`. Inspect resolved geometry, poses, interference, order, BOM and first-frame STEP under `assembly/`. Each part has a `parts/<ID>/model.step` and a `drawings/<ID>/drawing.svg`. Each `sheets` entry supplies the number, title, revision and optional notes. Geometry comes from the assembly part definition.

在副本中把滑块上限改为 17 mm，保留原始行程和驱动。最后一帧会越限 1 mm。复算通过表示能重现该失败，结论仍为 `FAIL`。设计修改后另建目录，保留失败记录。

For a negative control, set the block's upper limit to 17 mm in a copy, retaining the requested stroke and drive. The final sample exceeds the limit by 1 mm. A successful replay reproduces the `FAIL` verdict. Retain that result and correct the design in a new directory.

## 复算边界 / Replay limits

根输入和展开后的输入上限均为 4 MiB。装配、零件等子工具仍适用各自限制。每种零件对应一个唯一图号。所有 STEP 的文件头时间统一为 2000-01-01 占位值，实际冻结与执行时间另行存证。驱动输入保持可编辑，装配 STEP 为静态首帧。若公式引用的结果不存在，请先单独调用 machine 定位失败。课设输入中的候选报价会在计算前剔除，说明、图签、注记等自由文本须由提供者提前去价。

The top-level request and its expanded form must fit within 4 MiB. Each nested tool retains its own limits. STEP headers carry a fixed placeholder date for repeatability. Record actual execution times separately. The assembly snapshot is static. Edit the drives to replay motion. If a required reference cannot be resolved, inspect the machine calculation on its own. Keep commercial information out of course titles, free text and notes.
