# 参与贡献 · Contributing

## 提交前

请从最新的 `main` 创建分支。用最小的模拟例子说明问题、预期行为和实际结果。涉及进度时，请写明学习阶段、操作顺序、系统和 Python、Node.js 版本。请勿上传真实作答、会话日志、密钥或 `learning_artifacts/`。

在仓库根目录运行下方命令。测试使用 Python 3.12 和 Node.js 24。请确认测试数大于零。修改教学规则时，请检查新路线、旧进度、暂停恢复和缺少证据时的处理。修改阶段标题前，先核对[阶段参考提取规则](scripts/阶段参考.py)，因为脚本按标题读取内容。

## Before submitting

Branch from the latest `main`. Include a minimal synthetic example, expected behavior and actual results. For progress issues, include the stage, steps, OS, Python and Node.js versions. Keep personal answers, conversation logs, secrets and `learning_artifacts/` out of submissions.

Run the command below from the repository root with Python 3.12 and Node.js 24. Confirm that it discovers tests. For teaching changes, check new routes, older progress, resumption and missing evidence. Review the [section parser](scripts/阶段参考.py) before renaming headings because it reads sections by title.

```sh
python -B -X utf8 -m unittest discover -s 测试 -p "test_*.py" -v
```

## 合并请求 · Pull requests

说明改动、测试结果和仍未验证的场景。修复问题时附回归测试，面向用户的文档请同步更新中英文。

Describe the change, test results and remaining gaps. Include a regression test for fixes and update both languages for user-facing documentation.
