<div align="center">

# Personal Learning Controller

**A skill-based personal learning engine for any AI Agent — stop the illusion of competence**  
*Scope gap checks · Code-enforced mastery gates · Scenario-transfer verification · Reusable study assets*

[简体中文](README.md) · **English**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B%20Zero%20Deps-3776AB.svg)](跨平台接入.md#english)
[![CI](https://github.com/KYF5264/personal-learning-controller/actions/workflows/check.yml/badge.svg)](https://github.com/KYF5264/personal-learning-controller/actions)
[![Agent Skills](https://img.shields.io/badge/Compatible-All%20AI%20Agents-10B981.svg)](#quick-start)

[Why This Exists](#why-this-exists) · [8-Stage Loop](#the-8-stage-learning-loop) · [What You Keep](#4-structured-artifacts-you-keep) · [Quick Start](#quick-start) · [Review](#on-demand-cross-conversation-review) · [Sample Lesson](示例/教学对话.md)

</div>

---

## Why This Exists

Learning something new by chatting with AI usually hits the same trap: **it feels crystal clear while reading, falls apart when you try it alone, and disappears two days later.**  
Models are eager to agree with you. Say “got it,” or stumble to the right answer after heavy hints, and the chat gladly congratulates you and moves on.

**Personal Learning Controller** is not another “act as a Socratic tutor” prompt. It is a **local, code-gated learning engine** that plugs into any AI Agent supporting Skills or CLI tool calls:

| Dimension | Chatting with AI Directly | Generic Tutor Prompts | Personal Learning Controller |
|---|---|---|---|
| **Mastery criteria** | Gut feeling (“makes sense”) | Model whim — easy to relax | **Code-enforced gates**: explain in your own words + solve a changed scenario alone |
| **Resistance to sycophancy** | None — happily agrees | Rules drift in long threads | **Hard validation**: hinted answers never count as independent; contradictions trigger re-explanation |
| **Real hands-on proof** | Passive code reading | Verbal “done” passes | Practical objectives require verified **code, artifacts, or actual run output** |
| **Pause & resume** | Context evaporates | Manual recaps required | Local state saves progress and pending questions for **lossless resume anytime** |
| **Notes & review** | Buried in chat history | One-off summaries | Auto-generates **plan, cheat sheet, full notes, final report** + weak-point review |
| **Platform lock-in** | One chat window | Copy-paste everywhere | Open Agent Skills architecture — **works across AI Agents** |

---

## The 8-Stage Learning Loop

Every topic moves through a disciplined cycle: align scope → practice step by step → prove transfer in a new scenario → consolidate into lasting notes:

```text
1. Goal & Scope Audit ──▶ 2. Optional Baseline ──▶ 3. Learning Plan  ──▶ 4. 6-Step Unit Practice
                                                                                 │
8. Final Goal Audit   ◀── 7. Teach-Back Check  ◀── 6. Sheet & Notes  ◀── 5. Transfer Check
```

- **Beyond programming**: Built-in sourcing and demonstration patterns cover **languages & frameworks, software & new tools, math & science, economics & social science, languages & writing, books & courses, and hands-on procedures**.
- **Zero schedule pressure**: You decide how much to do and when to stop. No forced study streaks, timers, or pacing quotas.
- **No fake mastery**: Scenario transfer changes real constraints — not just names or numbers. Discovering a gap in a previously passed point downgrades it and fills the prerequisite first.

> Want to see it in action? [Explore a full scripted 8-stage lesson](示例/教学对话.md) where a learner goes from overwriting a subtotal with the last row to independently grouping and auditing sales data.

---

## 4 Structured Artifacts You Keep

Instead of scrolling through endless chat logs, every completed route leaves a compact, reusable set of local files under `learning_artifacts/` in your project root:

| Artifact | Purpose | Example |
|---|---|---|
| **Learning Plan** | What you will learn, how deep each point goes, and how mastery is measured | [01_个人学习阶梯.md](示例/01_个人学习阶梯.md) |
| **One-Page Cheat Sheet** | Core concepts, personal pitfalls, and 5 self-test questions with answers | [02_主题速查表_分组汇总.md](示例/02_主题速查表_分组汇总.md) |
| **Complete Study Notes** | Accumulated unit explanations, runnable code, and verified outputs | [04_完整学习笔记.md](示例/04_完整学习笔记.md) |
| **Final Route Review** | Evidence mapped back to your original goal, with untested boundaries stated honestly | [03_学习路线收尾.md](示例/03_学习路线收尾.md) |

---

## Quick Start

### Built for Any AI Agent

Follows the open **Agent Skills** convention. Its state machine and verification gates rely solely on the **Python 3.12+ standard library** (zero third-party dependencies), making it compatible with **Claude Code, Cursor, Codex, Antigravity, Windsurf, and any AI Agent supporting Skills or local CLI calls**.

### Step 1: Install into Your Learning Project

Choose one method from the root of your learning project to install into `.agents/skills/personal-learning-controller` (when upgrading, replace the whole skill directory and keep `learning_artifacts/` intact to preserve progress):

**Option 1: One-command install (requires Node.js)**

```sh
npx --yes skills add KYF5264/personal-learning-controller -y --copy
```

**Option 2: Git clone (Python-only — no Node.js needed)**

```sh
git clone https://github.com/KYF5264/personal-learning-controller.git .agents/skills/personal-learning-controller
```

**Option 3: Download a pinned release archive**

Grab the skill archive from the [Releases page](https://github.com/KYF5264/personal-learning-controller/releases) and extract it into `.agents/skills/` so that `.agents/skills/personal-learning-controller/SKILL.md` exists.

> For host transcript integration, the Python-only entry, and the optional Node.js fast entry, see the [Cross-Platform Integration Guide](跨平台接入.md#english).

### Step 2: Start Learning in Plain Language

Open your learning project in your AI Agent, start a new conversation, and try:

**Start a new route**
> Use `personal-learning-controller` to teach me Python. I'm a complete beginner and want to summarize monthly Excel sales tables by product and by store.

**Resume anytime** (return to the same project and conversation)
> Continue my last lesson.

**Switch to a new topic**
> Open a new conversation — each route keeps completely isolated progress.

*(Note: Built-in teaching reference docs are currently written in Simplified Chinese.)*

---

## On-Demand Cross-Conversation Review

Once you have finished multiple lessons, opt into a **review profile** to pool selected conversations in the same workspace and drill weak spots:

> Create a review profile called "My Coding" and include this conversation.  
> Pick one point from "My Coding" where I previously needed a hint and give me a new scenario to practice.

- **Off by default, no forced streaks**: Zero preset intervals. Dates are computed only if you explicitly supply day counts.
- **Targeted weak-point rotation**: Surfaces items that needed hints or felt difficult — unpracticed first, then least recently practiced. Two consecutive struggles trigger a targeted explanation before offering another try or a different topic.
- **Safe isolation**: Review scores stay separate from course progress. If one course's state file is temporarily unavailable, only its question is held while other courses keep working.

See the [Review Guide & Teaching Rule Evaluation](复习与评测.md#english) for full details.

---

## Local Privacy & Engineering Reliability

- **100% local data**: Progress, answers, notes, and review profiles live in `learning_artifacts/` at the root of your learning project. Delete the folder to erase everything. If your project uses Git, add this line to your project root's `.gitignore`:
  ```gitignore
  /learning_artifacts/
  ```
- **Reproducible rule checks & 3-OS CI**: Automated regression tests run across Windows, macOS, and Linux, alongside a deterministic teaching-rule benchmark (`python -B -X utf8 scripts/教学评测.py`) checking explanation depth, hands-on requirements, transfer, and contradiction blocking.

---

## Further Reading

- [Cross-Platform Integration Guide](跨平台接入.md#english) — Universal AI Agent setup, Python-only entry, and transcript evidence protocol
- [Review Guide & Teaching Rule Evaluation](复习与评测.md#english) — Opt-in review profiles, CLI schema, and rule benchmark
- [Skill Controller Spec](SKILL.md) · [State & Handoff Protocol](references/状态与交接.md) — Stage gates and internal data contract
- [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [MIT License](LICENSE)
