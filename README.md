# 个人学习助手

**简体中文** · [English](README.en.md)

告诉 Codex 你想学什么、学完想独立做成什么。助手会把目标拆成小任务，带你逐个练习，再换一个场景，看看你能否自己完成。

> 用 $personal-learning-controller 带我学 Python。我是零基础，想学会用 Python 处理 Excel 表格，按商品汇总每月的销售额。

## 一次学习是什么样的？

以这张销售表为例，助手可能先问你「同一种商品出现了好几行，哪些数字应该加在一起？」等你说清思路，再演示做法，请你自己写代码。接下来，它可能把任务改成「按门店汇总」，让你试着独立完成。

- **按基础选起点。** 零基础可以跳过小测。你和助手一起确认要学哪些内容、学到什么程度。
- **一次练一个小任务。** 助手根据你的回答给提示，遇到困难就回到缺少的基础知识，再换题检验。
- **随时停下，接着学。** 助手会保存进度和上次没答完的问题。在原项目和原对话发送「继续上次的学习」即可。换目标时请新开对话。
- **留下能复习的笔记。** 每个学完的主题都有一页速查表和详细笔记。你还会用自己的话把做法讲给别人听，这一步叫费曼复述。

## 八个学习阶段

确认目标 → 起点小测（可跳过） → 制定学习路线 → 分单元练习 → 主题检验 → 整理速查表 → 费曼复述 → 总结学习成果

每学完一个主题，就从下一个主题的单元练习继续。所有主题结束后，助手会对照最初的目标总结成果。

## 看一次完整示例

[阅读八阶段模拟对话](示例/教学对话.md)，看看学员怎样从「只算最后一笔」学到独立检查分组。数据均为虚构，可以运行笔记里的 Python 代码核对结果。

[学习阶梯](示例/01_个人学习阶梯.md) · [主题速查表](示例/02_主题速查表_分组汇总.md) · [路线收尾](示例/03_学习路线收尾.md) · [完整笔记与代码](示例/04_完整学习笔记.md)

## 安装

选择一种方式即可。首次安装请在学习项目根目录操作。如果已有同名目录，请先备份本地改动，避免覆盖。升级到 1.2.0 时请更新整个技能目录并重启会话进程，保留原工作区的学习记录。

已安装 Node.js 和 npm 时，可以用下面的命令把当前版本复制到 `.agents/skills/personal-learning-controller`。`skills@` 后面的数字指定安装工具版本。

```sh
npx --yes skills@1.12.2 add KYF5264/personal-learning-controller -a codex -y --copy
```

要安装固定版本，请从 [v1.2.0 发布页](https://github.com/KYF5264/personal-learning-controller/releases/tag/v1.2.0) 下载技能压缩包，解压到 `.agents/skills/`。确认该目录下有 `personal-learning-controller/SKILL.md`。也可以用 Git 克隆仓库。

```sh
git clone https://github.com/KYF5264/personal-learning-controller.git .agents/skills/personal-learning-controller
```

### 只用 Python 运行

没有 Node.js 时，选压缩包或 Git 安装。在学习项目根目录用 Python 3.12 运行以下命令，即可读取示例对话的进度。正式学习时请换成宿主提供的固定对话标识。

```sh
python -B -X utf8 .agents/skills/personal-learning-controller/scripts/学习入口.py --thread demo:lesson-01
```

使用常驻快速入口或 npm 安装工具时需要 Node.js。Codex 可以读取原对话日志。其他宿主需要提供可信的可见消息记录，才能核验确认和展示。详见[跨平台接入指南](跨平台接入.md#中文)。

安装后，在 Codex 中打开项目，新建对话，发送页首的示例，或把示例换成你自己的目标。技能的教学参考文件使用简体中文。

## 学习记录与隐私

助手会把进度、作答和学习成果保存在学习项目根目录的 `learning_artifacts/` 下。删除这个目录会丢失进度。若学习项目使用 Git，请在**学习项目根目录**的 `.gitignore` 中加入以下一行。技能子目录里的忽略规则无法覆盖项目根目录的学习记录。

```gitignore
/learning_artifacts/
```

有关各阶段的操作与验收条件，请查看[技能入口](SKILL.md)和[状态与交接说明](references/状态与交接.md)。

[更新记录](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md) · [自动测试](https://github.com/KYF5264/personal-learning-controller/actions)

## 开源许可

本项目采用 [MIT 许可证](LICENSE)。分发本软件或其重要部分时，请保留版权和许可声明。
