# Personal Learning Assistant

[简体中文](README.md) · **English**

Tell Codex what you want to learn and what you want to do on your own. The assistant breaks that goal into small tasks, guides you through practice, and checks whether you can apply what you learned in a new situation.

> Use $personal-learning-controller to teach me Python from scratch. I want to use Python to calculate monthly sales by product in an Excel spreadsheet.

## What a lesson looks like

For the example above, the assistant might ask, “If a product appears on several rows, which numbers would you add up?” Once you explain your approach, it can demonstrate the steps and ask you to write the code. Then you might try grouping sales by store on your own.

- **Choose a starting point.** Beginners can skip the initial assessment. You and the assistant agree on what to cover and how far to go.
- **Practice one task at a time.** The assistant gives hints based on your answers, revisits missing skills, and checks your understanding with a fresh exercise.
- **Pick up where you left off.** Progress and unanswered questions are saved. Return to the same project and conversation and say “Continue my lesson.” Start a new conversation for a different goal.
- **Keep notes for review.** Each completed topic comes with a one-page quick reference and detailed notes. You also explain the method in your own words as if teaching someone else. This is the Feynman technique.

## Review across conversations

> Add this conversation to a review profile called My Coding. Give me one new task on a point where I needed help.

Review is optional. Only conversations you add in the same workspace contribute. **There is no preset review interval.** Choose a point yourself or work on a weak point. Dates are calculated only when you supply intervals. Practice leaves your original course progress unchanged.

Weak points rotate from unpracticed to least recently practiced. If one course cannot be read, you can keep reviewing the others.

[Review guide and reproducible teaching checks](复习与评测.md#english)

## The eight stages

Set a goal → Take an optional assessment → Plan your learning path → Practice individual units → Check the topic → Create a quick reference → Teach it back → Review your results

For each new topic, you return to unit practice. After the last topic, the assistant reviews your work against your original goal.

## Explore a lesson

[Follow a scripted conversation](示例/教学对话.md) from a mistaken subtotal to an independent check. The sample uses fictional data. Run the Python in the notes to verify the results.

[Learning plan](示例/01_个人学习阶梯.md) · [Quick reference](示例/02_主题速查表_分组汇总.md) · [Final review](示例/03_学习路线收尾.md) · [Runnable notes](示例/04_完整学习笔记.md)

## Installation

Choose one method. For a fresh install, open your learning project's root folder. If you already have a copy, back up local changes before replacing it. Update the entire skill directory and restart the session process. Keep your existing progress in the project root.

With Node.js and npm installed, run this command to copy the current skill into `.agents/skills/personal-learning-controller`. The version after `skills@` pins the installer.

```sh
npx --yes skills@1.12.2 add KYF5264/personal-learning-controller -a codex -y --copy
```

For a fixed version, extract the skill archive from [v1.3.2](https://github.com/KYF5264/personal-learning-controller/releases/tag/v1.3.2) into `.agents/skills/`. Check that `personal-learning-controller/SKILL.md` is directly inside it. You can also clone the repository with Git.

```sh
git clone https://github.com/KYF5264/personal-learning-controller.git .agents/skills/personal-learning-controller
```

### Run with Python alone

Use the ZIP or Git method if you have no Node.js installation. Run the following from the project root with Python 3.12. It reads progress for a demonstration thread. For real lessons, use your host's stable conversation ID.

```sh
python -B -X utf8 .agents/skills/personal-learning-controller/scripts/学习入口.py --thread demo:lesson-01
```

The persistent fast entry and the npm installer require Node.js. Codex can use local conversation logs. Other hosts must supply trusted visible messages for approval and display checks. See [Python and host integration](跨平台接入.md#english) for details.

Open the project in Codex, start a conversation, and send the example above or substitute your own goal. The teaching references are written in Simplified Chinese.

## Progress and privacy

The assistant saves progress, answers, and study materials in `learning_artifacts/` at the root of your learning project. Deleting this folder removes your progress. If the project uses Git, add the following line to the **learning project's root** `.gitignore`. The skill's own ignore rules do not cover that folder.

```gitignore
/learning_artifacts/
```

For the stage requirements, see the [skill instructions](SKILL.md) and [progress and handoff guide](references/状态与交接.md).

[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Automated tests](https://github.com/KYF5264/personal-learning-controller/actions)

## License

This project uses the [MIT License](LICENSE). Include the copyright and permission notices in all copies or substantial portions of the software.
