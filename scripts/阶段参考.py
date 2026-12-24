"""从两份参考原文提取当前阶段的连续段落。无需访问学习状态。"""
import argparse
from pathlib import Path
import re


COMMON = ("# 状态与交接", "## 调用方式", "## 记录与推进", "### 缩小范围", "## 八个阶段的接入")
PAUSE = "#### 暂停与恢复复核"
HANDOFF = {
    1: (),  # 目标展示和确认在通用的“记录与推进”中
    2: ("### 起点小测",),
    3: ("### 阶梯与单元", "#### 阶梯交接"),
    4: ("### 阶梯与单元", "#### 单元交接"),
    5: ("### 主题检验", PAUSE),
    6: ("### 主题速查表",),
    7: ("### 费曼复述", PAUSE),
    8: ("### 路线收尾",),
}


def sections(path):
    """保留标题和正文，跳过围栏代码内的标题。遇到结构错误不返回残缺说明。"""
    parts = {}
    fence = None
    for line in path.read_text(encoding="utf-8-sig").splitlines(keepends=True):
        if fence:
            if re.fullmatch(fence, line.strip()):
                fence = None
        elif marker := re.match(r"^ {0,3}(`{3,}|~{3,})", line):
            run = marker[1]
            fence = run[0] + "{" + str(len(run)) + ",}"
        elif re.match(r"^#{1,6} ", line):
            key = line.strip()
            if key in parts:
                raise ValueError(f"{path.name} 有重复标题 {key}")
            parts[key] = []
        if parts:
            parts[key].append(line)
    if fence:
        raise ValueError(f"{path.name} 存在未闭合的代码块")
    headings_only = {"# 状态与交接", "## 接入字段", "### 阶梯与单元"}
    for heading, lines in parts.items():
        if heading not in headings_only and not "".join(lines[1:]).strip():
            raise ValueError(f"{path.name} 缺少正文 {heading}")
    return {k: "".join(v).rstrip() for k, v in parts.items()}


def stage_references(folder, stage, quality, *, common=True):
    if stage not in HANDOFF:
        raise ValueError("阶段须为 1 至 8")
    state = sections(folder / "状态与交接.md")
    fields = "## 接入字段"
    expected = set(COMMON) | {fields} | {h for group in HANDOFF.values() for h in group}
    if diff := expected.symmetric_difference(state):
        raise ValueError(f"状态与交接.md 标题与阶段映射不符 {sorted(diff)}")
    headings = list(COMMON) if common else []
    if HANDOFF[stage]:
        headings.extend((fields, *HANDOFF[stage]))
    result = {"链接基准目录": str(folder)}
    if headings:
        result["状态与交接"] = "\n\n".join(state[h] for h in headings)
    if quality:
        rules = sections(folder / "知识范围与教学验收.md")
        title = "# 知识范围与教学验收"
        numbered = {}
        for heading, text in rules.items():
            if heading == title:
                continue
            match = re.fullmatch(r"## ([1-8]) .+", heading)
            if not match or int(match[1]) in numbered:
                raise ValueError(f"知识范围与教学验收.md 阶段标题异常 {heading}")
            numbered[int(match[1])] = text
        if title not in rules or numbered.keys() != HANDOFF.keys():
            raise ValueError("知识范围与教学验收.md 缺少总则或阶段")
        result["知识范围与教学验收"] = rules[title] + "\n\n" + numbered[stage]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=int, choices=HANDOFF)
    parser.add_argument("--新版", action="store_true", help="仅质量版本为 1 时使用")
    args = parser.parse_args()
    try:
        refs = stage_references(Path(__file__).resolve().parents[1] / "references",
                                args.stage, args.新版)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("\n\n".join(refs.values()))
