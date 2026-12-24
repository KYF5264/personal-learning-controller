"""个人学习助手 · 目标与阶梯。"""

import 教学质量 as quality
from contextlib import contextmanager
import hashlib
from html import escape
import os
from pathlib import Path
import re
import tempfile
import unicodedata
from uuid import uuid4
import 学习基础 as core
from 学习基础 import (
    STAGES, GOAL_FIELDS, require, content_digest, text_value, text_list, indexed,
    previous_handoff, confirmed_goal, artifact_directory, artifact, check_goal, withdrawn,
    route_topics, unit_abandoned,
)
from 起点小测 import (
    baseline_findings,
)
from 证据核验 import (
    answer,
)


def check_ladder(state, ladder):
    require(isinstance(ladder, dict), "缺少学习阶梯")
    levels = ladder.get("层级")
    require(isinstance(levels, list) and levels, "缺少学习阶梯层级")
    topics, known_units, covered_gaps = [], set(), set()
    for level in levels:
        require(text_value(level.get("阶段成果")) and text_value(level.get("进阶标准")), "层级缺少阶段成果或进阶标准")
        text_list(level.get("应掌握"), "层级应掌握内容")
        text_list(level.get("常见错误"), "层级常见错误", allow_empty=True)
        for topic in indexed(level.get("主题"), "主题").values():
            require(text_value(topic.get("名称")), "主题缺少名称")
            text_list(topic.get("须掌握"), "主题须掌握要点")
            covered_gaps.update(text_list(topic.get("起点缺口"), "主题起点缺口", allow_empty=True))
            for unit_id, unit in indexed(topic.get("单元"), "单元").items():
                require(unit_id not in known_units, f"单元编号重复：{unit_id}")
                require(text_value(unit.get("小目标")) and text_value(unit.get("对应目标步骤")), f"单元目标资料不完整：{unit_id}")
                for field in ("讲解顺序", "完成标准", "知识点"):
                    text_list(unit.get(field), f"单元 {unit_id} 的{field}")
                assigned_gaps = text_list(unit.get("起点缺口", []), "单元起点缺口", allow_empty=True)
                require(set(assigned_gaps) <= set(topic["起点缺口"]), "单元起点缺口须引用本主题的小测原文")
                prerequisites = text_list(unit.get("前置单元"), "前置单元", allow_empty=True)
                require(set(prerequisites) <= known_units, f"前置单元须排在 {unit_id} 之前")
                known_units.add(unit_id)
            topics.append(topic)
    if state.get("质量版本"):
        quality.check_plan(state, ladder)
    indexed(topics, "全路线主题")
    baseline = baseline_findings(state)
    gaps = set(baseline["具体缺口"])
    mastered = set(baseline["已掌握"])
    marked = set(text_list(ladder.get("已掌握"), "阶梯已掌握内容", allow_empty=True))
    require(gaps <= covered_gaps, "阶梯还未纳入全部起点缺口")
    require(covered_gaps <= gaps, "起点缺口须沿用小测结论")
    require(mastered <= marked, "阶梯还未保留全部已掌握内容")
    require(marked <= mastered, "已掌握标记须沿用小测结论")


def preview_digest(state, root, work, *, ladder_data=None):
    if state["阶段"] == 1:
        content = work.get("目标")
        check_goal(content)
        if state.get("质量版本"):
            quality.check_range(work)
            content = [content, work["知识地图"], work["范围复查"]]
    else:
        ladder = work.get("学习阶梯")
        check_ladder(state, ladder)
        if ladder_data is None:
            ladder_data = artifact(state, root, "01_个人学习阶梯.md").read_bytes()
        content = [ladder, hashlib.sha256(ladder_data).hexdigest()]
    return content_digest(content)


