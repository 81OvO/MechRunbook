# 让 Agent 选择 Adams 工具

从包含 `mechrunbook` 的项目根目录调用。每条命令可独立选择，只有 `adams run` 会启动求解器。

| 想做的事 | 示例 |
| --- | --- |
| 查命令和输入结构 | `python -m mechrunbook adams tools` |
| 只看本机启动器是否匹配，许可证保持未检查 | `python -m mechrunbook adams probe` |
| 离线生成滑块的 ADM、ACF 文件 | `python -m mechrunbook adams build examples/adams/slider.json --out inspect-slider` |
| 直接求解滑块，自动从 JSON 建模 | `python -m mechrunbook adams run examples/adams/slider.json --out run-slider` |
| 直接求解四连杆 | `python -m mechrunbook adams run examples/adams/rocker.json --out run-rocker` |
| 复读一份已有的完整记录 | `python -m mechrunbook adams read run-slider` |
| 用 Python 对照滑块的全部采样点 | `python -m mechrunbook adams check run-slider --tolerance 0.0001 mm` |
| 将摇杆角度的逐点误差保存到新目录 | `python -m mechrunbook adams check run-rocker --tolerance 0.0001 deg --out diff-rocker` |

可以把任意示例 JSON 交给 `build` 或 `run`，也可以用 `-` 从标准输入读取。每次写入均需新目录。`run` 只从参数重建，不能执行已有的 ADM、ACF 或任意脚本。`read` 和 `check` 只读取已保留的整套结果。示例公差用于复现采样对照，工程验收公差由使用者给出。

## 联仿检查

[Controls 和 Simulink 适配器](controls/README.md)使用独立的配置和本机授权软件。离线入口 `python -m mechrunbook adams controls-check MODEL.adm CONFIG.json [--msg RUN.msg]` 对应 Python 的 `adams.controls_check(model, config, msg=None)`。下文的独立求解安装范围仅适用于 `adams run`。

## 模型与输出

- 一个案例输入 `id`、`mechanism`、`parameters`、`period_s` 和 `steps`。长度可用 um、mm、cm、m。周期取 0.001 到 86400 秒，步数为 4 到 36000 的整数。计算单圈，首尾均采样。每个参数为物理量，禁止额外偏置和判定阈值。
- 曲柄绕原点逆时针匀速旋转。两端铰接的连杆由两销之间的定长约束表示。求解器计算其余位置。滑块沿 x 轴移动，以外止点向内为正。四连杆采用上支，按固定轴正 x 方向逆时针计算摇杆角。要求全周可转并避开死点。
- `observations.csv` 包含 `phase_deg` 与 `observed_mm` 或 `observed_deg`。Adams R3 文本保存约六位有效数字。几何闭合检查考虑了量化误差。`check` 直接使用各点观测值比较，公差越小越容易受文本精度影响。这里仅验证平面运动学采样，未验证受力、惯性、接触、干涉或连续区间极值。
- `PREPARED` 表示已建模，`SOLVED` 表示有可复核的求解记录。只有 `check` 返回所给公差下的 `PASS` 或 `FAIL`。正常退出码为 0，超差为 1，错误为 2。
- `manifest.json` 记录启动器摘要、退出码和关键文件摘要。`read` 重建输入，复核诊断、时间轴、曲柄相位、连杆几何、CSV 和摘要。摘要用于发现记录变化，无法证明记录来源。原始日志含本机和用户信息，保留在本地。

## Windows 实机前提

只支持可信本地固定磁盘下 `Program Files/MSC.Software/Adams Modeler/2024_1_1` 的已匹配 `common/mdi.bat` 和有效许可。请串行运行，选择本地不含空格的 ASCII 新目录。批处理使用一次性 NTFS 目录联接和独立临时目录。遇到 180 秒超时，启动器会被终止，子进程退出未经确认。此时保留现场，确认本次进程和许可已经释放后再重试。

## Python 复用

```python
from mechrunbook import adams
from mechrunbook.crosscheck import check_adams

# 复用已有结果，无需在此主机安装 Adams。
case, phases, observations, stages = adams.verified_series("run-slider")
print(case["id"], phases[0], phases[-1], max(observations), stages)
print(check_adams("run-slider", [0.0001, "mm"])["status"])
```

`adams.tools()`、`adams.probe()`、`adams.build(case, out)`、`adams.run(case, out)`、`adams.read(folder)` 同样可按需调用。
