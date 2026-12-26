# 厚壁环压力检测工位 / Ring pressure test station

[修订算例](ring.json)用横向穿过导柱之间的料道。两个夹爪带件进站，在桥板上定位。压头到初触后升压、保持、卸压并回升。比较保压读数与分流记录后，检查带件退出、两种横向分流和空爪回程。16 段名义用时 5.84225 s，目标 6.2 s。24 mm 接触行程后余 6 mm。三个合成序号为 1 OK、2 NG。[反例](blocked.json)的要求摘要相同。纵向进料碰柱，初触时用尽行程，左支承额定力不足，延迟停车会越程。

The [revised example](ring.json) feeds between the posts. Two jaws carry the ring to the bridge and locate it. The ram approaches first contact, ramps up, holds, unloads and retracts. The carriage moves to the selected outlet, releases the work and returns empty. The 16 phases take 5.84225 s against 6.2 s. A 24 mm approach leaves 6 mm available. Three synthetic serials yield one OK and two NG. The [counterexample](blocked.json) keeps the requirement digest. It crosses a post, consumes the entire stroke, overloads a foot and overruns a stop.

## 调用与重放 / Run and replay

~~~console
python -B -S -m mechrunbook pressline tools
python -B -S -m mechrunbook pressline run examples/pressline/blocked.json --out before
python -B -S -m mechrunbook pressline run examples/pressline/ring.json --out after
python -B -S -m mechrunbook pressline verify after --expect-sha256 HEX
~~~

~~~python
from pathlib import Path
import json
from mechrunbook import pressline

data = json.loads(Path("examples/pressline/ring.json").read_bytes())
report = pressline.run(data)
assert report["screening_status"] == "PASS" and report["status"] == "UNVERIFIED"
job = pressline.build(data, out="trial")
assert pressline.verify("trial", expect_sha256=job["manifest_sha256"])["verified"]
~~~

每次写入新目录。省略 `--out` 返回完整 JSON，输入用 `-` 可读标准输入。另存可信的 `manifest_sha256` 并用它替换 HEX。重放从 `input.json` 重建 `result.json`、`timing.csv`、`clearance.csv`、`forces.csv` 和 `manifest.json`，核对每个字节。省略摘要仅核内部一致性。退出码 0 表示发现工具，1 为筛查失败，2 为输入或证据错误，3 为离线结果或待核实。即使 `screening_status=PASS`，整体状态仍为 `UNVERIFIED`。

Use a new directory. Omit `--out` for the full JSON or use `-` for stdin. Keep `manifest_sha256` separately and substitute it for HEX. Replay regenerates the report, timing, clearance, forces and manifest from the stored request, then compares all six files byte for byte. Omitting the pin checks internal consistency only. Exit codes are 0 for discovery, 1 for a failed screen, 2 for invalid input or evidence and 3 for an offline or unresolved outcome. Even a passing screen retains overall status `UNVERIFIED`.

## 接口 / Inputs and frames

- 按样例提供全部字段，整数 `schema=1`。长度 mm、时间 s、力 N、压力 MPa、质量 kg、能量 J，复合单位见字段后缀。输入最多 1 MiB。仅 `requirements` 计入要求摘要。全请求摘要另含设计版次、几何、驱动、能力、时序、检修和读数。上游来源 `source_sha256` 可为小写摘要或 `null`，上游文件由调用者另核。
- 工装原点在两支脚底面中心的中点，Z 向上。桥板 `bridge_mm`、支脚 `support_mm` 和可选导柱 `guide_mm` 按工装 X、Y、Z 全尺寸给定。左右支承中心 X 分别为负、正半跨距，导柱从板顶同轴升起。无柱时填 `null`。环为内径、外径、高，压头为直径、高。`home_mm` 是压头工作端起始 Z。压力偏心 `offset_mm` 是工装系下合力偏移，环和压头仍同心。
- 输送坐标 X 为进料方向，Y 朝 OK，Z 向上。若 `feed_axis=Y`，输送点 (x,y,z) 在工装系为 (−y,x,z)。若为 X 则两系重合。`interfaces` 用工装系，`cycle`、夹爪尺寸、障碍箱中心与尺寸、停车位置和 CSV 行程表用输送系。装卸口位于 X=±`pitch_mm`，出料 Y=±`lane_mm`。名义轨迹记 OK，NG 对 Y 镜像，固定障碍保持原位。两侧台面与板顶须齐平。
- `drives` 给速度、加速度、制动减速度与总行程。Z 行程取自几何，每侧夹爪独立走 `opening_mm`。能力值与供料、清空和许可确认均为输入假设。名义逐件串行，没有上游送料机构和下游清空机构的动力学。控制输入 `null` 保留待核实。

Supply the full schema shown in the examples. Use mm, s, N, MPa, kg and J and the derived units on the keys. Input is limited to 1 MiB. The requirement digest covers `requirements` alone. The canonical input digest also binds geometry, revision, drives, capacities, sequencing, service and readings. An upstream `source_sha256` can be a lowercase digest or `null`. Verify the upstream file separately.

The fixture origin is midway between the support bottoms, Z up. Bridge, support and optional post dimensions are full local X, Y, Z extents. Left and right centers are at negative and positive half span. Posts start on the bridge, directly above the feet. Use `null` when absent. Specify ring ID, OD and height, ram diameter and height, and home Z at the working face. The resultant offset is in the fixture frame. The solids remain concentric.