def ladder_preview(state, root, ladder, *, revised=False):
    if not revised:
        check_ladder(state, ladder)
    goal = confirmed_goal(state)
    mastered = ladder["已掌握"]
    to_review = [point for point in mastered if state["掌握状态"].get(point) == "待补学"] if revised else []
    lines = ["# 个人学习阶梯", "", f"目标：{goal['目标任务']}", "", "原定验收标准"]
    lines.extend(f"- {text}" for text in goal["验收依据"])
    lines += ["", "已掌握：" + ("、".join(point for point in mastered if point not in to_review) or "暂无")]
    if to_review:
        lines.append("待补学：" + "、".join(to_review))
    for level in ladder["层级"]:
        lines += ["", f"## {level['阶段成果']}", "", f"应掌握：{'、'.join(level['应掌握'])}",
                  f"常见错误：{'、'.join(level['常见错误']) or '暂无'}", f"进阶标准：{level['进阶标准']}"]
        for topic in level["主题"]:
            lines += ["", f"### {topic['名称']}", "", f"须掌握：{'、'.join(topic['须掌握'])}",
                      f"起点缺口：{'、'.join(topic['起点缺口']) or '暂无'}"]
            for unit in topic["单元"]:
                lines += ["", f"- 单元 {unit['编号']}：{unit['小目标']}", f"  - 对应目标：{unit['对应目标步骤']}",
                          f"  - 讲解顺序：{'、'.join(unit['讲解顺序'])}", f"  - 知识点：{'、'.join(unit['知识点'])}",
                          f"  - 前置单元：{'、'.join(unit['前置单元']) or '无'}"]
                if state.get("质量版本"):
                    points = previous_handoff(state, 1)["知识地图"]
                    lines.append("  - 学习深度：" + "、".join(k + "（" + points[k]["深度"] + "）" for k in unit["知识点"]))
                if unit.get("起点缺口"):
                    lines.append(f"  - 起点缺口：{'、'.join(unit['起点缺口'])}")
                lines.append("  - 完成标准")
                lines.extend(f"    - {text}" for text in unit["完成标准"])
    if revised:
        excluded = [unit["小目标"] for topic in route_topics(state) for unit in topic["单元"]
                    if unit_abandoned(state, unit["编号"])]
        if excluded:
            lines += ["", "## 经确认移出必学范围", ""]
            lines.extend(f"- {title}" for title in excluded)
        lines += ["", f"当前位置：{STAGES[state['阶段'] - 1][0]}。", "下一步：按保留的学习范围接续当前进度。"]
    else:
        first = ladder["层级"][0]["主题"][0]["单元"][0]
        lines += ["", "当前位置：确认学习阶梯。", f"下一步：{first['小目标']}。这一步对应目标中的「{first['对应目标步骤']}」。"]
    folder = artifact_directory(state, root)
    path = folder / "01_个人学习阶梯.md"
    require(path.resolve().parent == folder and not path.is_symlink(), "阶梯文件须位于本对话的产物目录")
    return path, ("\n".join(escape(line, quote=False) for line in lines) + "\n").encode("utf-8")


def write_artifact(path, data):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@contextmanager
def publish_ladder(path, data):
    old_data = path.read_bytes() if path.exists() else None
    if old_data == data:
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    write_artifact(path, data)
    try:
        yield
    except Exception:
        if path.is_file() and not path.is_symlink() and path.read_bytes() == data:
            if old_data is None:
                path.unlink()
            else:
                write_artifact(path, old_data)
        raise


def confirmation_message(state, root, work, prepared):
    question = prepared["提问"]
    if state["阶段"] == 1:
        goal = work["目标"]
        lines = ["# 学习目标", ""]
        lines.extend(f"- {field}：{escape(goal[field], quote=False)}" for field in GOAL_FIELDS[:-1])
        lines.append("- 验收依据")
        lines.extend(f"  - {escape(text, quote=False)}" for text in goal["验收依据"])
        if state.get("质量版本"):
            lines.extend(quality.scope_lines(work))
        lines += ["", question]
        return "\n".join(lines)
    path = artifact(state, root, "01_个人学习阶梯.md")
    body = path.read_text(encoding="utf-8-sig")
    return body.rstrip("\n") + f"\n\n{question}\n\n[查看学习阶梯](<{path.as_posix()}>)"


