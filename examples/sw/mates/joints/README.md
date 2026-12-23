# 按实例和关节搜索配合

从项目根目录运行。命令读取装配初始位姿、零件目录、关节规则和独立运动目标，输出普通装配请求及可供验证器检查的作业。示例为合成几何。全部命令离线执行，不打开 SolidWorks。

## 四杆、滑台和齿轮

```powershell
$j = "examples/sw/mates/joints"
python -B -S -m mechrunbook sw mate-scan "$j/rocker-discover.json" --between Base Crank
python -B -S -m mechrunbook sw mate-build "$j/rocker-discover.json" --rules "$j/rocker-rules.json" --intent "$j/rocker-intent.json" --out runs/rocker
python -B -S -m mechrunbook sw mate-build "$j/guide-discover.json" --rules "$j/guide-rules.json" --intent "$j/guide-intent.json" --out runs/guide
python -B -S -m mechrunbook sw mate-build "$j/gear-discover.json" --rules "$j/gear-rules.json" --intent "$j/gear-intent.json" --out runs/gear
python -B -S -m mechrunbook sw mate-repair "$j/gear-wrong.json" --rules "$j/gear-repair.json" --intent "$j/gear-intent.json" --out runs/repaired
python -B -S -m mechrunbook sw mate-diagnose runs/repaired/request.json --intent "$j/gear-intent.json"
```

| 示例 | 连接关系 | 期望结果 |
|---|---|---|
| rocker | 同一长杆文件用于机架、连杆和摇杆。闭环的最后一个铰点只添加同心，防止重复轴向定位 | 4 实例、7 配合、1 个瞬时自由度 |
| guide | 两组正交导向平面和一项限距 | 2 实例、3 配合、1 个瞬时自由度 |
| gear | 两个同文件指针分别绕自己的轴转动，按 2∶1 速比联动 | 3 实例、5 配合、输出增益 −2 |
| repaired | 只替换方向错误的 `Transmission` | `before.status=FAIL`，`diagnosis.status=OK`，另 4 个配合保留 |

`gear` 用带孔构件表达运动关系，无实际轮齿。另可使用[交错轴双凸轮的发现请求和运动目标](../radial_train/README.md)，通过关节规则生成 14 实例、30 配合的作业。

```powershell
$d = "examples/sw/mates/radial_train"
python -B -S -m mechrunbook sw mate-build "$d/discover.json" --rules "$j/radial-rules.json" --intent "$d/intent.json" --out runs/radial
(Get-Content runs/radial/report.json -Raw | ConvertFrom-Json).plane_offsets | Format-Table id,signed_offset_mm,flip
```

## 输入约定

1. `discover` 请求中 `mates=[]`，`base` 指定唯一固定实例。`origin_mm` 是装配坐标中的实例原点，`rotation` 的三行分别是局部 X、Y、Z 轴在装配坐标中的单位向量。尺寸按毫米，角速度按弧度每秒。
2. `mate-scan` 返回 `instances[].entities`，其中保留零件局部几何，同时给出 `world_point_mm` 和 `world_direction`。`pairs` 按实例对列出初始同心、共面、平行异轴、正交交错轴的几何候选。`--between A B` 限制配对搜索。候选不保证间隙、配合可制造性或运动无干涉。
3. `--intent` 使用 [mate-diagnose 的独立运动目标](../README.md)。每个非基座实例必须在 `inputs` 或 `followers` 中恰好出现一次。`gains` 按输入顺序给出有符号增益。转动指定轴方向 `axis` 和轴上点 `point_mm`，平动指定 `axis`，连杆一般运动另用 `twist` 及 `point_gains`。可声明刚性连接 `rigid_pairs` 和行程 `limits`。
4. `--rules` 用 `schema=1` 和有序的 `joints`。每个关节指定 `id`、`kind`、`a` 和 `b`，其余字段随种类变化。初始位置须满足配合。工具逐项筛选实体、测试各输入速度约束，再复核整机。无解、几何不唯一或无法唯一确定传动方向时拒绝输出。可根据 `mate-scan` 返回的目录补充筛选条件。

```json
{
  "schema": 1,
  "joints": [
    {"id":"Input","kind":"revolute","a":"Base","b":{"file":"ShortBar.SLDPRT","origin_mm":[0,0,5]}},
    {"id":"Output","kind":"revolute","a":"Base","b":"Output"},
    {"id":"Transmission","kind":"gear","a":"Input","b":"Output","numerator":2,"denominator":1,"reverse":"auto"}
  ]
}
```

