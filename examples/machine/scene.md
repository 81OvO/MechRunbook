# 多层刚体装配与采样检查 · Rigid assemblies and sampled checks

从源码根目录执行以下命令。指定一个尚不存在的输出目录。示例采用合成参数，不代表实物规格。
Run from the source root with a new destination directory. The example uses synthetic inputs.

```sh
python -B -m mechrunbook machine run examples/machine/scene.json --out review
python -B -m mechrunbook machine verify review
python -B -m unittest tests.test_machine_scene
```

## 如何复算

[示例](scene.json)把一个圆柱和两根销挂在滑台下，设置三个时刻。右销在第二帧随局部 Z 轴转过 90°，中心由首帧的 (−15, 0, 16) 移至 (0, 10, 16) mm。滑台行程为 50 mm。转轴覆盖 90°，往返路程 180°。移动质量按 π × 0.015² × 0.012 × 7850 + 2 × 0.003 复算，约为 0.0725861 kg。四个实体每帧检查六对，共十八次，其中九次名义接触。首帧整机外廓为 100 × 60 × 28 mm。

把两销各自的质量输入 `pin_kg` 改成 0.01 kg 并用 `--previous review` 指向上一包，输出另选新目录。移动质量升至约 0.0865861 kg，超出示例上限 0.08 kg。此时场景本身仍通过，整张计算图的载荷检查失败。若把 `clearance_mm` 改为 0.1，则名义接触无法提供所需净空，场景也失败。修改固定要求或结构须单独启动新的计算图。检查 `results.json` 的整体验收状态，图中标记只适用于场景节点。

## 场景参数

在 [计算图](graph.md) 中使用 `op` 为 `scene` 的节点。下表描述解析引用后的 `args`。也可在 Python 中将已解析的参数传给 `mechrunbook.machine.scene.simulate(args)`。未知字段、循环父级、悬空引用、超界输入或缺帧坐标会引发 `ValueError`。有效输入下的干涉、净空不足或关节越限返回 `FAIL` 并保留实算位置。

| 字段 | 含义 |
|---|---|
| `parts` | 零件 ID 到定义的映射。箱体用 `shape=box` 和 `size_mm=[x,y,z]`。圆柱用 `shape=cylinder`、`radius_mm` 和 `height_mm`。实体以节点原点为中心，圆柱轴沿局部 Z。每件需要 `material` 和两种质量依据之一，实心体 `density_kg_m3` 或单件 `mass_kg`。给定质量时假设质心在几何中心。 |
| `nodes` | 节点数组。必需唯一 `id`。可选 `parent` 指向父节点，空缺即世界系。可选 `part` 引用零件，空缺即装配组或测点。同一个零件可多次使用，所有零件都须实例化。任意顺序，可带子节点。 |
| `xyz_mm`、`rpy_deg` | 节点在父坐标系中的平移和滚转、俯仰、偏航角，均为三元数组，默认全零。按列向量使用 T · Rz · Ry · Rx · J。 |
| `joint` | 可选节点关节 J。给出 `kind`、`axis`、`limits=[min,max]`。沿旋转后的局部 x、y 或 z 轴滑移（`linear`，mm）或绕轴右手旋转（`rotary`，度）。上下限含端点。绕偏心轴旋转时把几何作为带偏移的子节点。 |
| `frames` | 给定非负递增 `t_s` 及所有关节按节点 ID 索引的 `q`。无关节时填空对象。角度可累计多圈。 |
| `clearance_mm`、`exclude` | 可选全局最低净空，默认零，允许接触。排除仅限有理由的实体实例对，例如 `[{"pair":["left","head"],"reason":"指定接触界面"}]`。该对在全部帧跳过，记录随结果返回，须另行核查。 |

零件和节点各用独立命名空间，ID 匹配 `[A-Za-z][A-Za-z0-9_-]{0,47}`。材料名为 1 至 80 个可打印字符，首字符为字母或数字。最多 96 个零件、192 个节点、96 个实体和 512 帧。标量绝对值及世界中心坐标绝对值最多 10⁷，最小尺寸 10⁻⁶ mm，最小质量或密度数值 10⁻¹²，帧间隔至少 10⁻¹² s。请采用与建模精度相符的工程尺度。

## 读数与边界

- `unit_kg`、`subtree_kg`、`mass_kg` 分别给出单件、含本节点在内的子树和总成质量。每帧保留全部节点中心 `xyz_mm` 和局部基轴在世界系的三个向量 `basis`、总质心 `center_of_mass_mm`、外廓上下界 `bounds_mm` 及尺寸 `size_mm`。各关节 `travel` 为最大值减最小值，`path` 为逐段绝对增量之和，`peak_segment_speed` 为最大分段平均速率，单位 mm/s 或 °/s。
- `checked_pairs` 是跨帧累计的未排除实体对数。先按世界轴包围盒筛选，再以解析投影检查候选分离轴。对方向 u，投影间距为两中心连线投影的绝对值减两投影半径。取最大值作为 `gap_bound_mm`。其正值给出实际间距的保守下界。箱体检查包含完整分离轴集。圆柱使用精确支撑半径与有限候选方向，斜交情形可能保守报错。绝对值不超过 10⁻⁸ mm 的投影间距按接触处理。负值不代表穿透体积。正净空未证实时应加做精细几何检查。
- `nearest` 和 `worst` 分别给出帧内和全记录中最小的投影间距判据。没有可查对时它们为空。报告统计 `issue_count` 并保留前 128 个问题。只检验显式提供的位姿。中途碰撞、连续运动、驱动能力、柔性变形及安全性须另验。
- `scene/` 下的 `assembly.step` 为 AP214 多实体平面表示，`assembly.obj` 为三角网格，均为首帧静态毫米坐标。圆柱取内接 64 边形，体积与解析体有差异。无原生配合、PMI 或可直接制造的特征。STEP 使用固定头时间以便逐字节核对。`drawing.svg` 为首帧总布置图，尺寸按解析外廓给出，单位 mm。`bom.csv` 按零件汇总尺寸、材料、实例和质量，使用带 BOM 的 UTF-8。核查整包使用 `machine verify`，需要核对原包身份时另用独立保存的 `--expect-sha256` 摘要。