def prepare_confirmation(state, root, checkpoint, work, question):
    require(text_value(question), "请登记完整展示后要询问的确认问题")
    publication = ladder_preview(state, root, work.get("学习阶梯")) if state["阶段"] == 3 else None
    digest = preview_digest(state, root, work, ladder_data=publication[1] if publication else None)
    prepared = checkpoint.get("确认展示", {})
    if (prepared.get("摘要"), prepared.get("提问")) != (digest, question):
        checkpoint["确认展示"] = {"摘要": digest, "标记": uuid4().hex,
                                  "提问": question, "登记版本": state["版本"] + 1}
        checkpoint.pop("确认", None)
        checkpoint.pop("确认凭证", None)
    return publication


GOAL_COMPONENT = (
    r"(?:学习对象|(?:学习)?目标(?:任务|类型)?|(?:学习)?用途|要解决的问题|学习范围|验收(?:标准|依据)"
    r"|(?:起点)?小测|(?:学习)?(?:阶梯|路线)|(?:第[一二两三四五六七八九十\d]+|最后一)(?:[项条]|(?:个)?(?:主题|单元|层级)))"
)
GOAL_CHANGE = r"(?:改|调整|替换|更换|换(?:成|掉)|删|移除|去掉|加上|增加|补上|跳过|省略|取消|另议|待定)"
GOAL_CONFIRMATION_CONFLICT = re.compile(
    rf"""
    [?] | (?:不|没|未|暂缓|拒绝)\s*(?:确认|同意|认同|认可|接受)
    | (?<!不)但(?!愿) | 不过 | 然而 | 反对 | 不按 | 不合适 | 不符合 | 不可用
    | 前提是 | 前提条件 | 条件是 | 为(?:前提|条件) | 除非
    | (?:再|才)(?:能|算|会)?(?:正式)?\s*(?:确认|同意|认同|认可|接受)
    | (?:等|待|先|只有)[^,。.!;\n]*(?:再|才)(?:开始|继续|学习)
    | (?:只|仅|先)\s*(?:确认|同意|认同|认可|接受)
    | (?:确认|同意|认同|认可|接受)\s*(?:其中|部分|[前第][一二两三四五六七八九十\d]+(?:[项条]|(?:个)?(?:主题|单元|层级)))
    | (?:只|仅)\s*(?:采用|通过|保留|选|看)\s*(?:其中|部分|前|第|学习对象|用途|验收)
    | (?:只|仅)\s*(?:采用|保留|学(?:习)?|做)[^,。.!;\n]*(?:这个|这一个|一个|第[一二两三四五六七八九十\d]+个?)(?:主题|单元|层级)
    | (?:其余|剩下|其他)[^,。.!;\n]*(?:待确认|先放|不算|再说|还要考虑|另议)
    | {GOAL_COMPONENT}(?:里面?|中)?\s*(?:(?:先|再|还|可以|要|需要)\s*)?{GOAL_CHANGE}
    | (?:把|将)\s*{GOAL_COMPONENT}[^,。.!;\n]*?{GOAL_CHANGE}
    | (?:请|麻烦|能否|能不能|可否)\s*(?:(?:把|将)[^,。.!;\n]*?)?{GOAL_CHANGE}
    | (?:修改|调整|删除|删掉|去掉|更换|取消)\s*(?:一下|(?:这份|当前的?)?{GOAL_COMPONENT})
    | (?:^|[,。.!;\n])\s*(?:改成|改一下|换成|删掉|去掉|跳过小测|取消小测)
    | (?:还|尚)?(?:没|未)(?:有)?(?:想好|决定|看懂|考虑好)
    | (?:后面|之后|回头|以后|晚点)\s*再(?:看|想|决定|考虑|说)
    | \b(?:but|if|unless|provided\s+that|as\s+long\s+as|on\s+condition|except)\b
    | \b(?:only\s+(?:part|the\s+first|agree|confirm|accept)|(?:please|could\s+you|need\s+to)\s+(?:change|revise|edit|replace|remove))\b
    """,
    re.VERBOSE | re.IGNORECASE,
)
GOAL_CONDITIONAL_CLAUSE = re.compile(r"(?:^|[。.!;\n])\s*(?:我|我们)?\s*(?:前提|有条件|如果|假如|若是|倘若|要是|只要|只有)")


