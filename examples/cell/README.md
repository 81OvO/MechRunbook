# 同步分度线与逐件追踪 / Synchronous indexed cells

## 运行 / Run

~~~console
python -B -S -m mechrunbook cell tools
python -B -S -m mechrunbook cell run examples/cell/incorrect.json --out before
python -B -S -m mechrunbook cell run examples/cell/line.json --out after
python -B -S -m mechrunbook cell verify after --expect-sha256 <digest>
~~~

~~~python
import json
from pathlib import Path
from mechrunbook import cell

spec = json.loads(Path("examples/cell/line.json").read_bytes())
result = cell.run(spec)
assert result["screening_status"] == "PASS" and result["status"] == "UNVERIFIED"
report = cell.build(spec, out="review")
replay = cell.verify("review", expect_sha256=report["manifest_sha256"])
assert replay["verified"] and replay["flow"]["counts"] == {"OK": 3, "NG": 2}
~~~

`run` 省略 `--out` 时返回完整 JSON。输出目录须为新目录。`input.json`、`result.json`、`pitches.csv`、`trace.csv`、`inspections.csv` 和 `manifest.json` 均需保留。首次运行另存可信摘要。`verify` 从请求重算并逐字节比较。只给目录时核对内部一致性。  
Omit `--out` for the full report. Use a fresh directory and preserve all six files. Keep the trusted digest separately. Verification reconstructs the report, pitch table, serial trace, channel decisions and manifest. Without a pin it checks internal consistency.

| 返回码 / Exit | 含义 / Meaning |
|---|---|
| 0 | 工具发现成功。Tools are available. |
| 1 | `FAIL`，至少一项明确失效。A check failed. |
| 2 | `ERROR`，输入、命令或证据无效。Invalid request, command or evidence. |
| 3 | `UNVERIFIED`，离线研究或仍有缺测。Offline study or unresolved data. |

`screening_status` 单列逻辑检查的 PASS、FAIL 或 UNVERIFIED。即使逻辑通过，`status` 仍为 UNVERIFIED。工具不会连接控制器或出具制造、安全和投产许可。  
Inspect `screening_status` for the scoped verdict. A passing calculation still has overall status UNVERIFIED. This offline study does not connect to equipment or authorize production.

## 示例和边界 / Worked example

[修订算例](line.json)有上料、压装与测高、分流三个工位。每个分度占 3.2 s，两批分别四件和一件。各批排空后换型，换型记录持续 2.5 s。共九次分度，连同换型需 31.3 s。W2 压装力不足，W3 高度超差，两件分往 NG，其余三件往 OK。[错误算例](incorrect.json)保持同一要求和批次，将 W2 错送 OK，同时漏报两件需隔离的在制品。主流程在 11.6 s 阻断，故障分支另报漏件。

The three stations load, press and gauge, then sort. The two batches contain four and one serials. Nine pitches at 3.2 s and a 2.5 s tool change take 31.3 s. W2 has insufficient force and W3 fails the height check. Three serials go to OK and two to NG. The counterexample sends W2 to the wrong lane and omits two serials from an independent stop drill. The nominal flow blocks at 11.6 s. The fault drill also reports incomplete containment.

本例时长和传感器参数均为合成测试值。只处理固定节拍、单线、单件逐站移送，每站每拍最多一件。填充和排空时仍保留空工位的资源预约。每批的分度数为件数加站数再减一。出口在末站最后动作完成时记账，批次时长到最后一次确认结束。通道停留时间按无外部堵塞的被动释放估算。换型前检查出口尚存占用。未覆盖回流、返工、异步缓存、并行多托或控制器扫描抖动。  
All sample times and readings are synthetic. The model advances one serial per station per fixed pitch. Empty stations retain reservations during fill and drain. A lot of N items through S stations occupies N + S − 1 pitches. A serial exits at the end of the final station job. Batch time includes the final confirmation. Outlet holds assume passive clearance and are checked before access for a tool change. Recirculation, rework, asynchronous buffers, multiple carriers per station and controller jitter need separate models.

## 请求结构 / Request contract