## Reproduce and interpret the result

The [example](scene.json) places a cylindrical hub and two pins under a carriage. The right pin moves from (−15, 0, 16) to (0, 10, 16) mm as the head turns 90° at the second sample. The carriage travels 50 mm. The rotary span is 90° and its accumulated path is 180°. Moving mass is π × 0.015² × 0.012 × 7850 + 2 × 0.003 ≈ 0.0725861 kg. Four bodies yield six pairs at each of three samples, including nine nominal contacts in total. The first envelope measures 100 × 60 × 28 mm.

Change `pin_kg` to 0.01 kg per pin, run with `--previous review` and choose another new directory. The moving mass reaches about 0.0865861 kg and violates the 0.08 kg limit. The scene still passes while the graph fails. Check the overall result in `results.json`. In a separate graph, setting `clearance_mm` to 0.1 also makes the scene fail on nominally contacting faces. Start a fresh graph when changing fixed requirements or structure.

### Input contract

Use `op` equal to `scene` in a [graph](graph.md), or pass the resolved `args` to Python's `mechrunbook.machine.scene.simulate(args)`. Invalid fields, parent cycles, unknown IDs, invalid ranges and incomplete coordinates raise `ValueError`. Valid poses that violate joint or separation limits return `FAIL` with the computed positions.

| Field | Meaning |
|---|---|
| `parts` | Map each part ID to a centered `box` with `size_mm=[x,y,z]` or a centered local-Z `cylinder` with `radius_mm` and `height_mm`. Include `material` and exactly one of solid density `density_kg_m3` or per-instance `mass_kg`. Declared masses act at geometric centers. |
| `nodes` | List each unique `id` with optional `parent` and `part`. Roots use world coordinates. Nodes with no part act as groups or datums. Each part needs at least one instance. Any order and repeated part instances are supported. |
| `xyz_mm`, `rpy_deg` | Translation and roll, pitch, yaw in the parent frame. Both triples default to zero. Column-vector transform T · Rz · Ry · Rx · J. |
| `joint` | Optional J with `kind` of `linear` in mm or `rotary` in degrees, local `axis` x, y or z and inclusive `limits=[min,max]`. Positive rotation is right-handed. An offset child places a body away from the pivot. |
| `frames` | Nonnegative increasing `t_s` and a `q` object containing exactly all joint coordinates keyed by node ID. Use an empty object for fixed poses. Angles are unwrapped. |
| `clearance_mm`, `exclude` | Optional minimum gap, default zero allowing contact. Each exclusion, e.g. `{"pair":["left","head"],"reason":"intended interface"}`, omits one pair of body instances at all samples. The result lists omissions for separate review. |

Part and node namespaces are distinct. IDs match `[A-Za-z][A-Za-z0-9_-]{0,47}`. Material names have 1–80 printable characters starting with a letter or digit. Limits are 96 parts, 192 nodes, 96 bodies and 512 frames. Absolute input numbers and world centers are bounded by 10⁷. Minimum dimension is 10⁻⁶ mm, minimum mass or density value 10⁻¹² and minimum time step 10⁻¹² s. Choose dimensions appropriate to the model resolution.

### Evidence and limitations

- Inspect `unit_kg`, `subtree_kg` including each named node, and `mass_kg`. Each frame records world origins `xyz_mm`, world vectors of the local axes `basis`, assembly `center_of_mass_mm`, lower and upper `bounds_mm` and overall `size_mm`. A joint's `travel` is its range, `path` sums absolute changes and `peak_segment_speed` is the largest absolute interval average in mm/s or °/s.
- `checked_pairs` sums all included body pairs over the samples. World bounds prune distant pairs. On each candidate axis the gap is the absolute projected center offset minus both analytic support radii. Their maximum, `gap_bound_mm`, gives a conservative lower bound on physical distance when positive. Box tests cover the complete separating-axis set. Finite directions for cylinders may conservatively flag skew bodies. Magnitudes within 10⁻⁸ mm are treated as contact. Negative values are projection tests only. Refine geometry when separation remains unproved.
- `nearest` and `worst` report minimum projected-gap criteria per frame and overall. They are null without checked pairs. The first 128 issues accompany the full `issue_count`. Only supplied poses are evaluated. Check intermediate motion, drive performance, deformation and safety separately.
- In `scene/`, `assembly.step` is an AP214 multi-solid faceted model and `assembly.obj` a triangle mesh. Both show the first pose in mm. Inscribed 64-sided cylinder approximations differ in volume from analytic cylinders. Native mates, PMI and production features are outside scope. The STEP header timestamp is constant for reproducibility. The first-pose `drawing.svg` gives analytic envelope dimensions in mm. The UTF-8 BOM-prefixed `bom.csv` groups dimensions, material, instances and mass by part. Replay with `machine verify` and supply a separately retained `--expect-sha256` digest to check package identity.