def standalone_confirmation(text, stage):
    if re.search(r"[?？\n]|(?:不|没|未|暂缓|拒绝)\s*(?:确认|同意|认可|接受)|"
                 r"但|不过|前提|除非|只确认|仅确认|部分|其中|反对|不按|不合适|不符合|不接受|不可用|"
                 r"(?:请|要|想|希望|需要)\s*(?:改|调整|替换)|改成|换成", text):
        return False
    lowered = text.casefold()
    exact = {
        "确认", "同意", "我确认", "我同意", "确认目标" if stage == 1 else "确认阶梯",
        "没问题", "没有问题", "可以", "可以的", "好", "好的", "行", "中", "没意见", "就这么定",
        "按这个来", "照这个来", "开始吧", "可以开始", "可以开始了",
        "ok", "okay", "yes", "yep", "sure", "lgtm", "looks good", "i confirm", "confirmed", "i agree", "go ahead",
    }
    if re.fullmatch(r"(?:我)?(?:确认|同意|认可)(?:这份|这个|该|当前的?|完整的?)?(?:学习)?计划"
                    r"|i (?:agree (?:with|to)|approve|confirm) (?:this|the) (?:learning )?plan", lowered):
        return True
    if lowered in exact:
        return True
    affirmative = r"(?:好(?:的)?|可以(?:的)?|没(?:有)?问题|行|ok(?:ay)?|yes|yep|sure)"
    if re.fullmatch(
        rf"(?:我)?(?:确认|同意|认可|{affirmative})[,。\s]*"
        r"(?:可以|请|就|那就|直接|现在)?(?:按这个|照这个)?(?:开始|继续|进行|来|执行)(?:学习|讲解|讲)?(?:吧|了)?",
        lowered,
    ):
        return True
    if stage == 1 and re.fullmatch(r"(?:我)?确认[。！!]\s*以上六项是(?:这次|此次)(?:要学的内容和)?(?:学习目标|验收标准)", text):
        return True
    subject = r"(?:学习)?目标(?:和(?:全部|[一二两三四五六七八九十\d]+(?:项|条))?验收标准)?" if stage == 1 else r"(?:学习)?(?:阶梯|路线)"
    qualifier = r"(?:以上(?:的)?|上面(?:的)?|刚才(?:展示的)?|刚展示的|所展示的|展示的|这[一]?(?:份|版|个)?|该|六项|完整)*"
    action = r"(?:开始(?:学习)?|继续(?:学习)?|学习|执行)?吧?"
    return bool(re.fullmatch(r"(?:我)?(?:确认|同意|认可|没问题|没有问题|可以)\s*(?:按|照|采用)?\s*" + qualifier + subject + action, text)
                or re.fullmatch(r"(?:我)?(?:确认|同意)\s*(?:按|照)\s*[^，,。！!]{1,28}" + subject
                                + r"(?:学习|开始学习|继续学习)", text)
                or re.fullmatch(r"(?:" + affirmative + r"[,，]\s*)?(?:就|可以)?\s*(?:按|照)\s*" + qualifier + subject
                                + r"(?:学习|开始(?:学习)?|继续(?:学习)?|执行|来)吧?", text, re.IGNORECASE))


REFUSAL = re.compile(
    r"不同意|不接受|不认可|不赞成|反对|拒绝|\b(?:disagree|reject|decline|do not agree|don['’]t agree)\b", re.I)
