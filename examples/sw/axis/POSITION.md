# 原生装配编辑与重放 · Native assembly positioning

## 只读复核

用 Python 3.12 从源码根目录运行。A 和 B 是两次受控运行的现场目录，各自包含原始 before、execute、after、checked 和 lab。P 为已验收的原点装配输入目录。三个目录可在复核时整套迁移。无需打开 CAD。原始事件里的绝对路径仅作比对。

```sh
python -B examples/sw/axis/position.py A --parent P
python -B examples/sw/axis/position.py B --parent A
python -B examples/sw/axis/stroke.py B
```

`position` 在新目录复制 13 件完整模型，要求已有 `build` 或 `variant` 严格收据，且没有图纸。更改丝杠属性和原生配合导程，重新打开副本。向经进程、线程、私有桌面和父窗口校验的视口发送鼠标消息。核对工作台选中、拉动、释放和重建后的真实变换以及非零位置保存结果。变动限于丝杠和总装。21 个采样核对相位、转向和五个随动件。另一次独立 `position-check` 在不同目录只读重开，核对父证据、14 个实例、15 项配合、材料密度、体积、限位、位置、姿态及该位置的干涉。不会连接现有会话。样件范围见 [图谱](graph.json)。

## 受控生成

沿用[原生实例入口](../advanced/run.py)和[轴系说明](README.md)的构建、环境、权限及隔离要求。仅在获准的专用测试环境使用。使用本副本重新构建宿主，先执行同一个宿主的 `--tool EXE --out DRY` 隔离演练。以下为添加到受控入口上的两组参数。P、A、B 分别作为独立父目录和两个全新输出。示例从 4 mm/转改到 5 mm/转。仅当第一轮严格审核通过才可运行第二轮。

```text
--axis position       --lead-mm 5 --source P --out A
--axis position-check --lead-mm 5 --source A --out B
```

宿主不加载 MechRunbook 执行插件。其他已配置的宿主加载项可能启动。只发送私有视口消息，不作真人手拖结论。未测异机。原生干涉检查仅限实测姿态，连续性取决于[另行验证的名义几何假设](stroke.md)。

## 退出故障

关闭全部自建文档后退出独立的建模调用栈，在宿主空闲阶段前清理工作器中不可达的 COM 包装对象。释放应用引用后，每 250 ms 读取进程 CPU 时间增量，至少观察 3 秒，连续 4 次增量不高于 32 ms 才记为低活动。12 秒内未达到则保留失败，仍须在身份复核后发出一次正常关闭请求。该阈值是本地诊断参数，不能证明进程内部所有任务完成。禁止将退出码 0 单独视为成功。沿用事件、输入、设置、Job 和输出检查，并核对两路退出观察及原始时间线。失败后保留所有原件并停止批次。不得补写 checked.json 或将强制处置记作正常退出。监督器 UNVERIFIED/3 表示局部组件检查通过，机械放行仍须单独评审。

## English

Use the three read-only commands above with Python 3.12. P is a strictly audited centred, model-only build or variant. A contains the pitch edit and B the independent read-only relocation. Use complete run directories with original receipts and logs. No CAD process is started by replay. Embedded paths are compared as evidence. Check the supplied parent explicitly to rehash its records.

For authorized local generation, follow the [axis setup](README.md) and the [controlled runner](../advanced/run.py). Rebuild the host from this source and first exercise isolation with the same executable. Supply the two sets of extra parameters above to separate controlled runs, each with a fresh output. This example changes the screw lead from 4 to 5 mm/rev. Only the screw and assembly may change. The second run requires a strict first receipt. The two private sessions do not load the MechRunbook execution add-in. Other configured components may load. Posted mouse events hit the owned child viewport. The audit checks 21 samples, measured transforms, direction, screw phase, follower motion, release, rebuild, saved travel, 13 files, 14 occurrences and 15 mates. Human dragging, a different computer and production safety remain unverified. Native interference is measured at the saved pose. See the [separate nominal sweep](stroke.md) for the geometric assumptions.

Document work returns from a separate call frame before the worker drains unreachable COM wrappers. After releasing the application wrapper, sample the child CPU time every 250 ms for at least 3 seconds. Four successive increments of at most 32 ms indicate low activity. Missing that interval within 12 seconds fails the check. A verified owner still receives one normal close request. Low activity cannot establish internal readiness. Verify both exit observers, events, inputs, settings, empty Job, outputs and chronology. Retain failures. Never issue replacement receipts. The optional `--functional` replay can separate a fully evidenced late access violation from the engineering observations. It cannot approve strict input or accept heap corruption. A clean component run retains UNVERIFIED/3. Intermittent shutdown faults preclude unattended operation.