- `schema` 为整数 1，`revision` 为设计版次。`requirements` 固定节拍、工位、测量规则、互锁、资源、出口与故障覆盖。`batches` 记录批次、配方、全局唯一的序号及读数。`plan` 提供周期、实装工装、换型记录、观测分流和各次故障隔离名单。开放项放入 `pending`。先比较 `requirements_sha256` 与 `batch_sha256`，再归因策略变化。设备限值、能源、初始许可和轴定义都计入要求摘要。
- `plan.cycle` 直接交给 [cycle](../cycle/README.md)。它按原始时间核对运动、动作先后、区域互斥、即时资源峰值和中途许可失效。`index`、各工位的 `jobs`、`barrier` 必须不重复地覆盖全部工作动作。动作允许首尾相接，工位之间可并行。每个工位按清单先后执行，分度先于工位，确认晚于工位。每根轴要能回到相同起点。`permits` 必须在所有动作期间监控，`interlocks` 增加逐动作条件。
- `resources` 为延伸占用的资源。`first` 动作开始取得一份，`last` 动作结束后再经过 `tail_s` 释放。以左闭右开区间精确统计所有前序周期延续的占用。`lanes` 分开给 OK 和 NG 的容量及离开时间。`routes` 给出控制记录中的出口，`null` 表示无确认。
- `recipes` 必须使用一致的工具位置和检测通道。`press` 绑定非末站的直线移动，输入按时间递增的三元组 `[相对秒, 位移mm, 力N]`。首末样本须覆盖全动作，核对测量间隔、单调位移、最大力、峰值下限、终位和误差。按梯形积分估计功。`measure` 输入单个毫米读数。整段误差带越界时分往 NG，跨限或缺测时 HOLD，超力或反向位移触发 TRIP。HOLD 与 TRIP 都暂停流转并隔离尚未分流的在制件。样本峰值不能证明采样间连续力界。
- `drills` 按名称匹配单周期的独立故障记录，并指定故障种类及所在动作。`containment` 给出批号、从 1 计数的拍号和需隔离的序号。故障必须落在有件工位动作内。先前已分流的件不再计入。相同时刻按停机优先。每个故障分支独立核对停机、能源、检修和手动复位，未安排故障演练时逻辑待核。
- `tooling` 按工装位置核对初始编号、偏差与不确定度。各后续批次均须给换型记录，时间从上一批次排空时算起。复用单周期的静止、隔离、消能、测量、开门、检修、恢复及手动复位约束。检修状态内才允许 `fit` 装入和 `check` 核验。每次装入使该位置旧核验失效。所有位置须按下一配方重新核对。复位仅回到待命，后续批次为另行计划。

Use integer schema 1. Keep the design revision, frozen requirements, batch readings, plan and open items distinct. Compare the requirement and batch digests before attributing a result to a strategy change. The requirement digest includes axis definitions, energy sources, limits and initial sensor states.

The [cycle](../cycle/README.md) solver checks the original motion, events, zones, peak demand and live permits. Partition every work event exactly once between the index sequence, station job lists and confirmation barrier. Jobs within a station are ordered. Different stations may run concurrently. All axes must return to their initial positions. Every job must monitor the mandatory permits plus any job-specific interlocks.

Resource holds start when the first job begins and end after the last job and its tail. Half-open intervals include carry-over from earlier periods. Outlet capacities and holding times are independent for OK and NG. An observed lane of `null` blocks release.

All recipes use the same tooling locations and inspection channels. A press channel is bound to an actual linear move before the final station. Supply strictly ordered triples of relative seconds, displacement in mm and force in N. Include both endpoints. Checks cover gaps, motion reversal, maximum force, minimum peak, final position and uncertainty. Work is estimated by trapezoidal integration. A measure channel takes a scalar in mm. A reading wholly beyond the size band leads to NG. Missing or ambiguous measurements lead to HOLD. Overforce or reverse travel triggers TRIP. Both interruptions quarantine all active serials. Recorded samples cannot establish a continuous force bound.

Fault drills name an event, fault kind, batch, one-based pitch and containment list. An injection requires an occupied station and a time strictly inside the selected job. Earlier departures are excluded. A stop wins a tie with dispatch. Drills retain the independent recovery evidence and cannot restart production. Omitting all drills leaves the scoped result unresolved.

Initial tooling must match the recipe identity, offset and measurement uncertainty. Every subsequent batch requires a changeover trace timed from the preceding drain. Existing isolation and energy checks are reused at rest. Access must wait for declared outlet holds. Installation and qualification are restricted to the service state. Installing a tool invalidates its previous check. Recheck every position for the next recipe. Manual reset ends in readiness only. Subsequent batches are separately scheduled.


## 中断与停止位置 / Interruption and stopping position

实际批次重放遇到超力、测量缺失、分流口满或出口错误时，按触发时刻回算当时正在运动的直线轴。查看 `flow.halt.axes` 的速度、触发位置、延迟与线性减速后的预测位置。若预测越过程序终点，另报未评估的越程。超出轴行程或停止时间上限时报告失败。纯计时工序没有动力学模型，不能从直线轴结果推断所有执行器已停止。该中断记录不含自动复位。

On an interruption such as excessive force, lost readings or a blocked outlet, the replay reconstructs each moving linear axis at the actual event time. The signed coast distance is velocity times the sum of delay and half the linear deceleration time. Check `flow.halt.axes` for the trigger and predicted positions. Overshooting the programmed endpoint adds a pending issue. Violating the travel or stopping time limit fails the check. Timed process envelopes have no braking model. The interruption record cannot assert a reset or a complete physical stop.
