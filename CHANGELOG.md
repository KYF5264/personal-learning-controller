# 更新记录 · Changelog

## v1.3.2

- 薄弱点按未练过、最久未练的顺序轮换。同一知识点连续两次仍有困难时先补讲。自选练习与用户指定的间隔保持不变。
- 单门课程进度异常时，暂存它的待答题并列出原因。其余课程可以继续复习。恢复后重新核对证据再接题。
- 小测会核对讲清和变化任务的作答编号及考点。复习时，两段证据都不能只用简单应答。
- 旧复习档案可继续使用。标准 UUID 路径不变。旧版曾把部分非标准标识解析成同一个 UUID。升级后这些标识会分别建立进度，旧记录保留在原路径。请先备份 learning_artifacts，再核对旧记录的归属。详见[复习指南](复习与评测.md#中文)。

### English

- Weak points rotate from unpracticed to least recently practiced. Two consecutive difficulties prompt an explanation. Manual selection and user-defined intervals remain available.
- A course with inaccessible progress is reported separately. Its question is held while other courses continue. Evidence is checked again on recovery.
- Baseline checks require distinct responses for explanation and transfer on the same skill. Review rejects simple acknowledgements in either excerpt.
- Existing review profiles and standard UUID paths remain valid. Nonstandard IDs previously parsed as UUIDs now use separate progress paths. Back up learning_artifacts and check ownership before reusing records from the old paths. See the [review guide](复习与评测.md#english).

## v1.3.1

- 目标、阶梯和范围确认遇到犹豫或反对时停留在当前阶段，支持「我同意这份计划」等明确答复。
- 复习时检查明显未作答的表述、重复或重叠的证据片段。未通过检查时保留待答和薄弱记录。
- Node.js 入口找不到 `python` 时尝试 `python3`。已启动的进程异常退出时不会重发写请求。新增只有 `python3` 的 Linux 检查。

### English

- Goal, plan and scope checks now hold on ambiguous or negative replies and accept explicit plan approval.
- Independent review checks reject obvious non-answers and duplicate or overlapping excerpts. Failed checks preserve pending work and weak points.
- The Node.js entry tries `python3` when `python` is missing. A crash after launch never replays a write. Added a Linux check with only `python3` available.

## [v1.3.0](https://github.com/KYF5264/personal-learning-controller/releases/tag/v1.3.0)

- 新增[跨对话复习档案](复习与评测.md#中文)，按原单元证据筛选知识点，支持自选和薄弱点练习、恢复待答和查看历史。
- 复习默认关闭，没有预设间隔。仅按学习者给出的天数计算日期，用完即停。
- 新增[教学规则评测](scripts/教学评测.py)，用模拟案例复查掌握判定。原有八阶段及进度格式不变。

### English

- Added [opt-in review profiles](复习与评测.md#english) with source evidence checks, manual selection, targeted practice, pending questions and history.
- No preset intervals. Dates use only the learner's chosen day counts and stop when the sequence ends.
- Added [reproducible teaching checks](scripts/教学评测.py) with synthetic cases. Existing stages and course storage formats are unchanged.

## [v1.2.0](https://github.com/KYF5264/personal-learning-controller/releases/tag/v1.2.0)

- 新增[纯 Python 单次入口与接入指南](跨平台接入.md#中文)，保留 Node.js 快速入口及原命令行。
- 将 Codex 日志读取与其他宿主的可见消息导出集中到独立模块，保留原有确认和展示核验。
- 按教学职责拆分阶段门禁，保留旧函数入口和两种进度格式。升级请完整替换技能目录，不能只更新主脚本，否则会缺少新模块。
- 集中重复教学指引，压缩示例排版。快速入口复用已展示且未变化的长目标、单元详情和主题资料。

### English

- Added a [Python-only entry and host guide](跨平台接入.md#english). Existing Node.js and command-line interfaces remain available.
- Isolated Codex logs and host-provided visible transcripts from teaching logic. Approval and display checks still apply.
- Split stage checks by responsibility while retaining the previous API and both progress formats. Replace the full skill directory when upgrading so all new modules are present.
- Consolidated repeated guidance and shortened example formatting. The fast entry reuses unchanged long goals, unit details and topic data after display.

## [v1.1.0](https://github.com/KYF5264/personal-learning-controller/releases/tag/v1.1.0)

- 增加项目级一行安装命令和独立技能压缩包。已有安装可继续使用，学习记录无需迁移。
- 增加[模拟教学对话](示例/教学对话.md)、学习阶梯、速查表、收尾记录和可运行的学习笔记。
- 增加阶段读取、资料复用、接答和示例测试，以及 Windows、Linux、macOS 自动测试配置。
- 补充[贡献指南](CONTRIBUTING.md)。技能入口、教学参考文件、运行脚本和状态格式保持不变。

### English

- Added one-command project installation and a standalone skill archive. Existing installations need no progress migration.
- Added a [scripted lesson](示例/教学对话.md), learning plan, quick reference, final review and runnable notes.
- Added tests for stage loading, material reuse, answers and examples, with automation for Windows, Linux and macOS.
- Added [contribution guidelines](CONTRIBUTING.md). The skill entry, teaching references, runtime scripts and saved state format are unchanged.
