# MechRunbook · 更新日志 / Changelog

[预发行版与源码校验值 / Pre-releases and checksums](https://github.com/81OvO/MechRunbook/releases) · [Agent](.agents/skills/mechrunbook/SKILL.md) · [Guide](GUIDE.md)

## v0.7.0 · 装配副本与运动诊断 / Assembly editing and motion diagnostics

**实机失败 ERROR/2 · Native run failed.** SOLIDWORKS 2023 SP5 四杆副本更换止推后，保存、迁移重开与重建完成。仅观察到部分联动，第三段偏差 55.26°，退出时访问冲突 0xC0000005。已停测。普通客户端手拖与全行程未验证。齿轮、滑台和轴轮仅离线验证。

The four-bar copy retained four instances and seven mates after relocation. The third drag missed its target by 55.26°. SOLIDWORKS exited with an access violation. Testing stopped. Client dragging and full travel remain unverified. Use the offline examples.

- 新增受管副本编辑、运动诊断、投影选点与圆盘件。保留独立工具入口，复用工件请固定生成版本。
- Adds managed-copy edits, motion diagnostics, projected pick points and disk parts. Discover commands with `python -B -m mechrunbook sw tools`. Keep saved artifacts with their originating version.
- 176 项单测通过，265 次独立离线检查符合预期，含拒绝用例。176 unit tests passed. 265 independent offline calls matched expectations, including expected rejections.

## v0.6.0 · 原生装配配合 / Native assembly mates

- 新增多实例、几何面解析及原生配合工具。Agent 可按需调用，已有解请使用生成它的版本复核。
- Adds multiple instances per part, face resolution and native mates. Discover commands with `python -B -m mechrunbook sw tools`. Recheck saved results with the version that produced them.
- Python 3.12 下 145 项单测通过。145 offline unit tests passed on Python 3.12.

**实机结论 UNVERIFIED/3。** 首次制件失败且清理超时。SOLIDWORKS 2023 SP5 复测保存四杆装配并迁移重开，四实例七配合，重开警告 32，随后重建完成，初始静态干涉为零，应用退出 0。视口过小，未执行拖动。

The first part job failed and cleanup timed out. The controlled rerun saved and reopened the four-bar assembly after relocation. Rebuild completed after warning 32. The viewport was too small for dragging. Interactive motion and full-cycle clearance remain unverified.