- 实例可用 ID 或文件选择器表示。文件选择器必须有 `file`，可附加 `origin_mm` 和 `rotation`。禁止按目录顺序猜测同文件的多个实例。
- `hints` 可按角色 `a`、`b` 指定 `direction`、`through_mm`、`radius_mm`、`area_mm2`、`length_mm` 或 `key`。例如 `{"hints":{"a":{"direction":[0,0,1],"through_mm":[5,5,5]}}}`。方向和经过的点用装配坐标。即使指定当前目录键，生成的几何引用也必须在该实例内唯一。
- `revolute` 展开为 `_axis` 同心和 `_seat` 轴向端面重合。`shaft_hub` 将同心改为锁转。`prismatic` 展开为 `_guide` 和 `_seat` 两组正交平面重合。这三个组合关节还接受 `seat_a`、`seat_b` 两个提示角色。
- 单项支持 `coincident`、`parallel`、`concentric`、`concentric_locked`、`distance`、`limit_distance`、`gear`、`worm_gear`、`rack_pinion` 和 `cam_follower`。`alignment` 由装配方向推导。凸轮在 a 侧，滚子在 b 侧。
- 齿轮和蜗杆需要 `numerator`、`denominator`，蜗杆按头数与轮齿数填整数。齿条的 a 为直边，b 为小齿轮圆柱，必须明确两者方向和 `pitch_diameter_mm`。这三种传动的 `reverse` 可为整数 0、1 或 `"auto"`。自动模式枚举两种符号，按运动目标选择，纯转动还检查候选轴和目标轴是否共线。
- 距离和限距指定 `distance_mm` 与 `flip`，限距还需 `min_mm`、`max_mm`。`flip` 可显式指定整数 0、1。使用 `"auto"` 时计算 `s = (p_b − p_a) · n_a`，其中两点和 a 面外法线均在装配坐标中。负值取 1，正值取 0，接近零时拒绝推断。`plane_offsets` 同时报告显式值和投影建议值。该符号规则只表达名义位姿，实际求解方向仍需回读。

## 导入和修复

主包可从内置几何生成实体目录。导入零件时必需提供 `--catalog FILE`，且发现作业摘要与当前初始位姿、文件摘要和实例一一对应。`parts` 的导入项包含 `file` 和 `sha256`，`source_dir` 相对于输入请求所在目录，使用标准输入时相对于工作目录。请查看[配合与零件导入约定](../README.md)。

对已有完整标准回执的装配，可复用其已保存零件。工具核对作业摘要、阶段次序、实例和配合、初始和迁移后的静态干涉、原始保存目录与迁移目录的模型摘要。输出 `discover.json`、`catalog.json`、`names.json` 和 `binding.json`。保留原始迁移目录供导入。此功能不会从二进制文件重新发现拓扑，不能证明来源真实性，不接受必须依赖原始生成轮廓的径向凸轮。它也不能代替 `sw mate-audit`。

```powershell
python -B -S -m mechrunbook sw mate-from-receipt archive/job.json --results archive/lab/results --out runs/bound
python -B -S -m mechrunbook sw mate-scan runs/bound/discover.json --catalog runs/bound/catalog.json
```

`mate-repair` 以原始 `assemble` 请求为基线。同名配合替换，缺少的补入，`remove` 指定删除项，`auto_flip` 指定要按目标位姿重新判断的距离配合 ID，见 [radial-flip.json](radial-flip.json)。未提及的配合保留。有效基线沿用主包补丁顺序，保留项在前，随后写入替换项和新增项。若创建顺序重要，用完整的 `mate-build` 规则指定。无效离线草稿只允许显式修复后重新生成，报告中的 `patch_replayable=false` 表示补丁无法直接回放。

```powershell
python -B -S -m mechrunbook sw mate-repair data/assembly.json --rules data/repair.json --intent data/intent.json --model data/model --names data/names.json --out runs/edit
```

`--model` 和 `--names` 必须成对提供。`--model` 是已有受管装配和所有零件所在的平铺目录。`--names` 是实例 ID 到实际实例名称的完整映射，例如 `{"Base":"LongBar-1","Input":"ShortBar-1","Output":"ShortBar-2"}`。若请求含导入件还应提供 `--catalog`。作业包含原模型的独立副本及预期配合变更，实际模型内容尚未编辑。

## Python 接口和结果

```python
import json
from pathlib import Path
from mechrunbook.sw import mate_scan, mate_build, mate_repair, mate_from_receipt

folder = Path("examples/sw/mates/joints")
def read(name):
    return json.loads((folder / (name + ".json")).read_bytes())

draft = mate_build(read("gear-discover"), read("gear-rules"), read("gear-intent"))
assert draft["status"] == "DRAFT"
assert draft["diagnosis"]["instantaneous_dof"] == 1
```

`mate_scan(discovery, catalog=None, between=None, base=".")` 返回清单。`mate_build(discovery, rules, intent, catalog=None, out=None, base=".")` 与 `mate_repair(request, rules, intent, catalog=None, out=None, base=".", model=None, names=None)` 可在内存返回草稿，提供 `out` 后准备作业。可选参数均使用关键字。受管编辑必须提供 `out`，`names` 使用已解析的映射。`mate_from_receipt(job, results, out)` 读取三个本地路径参数。

CLI 以 `OK`、`BOUND` 或 `PREPARED` 返回 0。诊断失败返回 `FAIL` 和 1，输入错误返回 `ERROR` 和 2。每次给 `--out` 选择新的本地目录。成功后可检查 `report.json`、`request.json`、修复时的 `patch.json` 和 `job/job.json`。通过 `sw mate-validate` 复查作业后，仍需另行验证原生配合、保存迁移重开、实际拖动和全行程。