HESITATION = re.compile(
    r"再(?:想|看|考虑|研究|等等|决定)|先(?:想|看|考虑|不|等)|考虑一下|需要考虑|还要考虑|先缓缓|等我|犹豫|没决定|不想(?:学|开始|继续)|还(?:得|要)再|有疑问|再说|说不准|不确定"
    r"|\b(?:maybe|not yet|not now|later|unsure|not sure|think about|more time|hold off|need to think|not ready)\b", re.I)
# 只接受可辨认的补充用途或明确行动。未知后缀不能因句首肯定而放行。
PURPOSE = re.compile(
    r"(?:这(?:正是|正好|就是)|(?:我的|主要)?(?:用途|目的)是|我(?:想|要)(?:用|把|学|练习)|因为|为了|"
    r"(?:流程|方案|计划)不用变|我同意(?:刚)?展示的(?:全部|六项)|.+这是我想掌握的)"
    r"|(?:this is for|my goal is|i want to learn|because)\s+", re.I)


def confirmation_decision(text, stage):
    if not text_value(text):
        return "需要澄清"
    text = unicodedata.normalize("NFKC", text).strip().rstrip("。.!！")
    if text.casefold() in {"不", "不要", "no", "nope"} or REFUSAL.search(text) or withdrawn(text):
        return "明确拒绝"
    if GOAL_CONFIRMATION_CONFLICT.search(text) or HESITATION.search(text):
        return "需要澄清"
    if standalone_confirmation(text, stage):
        return "明确同意"
    parts = re.split(r"[。!;\n]|\.(?=\s|[^\x00-\x7f])", text, maxsplit=1)
    if len(parts) != 2 or not standalone_confirmation(parts[0].strip(), stage):
        parts = text.split(",", 1)
    if len(parts) == 2 and standalone_confirmation(parts[0].strip(), stage):
        tail = parts[1].strip()
        if (standalone_confirmation(tail, stage)
                or re.fullmatch(r"我确认这个范围|就按这份学|that works|let['’]s follow it", tail, re.I)
                or (PURPOSE.match(tail) and not GOAL_CONDITIONAL_CLAUSE.search(tail))):
            return "明确同意"
    return "需要澄清"


def explicit_confirmation(text, stage):
    return confirmation_decision(text, stage) == "明确同意"


def register_confirmation(state, root, checkpoint, work, response_id):
    from 题包隔离 import visible_confirmation

    response = answer(state, response_id, stage=state["阶段"])
    reply = response.get("原文")
    decision = confirmation_decision(reply, state["阶段"])
    require(decision == "明确同意", f"原始答复未明确确认当前完整内容（{decision}）")
    prepared = checkpoint.get("确认展示", {})
    digest = preview_digest(state, root, work)
    require(prepared.get("摘要") == digest and response["记录版本"] > prepared["登记版本"],
            "确认须对应最新完整展示后的原始答复")
    expected = confirmation_message(state, root, work, prepared)
    evidence = visible_confirmation(state["对话标识"], expected, reply, core,
                                    legacy_goal_marker=prepared["标记"] if state["阶段"] == 1 else None)
    # 兼容更新前已发出、仍在等待确认的学习阶梯。
    if not evidence and state["阶段"] == 3:
        path = artifact(state, root, "01_个人学习阶梯.md")
        legacy = expected + f"\n\n完整路径：{path}\n\n<!-- 学习阶梯展示:{prepared['标记']} -->"
        evidence = visible_confirmation(state["对话标识"], legacy, reply, core)
    require(evidence, "须在原学习对话完整展示该版本并取得其后的学习者确认")
    shown, confirmed = evidence
    checkpoint["确认"] = response_id
    checkpoint["确认凭证"] = {"摘要": digest, "标记": prepared["标记"], "展示消息编号": shown, "答复消息编号": confirmed}
    checkpoint["待答"] = None
