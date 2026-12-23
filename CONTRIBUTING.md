# 参与 MechRunbook

[中文首页](README.md) · [English overview](README.en.md) · [工具指南](GUIDE.md)

欢迎补充可复现的工况、改进文档，或扩展 Agent 能独立调用的工具。请用合成数据复现问题，让没有商业工程软件的贡献者也能参与。

## 报告问题

在 [Issues](https://github.com/81OvO/MechRunbook/issues) 搜索相似问题。新问题请提供以下信息。

- 提交号或版本、操作系统、Python 版本。涉及外部软件时注明版本和补丁级别。
- 最短命令与可公开的输入。注明单位、基准、采样顺序、机构支路和限值中与问题相关的部分。
- 预期值、实际值、退出码和 JSON 中的 `status`。区分离线计算、模拟检查与实机观察。

请勿公开凭据、授权文件、客户模型、原始日志、内存转储或完整的本机路径。发现敏感信息时，避免将原文粘贴到公开议题。

## 在本地检查

在仓库根目录使用 Python 3.12。下面的检查无需启动工程软件。

~~~sh
python -B -m unittest discover -s tests
python -B -m mechrunbook compare examples/compare-pass.json
python -B -m mechrunbook compare examples/compare.json
~~~

最后两条命令应分别返回 `PASS/0` 和 `FAIL/1`。后一条特意测试越界。写入报告时请使用新目录，例如 `work/trial-01`。

## 提交变更

1. 从最新的 `main` 创建工作分支，保持一次变更聚焦一个问题。
2. 新增机构可参考 [Mechanism 定义](mechrunbook/model.py)和 [API 扩展示例](tests/test_api.py)。为新判据覆盖边界相等、越界和无效输入，并写明单位。
3. 修改 CLI 或 JSON 字段时，检查 [Agent 调用说明](.agents/skills/mechrunbook/SKILL.md)、[使用指南](GUIDE.md)及对应示例。保留单项调用能力。
4. 运行相关测试并用 `git diff --cached --stat` 检查提交范围。拉取请求里列出复现命令、结果和未验证项。原生功能请注明使用模拟数据还是实际运行，分别报告计算、保存、重开和退出状态。

请确保有权按 [MPL-2.0](LICENSE) 提交相关内容。第三方依赖或示例应标明来源和许可证。不要提交厂商 SDK、互操作程序集、编译产物或专用模型。