Transport X follows the feed and Y points toward OK. For fixture Y feed, map transport (x,y,z) to fixture (−y,x,z). X feed uses identical frames. Interface ports are in fixture coordinates. Motion, jaw sizes, obstacle boxes, stop positions and CSV trajectories use transport coordinates. The inlet and outlet are at opposite pitches. The nominal schedule shows OK. Mirror moving Y coordinates for NG while fixed obstacles stay put. The decks must be flush with the bridge.

Drives supply speed, acceleration, braking and total travel. Geometry supplies Z stroke and the independent jaw openings. Capacities, handoff times, clearance of the outlet and permit signals are assumptions. One serial moves at a time. External loading and clearing mechanisms remain outside the model. Unknown permits stay unresolved.

## 算法及范围 / Methods and limits

| 输出 / Result | 如何核算 / Interpretation |
|---|---|
| `cycle` | 每段静止起止，峰速取给定速度和 √(加速度×距离) 中较小者，累加加减速、匀速、升卸压和停留。行程不足时只走实际可达距离。后续载荷和时序均为条件试算。 Each move starts and ends at rest with a triangular or trapezoidal profile. Sum ramps, cruise, pressure changes and dwell. The approach is capped at available travel. Later actions and forces are conditional estimates. |
| `load_path` | 支反力 F(1/2 ± x/L)。压力按环面积 A 与截面二次矩 I 取 F/A ± FeR/I，各脚按矩形全压面线性分布。负压意味着全接触假设失效。 Simple line reactions use the fixture X offset. Annular pressure uses mean plus or minus the linear moment term. Each rectangular foot carries the Y eccentricity. Predicted tension invalidates full bearing. |
| `handling` | 夹爪仅移料。按环质量、滑动阻力、加速与制动校核切向夹持和横向法向力。孔半径 r 最多从外圆半径 R 上截去 2 asin(r/R) 的弧，余接触凸包内切半径下界为 √(R²−r²)。按爪中高处受力估计倾覆偏移上界。 Transport checks friction, acceleration and braking loads. Jaws carry no test reaction. A circular bore removes at most the stated arc of outer bearing edge. Compare the remaining support radius bound with an overturning estimate at jaw mid-height. |
| `sweep` | 逐段核全部实例对，含带件、空爪及两路停车分支。每段相对运动仅沿一个轴。环与矩形的平面投影由最近和最远角点半径区间与环带比较，按单调分支用 60 次二分求最小间隙。压头取圆柱，桥板孔保守填实，其他件取箱体。许可接触仅容许 10⁻⁸ mm 浮点余量。 Each pair translates along one relative axis per interval. For a rectangular footprint, use its nearest point and farthest corner relative to the ring axis. Minimize the larger outer or bore gap on a monotone branch by 60 bisections. Use a solid cylinder for the ram, a filled bridge hole and boxes elsewhere. Intended contact allows 10⁻⁸ mm roundoff. |
| `sweep.pair_minima` | 见证 `spatial_fraction` 是位移比例。负数是投影重合指标，不能当成真实侵入深度或体积。 A witness fraction is spatial. A negative gap signals overlapping projections and axial overlap. It does not measure penetration depth or volume. |
| `faults` | 触发点是该段时间比例。延迟期按继续加速至限速估算，再匀减速至停。超力按跳闸阈值加延迟期最大给定升压率估算，另算支承和卸载时间。 Triggers use fractions of move time. The delay bound includes continued acceleration to the speed cap, then constant braking. A force trip uses the threshold plus the larger declared ramp rate over the delay. Check reactions and relief separately. |
| `service` | 单独假设空台、退回、隔离、约束。核对残能下降、给定测值、检修与手动复位时序。矩形探头沿工装 +Y 到两脚前表面并退出。 An isolated empty setup checks residual energy, reported measurement, access and manual reset. A probe box reaches each foot along fixture +Y and withdraws. No jam recovery or automatic restart is modeled. |
| `flow` | 保压读数含不确定度，整段在窗内为 OK，整段在外且未超限为 NG。跨限、读数缺失、超力、误投或出口无确认均停止流转。交接失败后其余读数仍单独审查。 A hold interval wholly inside the window passes. A wholly external interval below the trip limit rejects. An ambiguous or missing reading, trip or route discrepancy blocks flow. Later supplied records remain subject to separate checks. |

许可贴合包括支脚和导柱与桥板、台面连接、环与台面和夹爪、压头接近至回升阶段与环，以及探头与目标支脚。故障各自独立，只核指定触发时刻。名义运动到初触，施力段保持刚体位姿。未核真实变形、压配、预紧、导向公差、夹爪偏心、控制器、硬件性能、实体防护和维修可操作性。禁止据此投产或安全放行。

Intended contacts cover posts and feet on the bridge, adjoining deck surfaces, the ring on its seat and jaws, the ram against the ring from approach through retraction, and the probe on its target. Faults are independent injections at the supplied instants. The rigid pose stays at first contact through force control. Actual deformation, interference fits, preload, guidance tolerances, off-center gripping, controls, protection, hardware performance and service operations require separate evidence. No production or safety release is issued.

读数达到跳闸值就判超力。仅不确定区间上界达到跳闸值也隔离待核。 A reading at or above the trip threshold halts the trace. If only its upper uncertainty bound reaches the trip threshold, quarantine it for review.
