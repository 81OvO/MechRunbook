# 多轴工序与故障回放 / Multi-axis cycle review

```sh
python -B -m mechrunbook cycle tools
python -B -m mechrunbook cycle run examples/cycle/line.json
```

```python
import json
from pathlib import Path
from mechrunbook.cycle import run

request = json.loads(Path("examples/cycle/line.json").read_bytes())
result = run(request)
assert result["nominal"]["cycle_s"] == 2.7
assert result["faults"]["TestStop"]["stop_positions_mm"]["Gauge"] == 12.5
assert result["status"] == "UNVERIFIED"
```

## 示例与用途

[示例](line.json)中，虚构的试样台送件、降下量头、检查标签、抬起并回位。工序在动作完成时释放所占空间。模型周期 2.7 s，额定节拍余量 0.3 s。台面运动两次共 1.6 s，量头两次共 0.8 s，读码 0.2 s。计算耗电 120 × 1.6 + 15 × 0.8 + 25 × 0.2 = 209 J，耗气 60 × 0.8 / 60 = 0.8 NL。仅计已声明动作的固定需求，待机功率和泄漏量需另计。

在 1.1 s 注入停机，量头已从 0 移到 10 mm。以 50 mm/s 匀减速 0.1 s，再滑行 2.5 mm。停机位置为 12.5 mm。此后只回放恢复分支。将 `Air.drain_W` 从 10 改为 4，到 2.5 s 的模型残能仍有 8 − 4 × 1.1 = 3.6 J。即使输入测值为零，验证仍失败。把 `reset.manual` 改为 false 或复位后添入 `start`，该分支也会失败。示例中的测值为合成数据。

## 输入与边界

1. 使用 schema 1、来源 `source` 和 `basis`（assumed 或 documented）。命令行可用 `-` 读标准输入。轴、信号、能源、作业和故障 ID 均以字母开头，后续为 ASCII 字母、数字、下划线或连字符，最多 48 字符，各类内部忽略大小写不得重名。范围为 1 至 32 轴、1 至 64 信号、1 至 16 能源、3 至 512 条事件、最多 32 个故障分支，每支最多 128 条动作。
2. `events` 以 0 时刻 `start` 开始，最后以 `end` 检查复位与节拍。绝对时刻 `at_s` 非递减。同一时刻先结清完工作业，再按输入顺序处理外部事件。作业区间左闭右开。时间、位置、速率和供给均以有理数比较，不使用隐含舍入公差。
3. `move` 从当时的实际位置到 `target_mm`，耗时为绝对位移除以正速率。轴按给定速度匀速运动，检查行程、载荷、速度上限及重复占用。`process` 按给定时长运行。两者都检查 `after` 已完成、`zones` 没有其他作业占用、同时功率和标准体积流量未超限。只在活动区间内占用声明区域。静止件占用、扫掠体相交与人员通道另查。
4. `signal` 写入传感数据。每次启动和运行中的信号变化都重查 `requires`。未知值用 null。回放在首个受阻事件停止，保留当时轴状态和原因，不把受阻记录解释为设备已停。周期结束时所有作业应完成、传感器应恢复初值、所有轴至少运动过一次并到达 `end_mm`。往复轴的末位通常为 `home_mm`，连续输送轴可用一个周期内累计位移表示。按动作实际持续时间累计耗电与耗气。
5. 每个 `faults` 分支从原始初态重新运行，触发前只执行时刻严格更早的外部事件。触发时先结清同刻完工，再打断其余作业，不执行后续生产事件。支持 `estop`、`trip`、`guard_open`。触发时至少一轴应在运动。各轴可选 `delay_s`，默认为零，随后以 `stop_s` 匀减速到零。检查延时加制动时间及余程，按当时带符号的速度计算制停位置。停止时间与减速度曲线必须另有依据。
6. `actions` 使用同一绝对时钟。脚本只核对假设的检修记录。全部停止后，逐源检查 `isolate`、`drain`、`verify`。残能模型为初值减去排放功率乘排放时间，最低为零。模型与 `measured_J` 均需满足限值。缺测留待核实。正常开门记录要求所有能源已验证，开门触发的故障仍须独立核实全部能源才能进入 `service`。检修后检查 `leave`、`close_guard`、逐源 `restore`、`clear` 和手动 `reset`。复位只到 READY，停机位置保持原值，无自动回原或重启。没有故障分支时保留覆盖缺口。

查看 `nominal.events` 和 `faults[id].events`，再读 `failed`、`pending`、`field_checks`。出口 0 仅为工具目录，1 为模型失败，2 为格式错误，3 为离线未验。即使筛查通过，整体仍为 UNVERIFIED。该工具不生成控制程序，不执行隔离或动作。真实安全回路、故障响应、残能、锁具、可达距离、再启动许可与现场规程均须独立验证。无安全或制造放行。

## English reference

The synthetic fixture indexes a sample under a label gauge. The five operations take 2.7 s, leaving 0.3 s. The two table moves consume 192 J, the two gauge moves 12 J and the scan 5 J. Air demand is 0.8 normal litres. At 1.1 s the gauge has moved 10 mm. Linear braking from 50 mm/s over 0.1 s adds 2.5 mm. Its interrupted position stays at 12.5 mm after a manual reset.

Use the example as a closed schema. Declare the initial and required end position, travel, speed, load, active power, normal air flow and stopping time for each axis. Represent continuous transport by total travel per cycle. Movements use a constant signed velocity with duration derived from displacement. Processes use a fixed duration. Jobs hold their declared zones and resources over half-open intervals. Count concurrent demand and integrate consumption over actual elapsed intervals. Check travel and occupancy of stationary geometry separately.

Events use nondecreasing absolute seconds. At equal times complete jobs before processing new requests in input order. Start at zero. For each job check completed predecessors, exclusive zones and boolean permits. Recheck active permits whenever a signal changes. Null means unknown. End with all axes exercised at their declared endpoints, all jobs finished and initial sensor states restored. A blocked trace preserves the state at the first obstruction. It cannot demonstrate a physical stop.

Each independent fault replays the original prefix. An interruption follows completions at the same instant and takes priority over new commands. It must interrupt active motion. Each moving axis travels at the prior speed during the optional delay, then brakes linearly to zero. Signed overrun equals velocity times delay plus half the braking duration multiplied by velocity. Verify stopping time and travel limits. No later production events execute in that branch.

Recovery actions use the same clock. The model checks recorded isolation, draining and verification for every declared energy source after all motion ceases. Remaining energy is the nonnegative part of initial energy minus constant dissipation rate times elapsed drain time. Both modeled and reported energy must be within limits. Changing the example air drain rate to 4 W leaves 3.6 J at verification and blocks service. A missing measurement remains unresolved. A guard-opening fault leaves the guard open but grants no service access. Check service exit, closure, restoration, fault clearance and manual reset. READY does not move axes or permit automatic restart. Any restart request in the recovery trace fails.

Exit 0 is reserved for tools, 1 for failed replay, 2 for input errors and 3 for offline evidence. Inspect nominal and fault events alongside failed, pending and field checks. The program issues no machine commands and gives no authorization. Validate braking, sensing, actual energy isolation, interlocks, risk distances, homing and restart independently.
