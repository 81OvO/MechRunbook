# MechRunbook

**供 AI Agent 和工程师按需调用的机械工程工具集。** 比较测量数据、求机构位姿、复核限值，或用已有结果生成报告。每项工具都能单独调用，批处理可选。

[English](README.en.md) · [Agent 调用说明](.agents/skills/mechrunbook/SKILL.md) · [完整使用指南](GUIDE.md) · [贡献指南](CONTRIBUTING.md) · [MPL-2.0](LICENSE)

**0.11.0 候选版** · Python 3.12 标准库 · JSON 命令行与 Python API · 可选 Adams 和 SOLIDWORKS 集成

## 第一次运行

[预发行版与校验值](https://github.com/81OvO/MechRunbook/releases) · [更新日志](CHANGELOG.md)

下载源码包后，在解压目录执行第三行即可。准备 Git 和 Python 3.12。在终端执行以下命令即可离线比较两列数据，无需安装依赖包或 CAD。

~~~sh
git clone https://github.com/81OvO/MechRunbook.git
cd MechRunbook
python -B -m mechrunbook compare examples/compare-pass.json
~~~

[输入样例](examples/compare-pass.json)把毫米观测值与厘米参考值逐点比较。第二个点偏差最大，恰好等于 5 µm 容差，因而通过。下表列出返回 JSON 的关键字段。

| 输入文件 | `worst_index`（从 0 起） | `actual` | `limit` | `status` | 退出码 |
| --- | ---: | ---: | ---: | --- | ---: |
| [compare-pass.json](examples/compare-pass.json) | 1 | 0.005 mm | 0.005 mm | PASS | 0 |
| [compare.json](examples/compare.json) | 1 | 0.020 mm | 0.005 mm | FAIL | 1 |

把命令末尾的文件名换成 `compare.json` 即可复现越界。比较前请确认两列的物理量、基准、采样时刻和顺序一致。

## 按问题选择工具

交给 Agent 时，先让它阅读 [SKILL.md](.agents/skills/mechrunbook/SKILL.md)。下面是一条可以直接交给它的请求。

> 只做离线计算。用仓库里的曲柄滑块示例，求曲柄转到 90° 时的滑块位移，给出单位和命令，说明这个结果能验证什么。

~~~sh
python -B -m mechrunbook sw linkage-pose examples/sw/linkage/slider.json --phase 90
~~~

[这组参数](examples/sw/linkage/slider.json)返回 **28.1754 mm**。这里的 `SOLVED` 表示位姿已算出，`cad_started` 和 `motion_verified` 都是 `false`。

下表省略共同前缀 `python -B -m mechrunbook`。Windows 也可使用 [MechRunbook.ps1](MechRunbook.ps1)。

| 目标 | 入口 | 示例与说明 |
| --- | --- | --- |
| 发现可用能力和参数 | `tools`、`sw tools`、`adams tools` | [命令与 Python API](GUIDE.md) |
| 求曲柄滑块位移或四连杆摆角 | `solve` | [机构参数](examples/solve.json) |
| 复用已有解，试验新限值 | `check` | [原限值](examples/limits.json) · [收窄限值](examples/narrow.json) |
| 将已有判定导出为 HTML 和 CSV | `report` | [报告和文件约定](GUIDE.md) |
| 绘制可交互的机构简图 | `sw linkage-view` | [平面连杆](examples/sw/linkage/README.md) |
| 组合交错轴与径向凸轮 | `sw mate-compose`、`sw mate-train-cycle` | [双工位直动机构](examples/sw/mates/radial_train/README.md) |
| 求偏心盘凸轮的行程与压力角 | `sw mate-compose`、`sw mate-cam-cycle` | [两级齿轮与凸轮](examples/sw/mates/cam_train/README.md) |
| 按轴线、端面和直边组合配合 | `sw mate-catalog`、`sw mate-compose` | [双齿条传动](examples/sw/mates/transmission/README.md) |
| 编辑装配副本、检查选点和传动关系 | `sw mate-patch`、`sw mate-edit`、`sw mate-pick`、`sw mate-diagnose` | [使用指南](GUIDE.md) · [错误传动示例](examples/sw/mates/diagnostics/README.md) |
| 检查配合、自由度与联动证据 | `sw mate-list`、`sw drag-check` | [装配示例](examples/sw/mates/README.md) · [运动验收](examples/sw/motion/README.md) |
| 生成 Adams 模型或复核已有求解结果 | `adams build`、`adams check` | [Adams 示例](examples/adams/README.md) |

## 看一份完整报告

~~~sh
python -B -m mechrunbook run examples/batch.json --out work/demo
~~~

打开 `work/demo/report.html`，可查看曲线、限值和最差点。[四个合成工况](examples/batch.json)中，滑块偏差和摇杆角度范围各有一个越界例。预期 **2 PASS、2 FAIL**，整批退出码为 `1`。再次运行请换用新目录，工具会拒绝覆盖已有结果。

## 验证范围

| 能力 | 已验证 | 仍需注意 |
| --- | --- | --- |
| Python 核心 | Python 3.12 离线单元测试通过 | `PASS` 仅覆盖输入中指定的判据 |
| Adams 2024.1.1 | 两种平面机构共 722 个采样点完成实算与交叉复核 | 实际调用求解器需要本地安装和授权 |
| SOLIDWORKS 版本 | 推荐 2023 SP5 和 2024 SP4，可指定其他正式版本。先用 `sw probe` 检查安装，再做[离线构建](native/README.md) | 本版使用 2023 SP5 接口库编译。2024 SP4 未在目标安装编译或实测 |
| 交错轴与双工位 | 14 个实例、30 项配合，1∶30 传动。两路错相 90°，各约 6 mm 行程 | 仅离线核对，含停歇、反向和同步位移。未生成真实齿形，客户机实测待验 |
| 两级减速与凸轮 | 减速比 6，偏心盘名义行程 8.107 mm。另有 143 实例的齿轮列通过离线检查 | 仅适用生成圆盘的外圆接触。客户端创建、拖动和重开待验证 |
| 双齿条传动 | 六个实例、十二项配合。输入 1 mm 时，名义输出 2.5 mm。选边、锁转和方向反例已离线核对 | 原生宿主已编译，实际选边、方向和重开待验证 |
| 四杆机构 | 基于 0.7.0 的独立验收构建在 2023 SP5 上测得正反转各超过一圈，另存后重开可继续拖动 | **现场 ERROR/2**。应用关闭时出现堆损坏。普通用户手拖、全程干涉及其他三种机构的实机结果待验证 |

原生作业涉及本机工程软件。运行前阅读[原生组件说明](native/README.md)和[装配宿主说明](native/mates/README.md)。曾出现退出异常和清理超时，遇到异常请停止并保留记录，勿自动重试。仓库不附带商业软件、商业授权文件或私有模型。

## 参与项目

欢迎用最小合成示例[报告问题](https://github.com/81OvO/MechRunbook/issues/new)或扩展机构。提交前请阅读[贡献指南](CONTRIBUTING.md)。项目采用 [Mozilla Public License 2.0](LICENSE)。
