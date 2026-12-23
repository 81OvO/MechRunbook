# 从已摆位的实例和运动要求生成配合

`sw mate-plan` 接收实例初始位姿和各独立输入引起的目标速度场。它搜索支承、导向、闭环、行程和名义传动配合，输出带局部几何引用的完整装配请求。无需先列出关节或逐项指定配合类型。已有装配草稿可用 `sw mate-autofix` 检查并尝试少量修改。

两条命令都只做离线计算。生成的 `job/job.json` 供后续原生配合作业使用。结果只在给定姿态下检查瞬时自由度、输入独立性和从动响应。整个行程、方向在原生求解器中的含义、干涉、独立保存重开、普通客户端手拖联动仍需分别验证。

## 快速试用

以下命令从源码根目录执行。省略 `--out` 时只返回 JSON 草稿。每次输出须指定新目录。

```powershell
$m = "examples/sw/mates"
python -m mechrunbook sw mate-plan "$m/joints/rocker-discover.json" --intent "$m/joints/rocker-intent.json" --out demo-rocker
python -m mechrunbook sw mate-plan "$m/joints/guide-discover.json" --intent "$m/joints/guide-intent.json" --out demo-guide
python -m mechrunbook sw mate-plan "$m/joints/gear-discover.json" --intent "$m/joints/gear-intent.json" --out demo-gear
python -m mechrunbook sw mate-autofix "$m/planner/missing-gear.json" --intent "$m/joints/gear-intent.json" --out fixed-missing
python -m mechrunbook sw mate-autofix "$m/diagnostics/cases/gear-ratio.json" --intent "$m/joints/gear-intent.json" --out fixed-ratio
python -m mechrunbook sw mate-autofix "$m/joints/gear-wrong.json" --intent "$m/joints/gear-intent.json" --out fixed-direction
python -m mechrunbook sw mate-autofix "$m/planner/duplicate-gear.json" --intent "$m/joints/gear-intent.json" --out fixed-duplicate
```

| 示例 | 应检查的结果 |
| --- | --- |
| 四杆 | 4 个同心配合、3 个轴向端面配合，闭环留下 1 个瞬时自由度 |
| 直线导轨 | 2 个正交平面配合和 1 个行程约束，区间 5 至 90 mm |
| 平行轴 | 两个实例共用同一短杆零件，各自绑定所在实例的实际轴，输出角速度为输入的 −2 倍 |
| 缺失、错比率或反向 | 分别增加或替换 1 项，原始输入保留 |
| 重复轴 | 移去 `ExtraAxis`，保留最先出现的定义，使用完整修复请求重建 |

以下反例给出三个都有固定比例的转轴。单凭速度关系无法决定传动路径，程序返回 `FAIL`、`reason=ambiguous_transmission` 和三条候选关系，退出码为 1。需要进一步限定时，可按 [显式关节与搜索约束](../joints/README.md) 使用 `mate-build` 或 `mate-repair`。

```powershell
python -m mechrunbook sw mate-plan "$m/planner/ambiguous-discover.json" --intent "$m/planner/ambiguous-intent.json"
```

## 输入与规划规则

- 规划输入是 `operation=discover` 且 `mates=[]` 的标准请求。修复输入是 `operation=assemble` 草稿，可诊断缺失、脱离和重复的配合。每项配合须有唯一 ID，并符合几何与字段约束。输入文件可换为 `-` 从标准输入读取。
- `--intent` 使用 [运动诊断格式](../diagnostics/README.md)。基座必须一致。按实例 ID 为每个运动件指定输入或从动角色。每项从动增益依照输入顺序排列，角速度采用 rad/s，线速度采用 mm/s，轴和点均在装配坐标系中。刚性伙伴用 `rigid_pairs` 声明，行程由 `limits` 中的配合 ID 和上、下界指定。
- 自带参数化零件可直接生成目录。导入件须同时提供 `--catalog FILE`、对应的 `source_dir` 和每个源文件的 SHA-256。程序校验初始发现请求摘要、来源文件字节和实例归属，按局部几何重新定位唯一引用。目录键便于复核，不保证真实模型的拓扑持久性。
- 规划器筛选等半径同轴圆柱、轴向重合端面和正交导向面。基座和输入优先，沿可连接的支承逐步扩展，再加入有独立约束贡献的闭环轴。只有显式刚性伙伴可生成锁转同心。行程推断采用法向与正向行程相反、同向的后端基准面。报告中的平面距离符号来自位姿投影，原生 `flip` 方向待验证。
- 若仍有独立空转自由度，且没有 `twist` 连杆，从两根具有独立固定支承的平行轴尝试建立名义齿轮关系。所有输入下的速度都须同比，分母不超过 10,000。该关系只表达运动要求，不推断实体齿形、节圆、啮合可行性或制造参数。凸轮、蜗杆和齿条等复杂拓扑仍需显式指定。修复器可在已知端点上修正齿轮、蜗杆及齿条的名义系数或方向。若齿轮误选同一实例上的平行偏心孔，且目标轴能唯一匹配，修复器会更换选错的引用并保留另一端。
- 自动修复先试单项原位参数替换或删除，再试新增、替换和删除的有限组合。先比较改动数，单项时优先保留已有拓扑。定义完全相同而 ID 不同的重复项保留首项。相同优先级有多种合格结果、候选几何不唯一、缺少支承或超出预算时拒绝给出确定结论。每次最多处理 24 个实例、256 个配合候选、512 次修复试算、3 项改动。搜索仅覆盖上述操作，未证明全局最优。

## 读取和复核结果

`DRAFT` 和 `PREPARED` 退出码均为 0。前者只返回候选，后者写出 `request.json`、`report.json` 和 `job/job.json`。修复还会写出 `patch.json`。报告中的 `bindings` 记录两侧实例、文件和引用键，`ordered_mates` 给出配合顺序，`before` 与 `diagnosis` 便于比较改动前后的运动诊断。导入件请求中的源目录会转为本机绝对路径，准备好的作业使用单独复制的源文件。

`patch_replayable=true` 表示程序已在原始请求上调用 `mate_patch` 并比对了结果。原始草稿若有重复约束或脱离实例，可能只能使用完整 `request.json` 重建。原始装配已经满足要求时返回 `changes=0`、`branch=unchanged`，空补丁不能回放。命令只生成新作业，不直接修改已有 CAD 文档。

```python
import json
from pathlib import Path
from mechrunbook.sw import mate_autofix, mate_patch, mate_plan

root = Path("examples/sw/mates")
def read(path):
    return json.loads((root / path).read_text(encoding="utf-8-sig"))

intent = read("joints/gear-intent.json")
draft = mate_plan(read("joints/gear-discover.json"), intent)
assert draft["status"] == "DRAFT"
assert draft["diagnosis"]["instantaneous_dof"] == 1

source = read("planner/missing-gear.json")
fix = mate_autofix(source, intent)
assert fix["patch_replayable"]
assert mate_patch(source, fix["patch"])["request"] == fix["request"]
```

`FAIL` 表示搜索未能给出可接受的方案，查看 `reason`、`message` 和 `alternatives`。输入、摘要或输出路径错误返回 `ERROR`，退出码为 2。两类失败均不发布作业目录。
