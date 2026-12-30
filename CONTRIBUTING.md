# 参与贡献 · Contributing

[简体中文](#中文) · [English](#english)

## 中文

### 提交前检查

- 请从最新的 `main` 创建分支。
- 提 Issue 或反馈问题时，用最小的模拟例子说明问题、预期行为和实际结果；涉及进度时，请写明学习阶段、操作顺序、操作系统以及 Python、Node.js 版本。
- **隐私红线**：请勿上传真实作答、会话日志、密钥或 `learning_artifacts/`。
- 修改教学规则时，请检查新路线、旧进度、暂停恢复和缺少证据时的处理。
- 修改阶段标题前，请先核对[阶段参考提取规则](scripts/阶段参考.py)，因为脚本按标题读取内容。

### 运行测试

在仓库根目录运行下方命令（CI 使用 Python 3.12 和 Node.js 24），请确认发现并运行了测试且全部通过：

```sh
python -B -X utf8 -m unittest discover -s 测试 -p "test_*.py" -v
```

### 合并请求

- 清楚说明改动范围、测试结果和仍未验证的场景。
- 修复问题时附带回归测试。
- 面向用户的文档改动请同步更新中英文版本。

---

## English

### Before submitting

- Branch from the latest `main`.
- Include a minimal synthetic example, expected behavior, and actual results. For progress issues, include the stage, steps, OS, Python, and Node.js versions.
- **Privacy rule**: Keep personal answers, conversation logs, secrets, and `learning_artifacts/` out of submissions.
- For teaching changes, check new routes, older progress, resumption, and missing evidence.
- Review the [section parser](scripts/阶段参考.py) before renaming headings because it reads sections by title.

### Running tests

Run the command below from the repository root (CI uses Python 3.12 and Node.js 24) and confirm that tests are discovered and pass:

```sh
python -B -X utf8 -m unittest discover -s 测试 -p "test_*.py" -v
```

### Pull requests

- Describe the change, test results, and remaining gaps.
- Include a regression test for fixes.
- Update both Chinese and English versions for user-facing documentation.
