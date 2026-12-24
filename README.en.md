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

## The eight stages

Set a goal → Take an optional assessment → Plan your learning path → Practice individual units → Check the topic → Create a quick reference → Teach it back → Review your results

For each new topic, you return to unit practice. After the last topic, the assistant reviews your work against your original goal.

## Installation

Run this command from the root of your learning project. Use an empty destination to avoid mixing versions.

```sh
git clone https://github.com/KYF5264/personal-learning-controller.git .agents/skills/personal-learning-controller
```

Make sure both `python` and `node` are available. The entry point was tested on Windows with Python 3.12.10 and Node.js 24.14.0. The full workflow requires a stable Codex conversation ID and permission to read the local conversation log. Without it, the assistant cannot verify your approval of the goal and learning path or confirm that the full quick reference and final report were shown.

Open the project in Codex, start a conversation, and send the example above or substitute your own goal. The teaching references are written in Simplified Chinese.

## Progress and privacy

The assistant saves progress, answers, and study materials in `learning_artifacts/` at the root of your learning project. Deleting this folder removes your progress. If the project uses Git, add the following line to the **learning project's root** `.gitignore`. The skill's own ignore rules do not cover that folder.

```gitignore
/learning_artifacts/
```

For the stage requirements, see the [skill instructions](SKILL.md) and [progress and handoff guide](references/状态与交接.md).

## License

This project uses the [MIT License](LICENSE). Include the copyright and permission notices in all copies or substantial portions of the software.
