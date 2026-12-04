# 贡献指南

Python 3.12，使用 `uv sync --locked --extra desktop` 安装，
在环境中执行 `python -m pytest`。改动控制在需求范围内，重构不顺带改模型、阈值或字段含义。

保留原音、原始识别、schema v4 未知值、旧记录读取、选区与视图分离及显示对齐不改测量的合同。
新增语言判断需说明依据和局限；测试加入现有 pytest，默认不依赖个人文件、网络或大模型。
完整推理和麦克风验收单列。不要提交个人录音、数据库、日志、模型或本机路径。

贡献说明应包含问题、最终行为、实际执行的检查和平台缺口；公共变更更新 CHANGELOG.md。
贡献按 GPL-3.0-or-later 提供，保留第三方许可与署名。目前无 CLA。
代码和普通问题位于 [lianchenlong/language-analysis](https://github.com/lianchenlong/language-analysis)；
安全问题按 SECURITY.md 私密报告，不要直接公开漏洞细节。
