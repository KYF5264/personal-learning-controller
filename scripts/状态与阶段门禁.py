"""个人学习助手的本地状态与阶段门禁。"""

import argparse
import 教学质量 as quality
from contextlib import contextmanager, nullcontext
import hashlib
from functools import cache
from html import escape
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import unicodedata
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5


STAGES = (
    ("目标澄清", "personal-learning-goal"),
    ("起点小测", "personal-learning-baseline"),
    ("个人学习阶梯", "personal-learning-ladder"),
    ("学习单元", "personal-learning-unit"),
    ("主题深入逐题检验", "personal-learning-topic-check"),
    ("主题速查表", "personal-learning-cheat-sheet"),
    ("费曼复述", "personal-learning-feynman"),
    ("学习路线收尾", "personal-learning-wrap-up"),
)
GOAL_FIELDS = ("学习对象", "用途", "目标类型", "要解决的问题", "目标任务", "验收依据")
PERFORMANCE = ("独立完成", "提示后完成", "仍有困难")
SHEET_SECTIONS = ("定义", "概念与关系", "案例", "常见错误与个人误解", "使用前检查项", "自测题与答案")
SHEET_FILE_FIELDS = {"速查表", "速查表摘要", "核对项", "自测题数", "参考答案数"}
SHEET_DISPLAY_FIELDS = {"速查表已展示摘要", "速查表展示准备", "速查表展示凭证"}
WRAP_FILENAME = "03_学习路线收尾.md"
WRAP_CONTINUE_PROMPT = "看完收尾报告后，回复「完成」核验展示并检查结课条件。"
WRAP_TOOL_FIELDS = {"收尾已展示", "收尾展示准备", "收尾展示凭证", "收尾证据核验"}
TOPIC_INTEGRATED = ("跨单元", "综合场景")
TOPIC_VARIATIONS = ("变化任务", *TOPIC_INTEGRATED)
TOPIC_KINDS = ("讲清", *TOPIC_VARIATIONS, "诊断")
REVIEW_FAILURE_LIMIT = 2
HANDOFF_UPSERT_FIELDS = {
    2: {"逐项"},
    5: {"缺口复核", "提示后复核", "掌握证据"},
    7: {"掌握证据"},
}
INDEPENDENT_REQUIREMENT = re.compile(
    r"(?<!无需)(?<!不必)(?<!不要求)(?:独立(?!性|变量|事件|样本|成分)|自行(?!车)|无提示|不借助提示|不依赖提示)"
    r"|\bindependently\b|\bwithout (?:help|hints|assistance)\b", re.IGNORECASE
)


class GateError(ValueError):
    """进度记录或阶段切换条件未满足。"""


def require(condition, message):
    if not condition:
        raise GateError(message)


def content_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def text_value(value):
    return isinstance(value, str) and bool(value.strip())


def display_message_id(value):
    return text_value(value) and value.strip() != "无宿主日志_状态自证"


def text_list(values, label, *, allow_empty=False):
    require(isinstance(values, list) and (values or allow_empty), f"{label}缺失")
    require(all(text_value(value) for value in values), f"{label}包含空值或非文本")
    require(len(values) == len(set(values)), f"{label}包含重复项")
    return values


def indexed(items, label):
    require(isinstance(items, list) and items, f"{label}缺失")
    require(all(isinstance(item, dict) for item in items), f"{label}须使用对象列表")
    ids = text_list([item.get("编号") for item in items], f"{label}编号")
    return dict(zip(ids, items))


def new_state(thread):
    return {
        "对话标识": thread,
        "版本": 0,
        "质量版本": 1,
        "阶段": 1,
        "当前主题": None,
        "当前单元": None,
        "路线完成": False,
        "阶段记录": {},
        "单元进度": {},
        "掌握状态": {},
        "缺依据": {},
        "作答": {},
    }


FAST_SESSION = False


def read_state(path, thread):
    try:
        database = path.with_suffix(".sqlite3")
        if database.exists():
            import 增量进度
            require(not path.exists(), "同一对话存在两份不同格式的进度，请核对")
            state = 增量进度.read(database)
        else:
            state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return new_state(thread)
    require(isinstance(state, dict) and state.get("对话标识") == thread, "内部状态的对话标识不匹配")
    require(type(state.get("阶段")) is int and 1 <= state["阶段"] <= len(STAGES), "内部状态的阶段无效")
    return state


@contextmanager
def state_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import ctypes
        attributes = path.parent.stat().st_file_attributes
        if not attributes & stat.FILE_ATTRIBUTE_HIDDEN:
            if not ctypes.windll.kernel32.SetFileAttributesW(str(path.parent), attributes | stat.FILE_ATTRIBUTE_HIDDEN):
                raise ctypes.WinError()
    with path.with_suffix(".lock").open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield


def save_state(path, state):
    if path.name.startswith(".state_"):
        database = path.with_suffix(".sqlite3")
        if database.exists() or (FAST_SESSION and not path.exists()):
            import 增量进度
            require(not path.exists(), "同一对话存在两份不同格式的进度，请核对")
            return 增量进度.write(database, state)
    text = json.dumps(state, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    write_artifact(path, text.replace("\n", os.linesep).encode("utf-8"))


@cache
def module_directory(script):
    return Path(script).resolve().parents[1] / "references"


def stage_info(stage):
    title, slug = STAGES[stage - 1]
    entry = module_directory(__file__) / slug / f"{title}.md"
    try:
        info = entry.stat()
        available = stat.S_ISREG(info.st_mode) and info.st_size > 0
    except OSError:
        available = False
    return {"阶段": stage, "名称": title, "入口": str(entry), "可用": available}


def require_stage(stage):
    info = stage_info(stage)
    require(info["可用"], f"缺少{info['名称']} Skill 入口：{info['入口']}")


def checkpoint_key(state):
    keys = [str(state["阶段"])]
    if state["当前主题"] is not None:
        keys.append(state["当前主题"])
    if state["阶段"] == 4 and state["当前单元"] is not None:
        unit = state["当前单元"]
        owner = route_unit(state, unit)[0]["编号"]
        unit_key = json.dumps(["4", owner, unit], ensure_ascii=False)
        if unit_key not in state["阶段记录"]:
            # 兼容曾按当前主题保存的单元记录。
            for topic in route_topics(state):
                previous_key = json.dumps(["4", topic["编号"], unit], ensure_ascii=False)
                if previous_key in state["阶段记录"]:
                    return previous_key
        return unit_key
    return json.dumps(keys, ensure_ascii=False)


def current_checkpoint(state):
    return state["阶段记录"].get(checkpoint_key(state), {})


def previous_handoff(state, stage):
    return state["阶段记录"][json.dumps([str(stage)])]["交接"]


def confirmed_goal(state):
    revisions = state.get("范围修订", [])
    return revisions[-1]["目标"] if revisions else previous_handoff(state, 1)["目标"]


DIRECT_START = ("零基础", "主动跳过")


def baseline_mode(work):
    # 已有清单的旧会话沿用原流程。
    return work.get("起点选择", {}).get("方式") or ("完整小测" if work.get("能力清单") else None)


def baseline_findings(state, work=None):
    if work is None:
        work = previous_handoff(state, 2)
    mode = baseline_mode(work)
    if mode in DIRECT_START:
        return {"起点方式": mode, "已掌握": [], "具体缺口": []}
    unmeasured = baseline_unmeasured(state, work)
    conclusions = [item for key, item in work.get("逐项", {}).items() if key not in unmeasured]
    findings = {
        field: list(dict.fromkeys(value for item in conclusions for value in item[field]))
        for field in ("已掌握", "具体缺口")
    }
    if mode == "简短小测":
        findings["起点方式"] = mode
    if unmeasured:
        findings["待核实能力"] = [
            {"编号": key, "能力": ability["能力"], **unmeasured[key]}
            for key, ability in baseline_abilities(work).items() if key in unmeasured
        ]
    return findings


def artifact_directory(state, root):
    if state["阶段"] == 1:
        return None
    name = confirmed_goal(state)["学习对象"]
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:60].rstrip(" .")
    return root / "learning_artifacts" / f"{name or '学习对象'}_{state['对话标识']}"


def artifact(state, root, filename):
    require(text_value(filename) and not re.search(r'[<>:"/\\|?*\x00-\x1f]', filename), "产物文件名无效")
    folder = artifact_directory(state, root)
    path = folder / filename
    require(path.resolve().parent == folder, f"产物须位于本对话的产物目录：{filename}")
    require(path.is_file() and path.read_text(encoding="utf-8-sig").strip(), f"未找到完整的 {filename}")
    return path


def exact_fields(value, keys):
    return isinstance(value, dict) and value.keys() == keys


def check_goal(goal):
    require(exact_fields(goal, set(GOAL_FIELDS)), "目标须包含六项必填信息")
    require(all(text_value(goal[field]) for field in GOAL_FIELDS[:-1]), "目标存在空白项")
    require(goal["目标类型"] in ("理解型", "应用型", "两者兼有"), "目标类型无效")
    text_list(goal["验收依据"], "验收依据")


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
    if lowered in exact:
        return True
    affirmative = r"(?:好(?:的)?|可以(?:的)?|没(?:有)?问题|行|ok(?:ay)?|yes|yep|sure)"
    if re.fullmatch(
        rf"(?:我)?(?:确认|同意|认可|{affirmative})[,。\s]*"
        r"(?:可以|请|就|那就|直接|现在)?(?:按这个|照这个)?(?:开始|继续|进行|来|执行)(?:学习)?(?:吧|了)?",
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


def withdrawn(text):
    return re.search(r"撤回|撤销|收回|作废|算了|反悔|先别|先停|暂停|暂缓|先等等|先不开始|"
                     r"忽略.{0,12}(?:确认|同意)|(?:上一|前一|旧)(?:个|份)?版本|上一版|"
                     r"\b(?:withdraw|retract|never mind|previous version|hold on)\b", text, re.I)


def explicit_confirmation(text, stage):
    if not text_value(text):
        return False
    text = unicodedata.normalize("NFKC", text).strip().rstrip("。.!！")
    if GOAL_CONFIRMATION_CONFLICT.search(text) or withdrawn(text):
        return False
    if standalone_confirmation(text, stage):
        return True

    # Allow a standalone confirmation followed by a declarative explanation.
    sentence = re.split(r"[。!;\n]|\.(?=\s|[^\x00-\x7f])", text, maxsplit=1)
    if len(sentence) == 2 and standalone_confirmation(sentence[0].strip(), stage):
        explanation = sentence[1]
    else:
        lead, separator, explanation = text.partition(",")
        if not separator or not standalone_confirmation(lead.strip(), stage):
            return False
    return bool(explanation.strip() and not GOAL_CONDITIONAL_CLAUSE.search(explanation))


def register_confirmation(state, root, checkpoint, work, response_id):
    from 题包隔离 import visible_confirmation

    response = answer(state, response_id, stage=state["阶段"])
    reply = response.get("原文")
    require(explicit_confirmation(reply, state["阶段"]), "原始答复未明确确认当前完整内容")
    prepared = checkpoint.get("确认展示", {})
    digest = preview_digest(state, root, work)
    require(prepared.get("摘要") == digest and response["记录版本"] > prepared["登记版本"],
            "确认须对应最新完整展示后的原始答复")
    expected = confirmation_message(state, root, work, prepared)
    evidence = visible_confirmation(state["对话标识"], expected, reply, sys.modules[__name__],
                                    legacy_goal_marker=prepared["标记"] if state["阶段"] == 1 else None)
    # 兼容更新前已发出、仍在等待确认的学习阶梯。
    if not evidence and state["阶段"] == 3:
        path = artifact(state, root, "01_个人学习阶梯.md")
        legacy = expected + f"\n\n完整路径：{path}\n\n<!-- 学习阶梯展示:{prepared['标记']} -->"
        evidence = visible_confirmation(state["对话标识"], legacy, reply, sys.modules[__name__])
    require(evidence, "须在原学习对话完整展示该版本并取得其后的学习者确认")
    shown, confirmed = evidence
    checkpoint["确认"] = response_id
    checkpoint["确认凭证"] = {"摘要": digest, "标记": prepared["标记"], "展示消息编号": shown, "答复消息编号": confirmed}
    checkpoint["待答"] = None


def answer(state, response_id, *, stage=None, topic=None, unit=None, after=None, marks=None, kinds=None):
    record = state["作答"].get(response_id)
    require(record is not None, f"缺少对应的原始作答：{response_id or '未登记'}")
    require(stage is None or record["阶段"] == stage, f"作答阶段不符：{response_id}")
    require(topic is None or record["主题"] == topic, f"作答主题不符：{response_id}")
    require(unit is None or record["单元"] == unit, f"作答单元不符：{response_id}")
    require(after is None or record["记录版本"] > after, f"需要后续独立的作答记录：{response_id}")
    require(marks is None or record.get("表现") in marks, f"作答表现不足以支持此验收：{response_id}")
    require(kinds is None or record.get("题型") in kinds, f"作答题型不符：{response_id}")
    return record


def proof(state, evidence, *, business=False, independent=False, retell=None, after=None):
    require(isinstance(evidence, dict), "缺少掌握证据")
    fields = ("讲清", "变化", "业务") if business else ("讲清", "变化")
    marks = ("独立完成",) if independent else PERFORMANCE[:2]
    for kind in fields:
        evidence_answer(state, evidence.get(kind), marks=marks, after=after)
    require(retell is None or evidence["讲清"] == retell, "讲清证据须来自本次完整复述")


def evidence_answer(state, reference, *, marks=None, after=None):
    if isinstance(reference, str):
        return answer(state, reference, marks=marks, after=after)
    require(exact_fields(reference, {"分项"}), "证据须引用作答编号或作答分项")
    fragment = state.get("作答分项", {}).get(reference["分项"])
    require(fragment is not None, f"找不到作答分项：{reference['分项']}")
    original = answer(state, fragment["作答"], after=after)
    require(marks is None or fragment["表现"] in marks, f"作答分项表现不足以支持此验收：{reference['分项']}")
    return original


def selected_evidence(state, reference, original):
    return state["作答分项"][reference["分项"]] if isinstance(reference, dict) else original


def record_fragments(state, fragments):
    require(isinstance(fragments, list), "作答分项须为列表")
    stored = state.setdefault("作答分项", {})
    for fragment in fragments:
        require(isinstance(fragment, dict), "作答分项须为对象")
        require(set(fragment) <= {"编号", "作答", "原文片段", "附件", "定位", "表现", "考点", "核对"},
                "作答分项包含不支持的字段")
        key = fragment.get("编号")
        require(text_value(key), "作答分项须有稳定编号")
        original = answer(state, fragment.get("作答"))
        quote, attachment = fragment.get("原文片段"), fragment.get("附件")
        require(bool(text_value(quote)) != bool(text_value(attachment)), "作答分项须指向原文片段或原附件")
        if text_value(quote):
            require(quote in original.get("原文", ""), "作答分项片段须原样出现在原始作答中")
            require("定位" not in fragment, "原文片段无需附件定位")
        else:
            require(attachment in original.get("附件", []), "作答分项须引用原始作答的附件")
            require(text_value(fragment.get("定位")), "附件分项须说明核对位置")
        require(fragment.get("表现") in PERFORMANCE, "作答分项的表现标记无效")
        require(text_value(fragment.get("考点")) and text_value(fragment.get("核对")), "作答分项须说明考点和核对依据")
        if key in stored:
            require(stored[key] == fragment, f"已有作答分项不能被覆盖：{key}")
        else:
            stored[key] = fragment


def unit_coverage(state, unit, acceptance):
    require(isinstance(acceptance, dict), "缺少单元验收")
    require(set(acceptance) == set(unit["完成标准"]), "验收须逐项对应当前单元的全部完成标准")
    for criterion in unit["完成标准"]:
        item = acceptance[criterion]
        proof(state, item)
        coverage = item.get("覆盖")
        require(isinstance(coverage, list) and coverage, f"完成标准缺少逐项证据覆盖：{criterion}")
        require(all(isinstance(part, dict) for part in coverage), "证据覆盖须为对象列表")
        require(all(set(part) == {"标准片段", "证据", "核对"} for part in coverage), "证据覆盖须含标准片段、证据和核对")
        require(all(text_value(part["标准片段"]) and text_value(part["核对"]) for part in coverage), "标准片段和核对依据不能为空")
        require("".join(part["标准片段"] for part in coverage) == criterion, f"证据覆盖须按原文完整对应完成标准：{criterion}")
        require(sum(len(INDEPENDENT_REQUIREMENT.findall(part["标准片段"])) for part in coverage)
                == len(INDEPENDENT_REQUIREMENT.findall(criterion)), "独立要求须完整保留在同一标准片段内")
        references = []
        for part in coverage:
            require(not re.search(r"[。；！？]\s*[^”’」』）】\s]", part["标准片段"]),
                    "完成标准中的不同句子须分别提交证据覆盖")
            entries = part["证据"]
            require(isinstance(entries, list) and entries, f"标准片段缺少证据：{part['标准片段']}")
            part_references = []
            for entry in entries:
                require(isinstance(entry, dict), "覆盖证据须引用原文或作答分项")
                if set(entry) == {"分项"}:
                    evidence_answer(state, entry, marks=PERFORMANCE[:2])
                    part_references.append(entry)
                elif set(entry) == {"作答", "原文片段"}:
                    original = answer(state, entry["作答"], marks=PERFORMANCE[:2])
                    require(text_value(entry["原文片段"]) and entry["原文片段"] in original.get("原文", ""), "覆盖证据须原样引用作答片段")
                    part_references.append(entry["作答"])
                elif set(entry) == {"作答", "附件", "定位"}:
                    original = answer(state, entry["作答"], marks=PERFORMANCE[:2])
                    require(entry["附件"] in original.get("附件", []) and text_value(entry["定位"]), "覆盖证据须引用原附件和核对位置")
                    part_references.append(entry["作答"])
                else:
                    require(False, "覆盖证据格式无效")
            require_unit_independent(state, item, part["标准片段"], part_references)
            references.extend(part_references)
        require(item.get("讲清") in references and item.get("变化") in references, f"讲清和变化证据均须列入标准覆盖：{criterion}")


def require_unit_independent(state, item, text, references):
    if not INDEPENDENT_REQUIREMENT.search(text):
        return
    explanation = re.search(r"(?:独立|自行)\s*(?:讲清|解释|说明|阐释|阐述|复述)", text)
    for reference in references:
        if not explanation and reference == item["讲清"] and reference != item["变化"]:
            continue
        original = evidence_answer(state, reference)
        selected = selected_evidence(state, reference, original)
        if selected.get("表现") == "独立完成":
            return
    require(False, f"原标准要求独立完成，须提供对应的独立作答或成果：{text}")


def acceptance_digest(unit, acceptance, *, review_version=None):
    content = {"小目标": unit["小目标"], "完成标准": unit["完成标准"], "验收": acceptance}
    if review_version is not None:
        content["复判起始版本"] = review_version
    return content_digest(content)


def unit_review_digest(unit, progress):
    digest = acceptance_digest(unit, progress.get("验收"), review_version=progress.get("复判起始版本"))
    if "教学记录" in progress:
        return content_digest([digest, progress["教学记录"]])
    return digest


def evidence_material_digest(unit, acceptance):
    material = {}
    for criterion, item in acceptance.items():
        if not isinstance(item, dict):
            material[criterion] = item
            continue
        # 非证据字段不是新的材料，不能用来绕过既有异议。
        cleaned = {key: item[key] for key in ("讲清", "变化", "覆盖") if key in item}
        if isinstance(cleaned.get("覆盖"), list):
            coverage = []
            for part in cleaned["覆盖"]:
                if not isinstance(part, dict):
                    coverage.append(part)
                    continue
                entry = {key: part[key] for key in ("标准片段", "证据") if key in part}
                if isinstance(entry.get("证据"), list):
                    # 调整顺序或重复引用同一证据，不构成新的证据。
                    entry["证据"] = sorted({json.dumps(ref, sort_keys=True, ensure_ascii=False) for ref in entry["证据"]})
                if (coverage and isinstance(coverage[-1], dict)
                        and set(entry) == {"标准片段", "证据"}
                        and set(coverage[-1]) == {"标准片段", "证据"}
                        and coverage[-1]["证据"] == entry["证据"]
                        and isinstance(entry["标准片段"], str)
                        and isinstance(coverage[-1]["标准片段"], str)):
                    coverage[-1]["标准片段"] += entry["标准片段"]
                else:
                    coverage.append(entry)
            cleaned["覆盖"] = coverage
        material[criterion] = cleaned
    return acceptance_digest(unit, material)


def historical_lookup(state):
    # 仅供一次只读复核使用。按需建表，保留同一单元跨主题的旧记录及原顺序。
    @cache
    def index():
        groups = {}
        for key, checkpoint in state["阶段记录"].items():
            labels = json.loads(key)
            stage, unit = labels[0], labels[-1]
            groups.setdefault((stage, None), []).append(checkpoint)
            if unit is not None:
                groups.setdefault((stage, unit), []).append(checkpoint)
        return groups

    @cache
    def lookup(stage, unit):
        return question_texts(index().get((stage, unit), ()))

    return lookup


def historical_question_texts(state, original):
    return historical_lookup(state)(str(original["阶段"]), original["单元"])


def question_texts(checkpoints):
    fields = {"题面", "题目", "问题", "材料", "作答材料", "提交要求", "理解检查题", "补答题"}
    suffixes = ("题面", "题目", "问题", "题")
    excluded = ("参考", "答案", "核对", "反馈", "结论", "解析", "审阅", "验收", "证据", "成果", "误解", "依据", "点评")
    texts = []

    def collect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ("判断", "解释", "说明", "主题", "话题") or any(word in key for word in excluded):
                    continue
                if key in fields or key.endswith(suffixes):
                    if text_value(item):
                        texts.append(item)
                    elif isinstance(item, list):
                        texts.extend(text for text in item if text_value(text))
                if isinstance(item, (dict, list)):
                    collect(item)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, (dict, list)):
                    collect(item)

    for checkpoint in checkpoints:
        collect(checkpoint.get("交接", {}))
    return texts


def evidence_question(state, root, original):
    if text_value(original.get("对应问题")):
        return {"来源": "已记录的待答", "题目": original["对应问题"]}
    if original.get("阶段") == 2:
        try:
            if original.get("题包编号"):
                from 题包隔离 import read_pack

                pack = read_pack(root, state, original["题包编号"])
            else:
                pack = checked_baseline_pack(root, state, previous_handoff(state, 2))
            question = pack["题组"][original["考点"]][original["题型"]]
            return {
                "来源": "已校验的起点题包",
                "题面": question["题面"],
                "作答材料": question["作答材料"],
                "提交要求": question["提交要求"],
            }
        except (ImportError, ValueError, KeyError, TypeError, OSError):
            pass
    historical = historical_question_texts(state, original)
    if historical:
        return {"来源": "历史阶段记录", "题目候选": historical}
    return {"来源": "未保存", "说明": "请从原学习记录核对题目；无法确认时标为待核实。"}


def counter_review_material(state, root):
    unit_id = state["当前单元"]
    require(state["阶段"] == 4 and unit_id, "当前没有可核验的学习单元")
    _, unit = route_unit(state, unit_id)
    progress = state["单元进度"].get(unit_id, {})
    acceptance = progress.get("验收")
    unit_coverage(state, unit, acceptance)
    digest = unit_review_digest(unit, progress)
    require(progress.get("证据核验", {}).get("摘要") == digest, "请先完成当前证据的初审")
    criteria = []
    for criterion in unit["完成标准"]:
        item = acceptance[criterion]
        parts = []
        for part in item["覆盖"]:
            entries = []
            for reference in part["证据"]:
                fragment = state.get("作答分项", {}).get(reference.get("分项"))
                original = answer(state, fragment["作答"] if fragment else reference["作答"])
                entries.append({
                    "引用": reference,
                    "题目": evidence_question(state, root, original),
                    "原始作答": original.get("原文", ""),
                    "作答附件": original.get("附件", []),
                    "选用部分": ({key: fragment[key] for key in ("原文片段", "附件", "定位") if key in fragment}
                             if fragment else reference),
                    "表现": fragment["表现"] if fragment else original.get("表现"),
                    "作答阶段": original["阶段"],
                    "记录版本": original["记录版本"],
                })
            parts.append({"标准片段": part["标准片段"], "证据": entries})
        criteria.append({"完成标准": criterion, "讲清": item["讲清"], "变化": item["变化"], "覆盖": parts})
    return {
        "版本": state["版本"], "对话标识": state["对话标识"], "当前单元": unit_id,
        "小目标": unit["小目标"], "目标": confirmed_goal(state),
        **({"教学依据": {k: previous_handoff(state, 1)["知识地图"][k] for k in unit["知识点"]},
            "逐点讲解": progress["教学记录"]["逐点讲解"]} if state.get("质量版本") else {}),
        "摘要": digest, "逐项材料": criteria,
    }


def contains_recorded_text(value, excerpt):
    if isinstance(value, str):
        return excerpt in value
    if isinstance(value, dict):
        return any(contains_recorded_text(item, excerpt) for item in value.values())
    if isinstance(value, list):
        return any(contains_recorded_text(item, excerpt) for item in value)
    return False


def validate_question_reference(state, root, original, check, lookup=None):
    source, excerpt = check["题面来源"], check["题面依据"]
    require(source in ("对应问题", "起点题包", "历史阶段记录", "作答自含", "待核实"), "题面来源无效")
    require(text_value(excerpt), "须写明题面依据")
    if check["判断"] not in ("支持", "背景"):
        return
    require(source != "待核实", "题面未核实的证据不能标为支持或背景")
    if source in ("对应问题", "起点题包"):
        question = evidence_question(state, root, original)
        expected = "已记录的待答" if source == "对应问题" else "已校验的起点题包"
        materials = question.get("题目") if source == "对应问题" else [
            question.get("题面"), question.get("作答材料"), question.get("提交要求"),
        ]
        require(question["来源"] == expected and contains_recorded_text(materials, excerpt), "题面依据与原始题目不符")
    elif source == "作答自含":
        require(excerpt in original.get("原文", ""), "自含情境须原样出现在原始作答中")
    else:
        texts = (lookup or historical_lookup(state))(str(original["阶段"]), original["单元"])
        require(any(excerpt in text for text in texts),
                "题面依据未出现在对应历史记录的题目或材料字段中")


def validate_counter_review(state, root, unit, acceptance, review, digest, lookup=None):
    lookup = lookup or historical_lookup(state)
    require(isinstance(review, dict) and {"摘要", "逐项核对"} <= set(review)
            and set(review) <= {"摘要", "逐项核对", "审阅方式"}, "反证核验须包含摘要和逐项核对")
    if "审阅方式" in review:
        require(review["审阅方式"] in ("独立 Agent", "同一 Agent 反查"), "反证审阅方式无效")
    require(review["摘要"] == digest, "反证核验摘要不符，请重新读取材料")
    conclusions = review["逐项核对"]
    require(exact_fields(conclusions, set(unit["完成标准"])), "反证核验须覆盖全部完成标准")
    for criterion in unit["完成标准"]:
        parts = acceptance[criterion]["覆盖"]
        reviews = conclusions[criterion]
        require(isinstance(reviews, list) and len(reviews) == len(parts), f"反证核验须逐片段对应完成标准：{criterion}")
        for part, result in zip(parts, reviews):
            require(exact_fields(result, {"标准片段", "结论", "证据核对", "反例检查"}), "反证核验片段字段不完整")
            require(result["标准片段"] == part["标准片段"], "反证核验片段须与候选覆盖一致")
            require(result["结论"] in ("通过", "未通过", "待核实") and text_value(result["反例检查"]), "反证结论或检查说明无效")
            checks = result["证据核对"]
            require(isinstance(checks, list) and len(checks) == len(part["证据"]), "反证核验须逐条检查候选证据")
            for reference, check in zip(part["证据"], checks):
                require(exact_fields(check, {"引用", "判断", "题面来源", "题面依据", "说明"}), "证据反查字段不完整")
                require(check["引用"] == reference, "反证核验的证据引用与候选不一致")
                require(check["判断"] in ("支持", "背景", "不支持", "待核实"), "证据反查判断无效")
                require(text_value(check["说明"]), "须说明证据判断")
                fragment = state.get("作答分项", {}).get(reference.get("分项"))
                original = answer(state, fragment["作答"] if fragment else reference["作答"])
                validate_question_reference(state, root, original, check, lookup)
            if result["结论"] == "通过":
                judgments = [check["判断"] for check in checks]
                require("支持" in judgments and all(value in ("支持", "背景") for value in judgments),
                        "通过的标准片段须有支持证据且不能含不支持或待核实的证据")
                support = [check["引用"].get("作答", check["引用"]) for check in checks if check["判断"] == "支持"]
                require_unit_independent(state, acceptance[criterion], part["标准片段"], support)


def counter_review_passed(review):
    return all(item["结论"] == "通过" for values in review["逐项核对"].values() for item in values)


def disputed_criteria(progress):
    initial = progress.get("证据核验") or {}
    counter = progress.get("反证核验") or {}
    criteria = [criterion for criterion, item in initial.get("逐项核对", {}).items()
                if item["结论"] != "通过"]
    criteria.extend(criterion for criterion, parts in counter.get("逐项核对", {}).items()
                    if any(part["结论"] != "通过" for part in parts))
    return list(dict.fromkeys(criteria))


def reopen_unit_review(state, request):
    unit_id = state["当前单元"]
    require(state["阶段"] == 4 and unit_id, "当前没有可复判的学习单元")
    _, unit = route_unit(state, unit_id)
    progress = state["单元进度"].get(unit_id, {})
    require(exact_fields(request, {"摘要", "异议说明"}),
            "复判验收须提供当前摘要及逐项异议说明")
    acceptance = progress.get("验收")
    unit_coverage(state, unit, acceptance)
    digest = unit_review_digest(unit, progress)
    require(request["摘要"] == digest == progress.get("待核验摘要"), "复判摘要不符，请重新读取当前验收")
    criteria = disputed_criteria(progress)
    require(criteria, "当前验收没有待复判的异议")
    explanations = request["异议说明"]
    require(exact_fields(explanations, set(criteria))
            and all(text_value(reason) for reason in explanations.values()),
            "须逐项说明原审阅的误判及原题、作答依据")
    progress.setdefault("历史验收", []).append({
        "验收": acceptance,
        "待核验摘要": digest,
        "证据核验": progress.pop("证据核验", None),
        "反证核验": progress.pop("反证核验", None),
        "异议说明": explanations,
    })
    material = evidence_material_digest(unit, acceptance)
    disputed = progress.setdefault("异议材料摘要", [])
    if material not in disputed:
        disputed.append(material)
    progress["复判起始版本"] = state["版本"] + 1
    progress["待核验摘要"] = unit_review_digest(unit, progress)


def quiz_response(state, response_id, key, kind, *, after=None, marks=None):
    record = answer(state, response_id, stage=2, after=after, marks=marks, kinds=(kind,))
    require(record.get("考点") == key, f"作答能力不符：{response_id}")
    return record


def baseline_response_ids(value, label):
    return text_list([value] if isinstance(value, str) else value, label)


def quiz_responses(state, response_ids, key, kind, *, after=None, marks=None):
    ids = baseline_response_ids(response_ids, f"{key} {kind}作答编号")
    return [quiz_response(state, response_id, key, kind, after=after, marks=marks) for response_id in ids]


def baseline_evidence(item):
    if item.get("首题", {}).get("判断") == "答对":
        return item.get("补问") or item.get("掌握证据") or {}
    return item.get("补问") or {}


def check_ability(state, key, item):
    mastered = text_list(item.get("已掌握"), f"{key} 已掌握内容", allow_empty=True)
    gaps = text_list(item.get("具体缺口"), f"{key} 具体缺口", allow_empty=True)
    require(mastered or gaps, f"能力还没有明确结论：{key}")
    require(not set(mastered) & set(gaps), f"同一内容不能同时为已掌握和缺口：{key}")
    initial = item.get("首题", {})
    verdict = initial.get("判断")
    require(verdict in ("答对", "答错", "不会"), f"能力还缺少明确的检测结果：{key}")
    initial_answers = quiz_responses(state, initial.get("作答"), key, "首题")
    follow_up = baseline_evidence(item)
    follow_up_marks = ("独立完成", "仍有困难")
    if verdict == "答对":
        for kind in ("讲清", "变化"):
            for response_id in baseline_response_ids(follow_up.get(kind), f"{key} {kind}作答编号"):
                answer(state, response_id, marks=follow_up_marks)
    if verdict == "答错":
        alternate = item.get("等价题", {})
        verdict = alternate.get("判断")
        require(verdict in ("答对", "答错", "不会"), f"等价问法仍缺明确结果：{key}")
        alternate_answers = quiz_responses(state, alternate.get("作答"), key, "等价题",
                                          after=max(record["记录版本"] for record in initial_answers))
        if verdict == "答对":
            explanations = quiz_responses(state, follow_up.get("讲清"), key, "讲清",
                                         after=max(record["记录版本"] for record in alternate_answers),
                                         marks=follow_up_marks)
            quiz_responses(state, follow_up.get("变化"), key, "变化",
                           after=max(record["记录版本"] for record in explanations), marks=follow_up_marks)
    if mastered:
        require(gaps or verdict == "答对", f"检测结果尚不能支持完全掌握：{key}")
        evidence = item.get("掌握证据")
        require(isinstance(evidence, dict), f"缺少掌握证据：{key}")
        for kind in ("讲清", "变化"):
            ids = baseline_response_ids(evidence.get(kind), f"{key} {kind}掌握证据")
            if not gaps:
                checked = baseline_response_ids(follow_up.get(kind), f"{key} {kind}作答编号")
                require(set(ids) == set(checked), f"须以讲清和变化任务的核对结果为掌握证据：{key}")
            for response_id in ids:
                answer(state, response_id, marks=follow_up_marks if gaps else ("独立完成",))


def baseline_abilities(work):
    abilities = indexed(work.get("能力清单"), "能力清单")
    known = set()
    for key, item in abilities.items():
        prerequisites = text_list(item.get("前置能力", []), "前置能力", allow_empty=True)
        require(set(prerequisites) <= known, f"前置能力须排在 {key} 之前")
        known.add(key)
    return abilities


def baseline_concluded(state, key, item):
    try:
        check_ability(state, key, item)
    except (ValueError, KeyError, TypeError, AttributeError):
        return False
    return True


def baseline_unmeasured(state, work):
    if baseline_mode(work) in DIRECT_START:
        return {}
    results = work.get("逐项", {})
    unmeasured = dict(work.get("未测", {}))
    pending = (work.get("在问题目") or {}).get("能力编号")
    unavailable = set()
    for key, ability in baseline_abilities(work).items():
        if key in unmeasured:
            continue
        if baseline_mode(work) == "简短小测":
            first = results.get(key, {}).get("首题", {})
            verdict = first.get("判断")
            if verdict in ("答对", "答错", "不会"):
                marks = ("独立完成",) if verdict == "答对" else ("仍有困难",)
                replies = quiz_responses(state, first.get("作答"), key, "首题", marks=marks)
                require(all(r.get("题包编号") == work.get("题包编号") for r in replies), "简测须引用本题作答")
                unmeasured[key] = {"原因": "简测首题" + verdict + "，教学中核实"}
            continue
        blocked_by = [parent for parent in ability.get("前置能力", []) if parent in unavailable]
        if key not in results and key != pending and blocked_by:
            unmeasured[key] = {"原因": "依赖剪枝", "前置能力": blocked_by}
            unavailable.add(key)
        elif key in results and not results[key].get("已掌握") and baseline_concluded(state, key, results[key]):
            unavailable.add(key)
    return unmeasured


def record_baseline_disposition(state, root, work, request):
    require(exact_fields(request, {"方式", "作答"}), "小测处置须指定方式和本轮作答")
    choice = request["方式"]
    require(choice in ("跳过", "提前结束"), "小测处置方式无效")
    response = answer(state, request["作答"], stage=2, after=state["版本"])
    reply = unicodedata.normalize("NFKC", response.get("原文", ""))
    ambiguous = re.search(
        r"[?？]|如果|等.+再|(?:不要|不想|不必|不用|暂不|不|别)\s*(?:帮我|替我|先|提前)?\s*(?:跳过|略过|结束|停止)",
        reply,
    )
    ending = (r"提前结束|(?:结束|停止|跳过)(?:这次|本次|整个|起点)*小测|"
              r"不(?:做|测|继续)(?:小测)?了|不(?:用|想|再)再?测|跳过(?:剩下|剩余)(?:的)?题")
    direct_learning = re.fullmatch(
        r"(?:请|我们)?\s*(?:直接|现在就)\s*(?:开始\s*)?(?:教学|教我|教|学习|学|上课)"
        r"(?:吧|就好|就行)?[。!]*",
        reply.strip(),
    )
    ends_quiz = bool(re.search(ending, reply) or direct_learning)
    skipping = r"跳过|略过|不测这(?:道|一)?题|\bskip\b"
    matches_choice = ends_quiz if choice == "提前结束" else re.search(skipping, reply, re.IGNORECASE)
    require(not ambiguous and matches_choice, "须保留学习者明确跳过或提前结束小测的原话")
    require(choice != "跳过" or not ends_quiz, "结束整轮小测时须登记为提前结束")
    checked_baseline_pack(root, state, work)
    current = baseline_position(state, work).get("能力编号")
    require(current is not None, "当前没有待处理的小测能力")
    results = work.get("逐项", {})
    unmeasured = baseline_unmeasured(state, work)
    selected = [current] if choice == "跳过" else [
        key for key in baseline_abilities(work)
        if key not in unmeasured and not baseline_concluded(state, key, results.get(key, {}))
    ]
    work.setdefault("未测", {}).update({key: {"原因": choice, "作答": request["作答"]} for key in selected})
    work.pop("在问题目", None)
    work.pop("结论已展示", None)


def baseline_position(state, work):
    mode = baseline_mode(work)
    if not mode:
        return {"步骤": "确认起点选择"}
    if mode in DIRECT_START:
        return {"步骤": "直接制定学习阶梯", "起点方式": mode}
    if work.get("清单已展示") is not True or not text_value(work.get("题包编号")):
        return {"步骤": "展示能力清单并准备隔离题包"}
    results = work.get("逐项", {})
    abilities = baseline_abilities(work)
    unmeasured = baseline_unmeasured(state, work)
    for key in abilities:
        if key in unmeasured:
            continue
        item = results.get(key, {})
        verdict = item.get("首题", {}).get("判断")
        alternate = item.get("等价题", {}).get("判断")
        follow_up = baseline_evidence(item)
        position = {"能力编号": key}
        if verdict not in ("答对", "答错", "不会"):
            return {**position, "步骤": "首题或首题证据追问", "题型": "首题"}
        if verdict == "答错" and alternate not in ("答对", "答错", "不会"):
            return {**position, "步骤": "等价题或等价题证据追问", "题型": "等价题"}
        if verdict == "答对" or (verdict == "答错" and alternate == "答对"):
            for kind in ("讲清", "变化"):
                if not follow_up.get(kind):
                    return {**position, "步骤": kind, "题型": kind}
        try:
            check_ability(state, key, item)
        except GateError as error:
            return {**position, "步骤": "核对能力结论", "待核对": str(error)}
    if set(results) | set(unmeasured) != set(abilities):
        return {"步骤": "核对能力结论", "待核对": "逐项结论和能力清单须对应"}
    return {"步骤": "展示或交接小测结论"}


def checked_baseline_pack(root, state, work):
    try:
        from 题包隔离 import active_pack
    except ImportError as error:
        raise GateError("缺少题包隔离工具") from error
    return active_pack(root, state, work, confirmed_goal(state))


def keep_pending_baseline_ticket(root, state, before, work):
    ticket = before.get("在问题目")
    if not ticket or work.get("在问题目") != ticket or work.get("题包编号") == ticket["题包编号"]:
        return
    from 题包隔离 import read_pack

    original = read_pack(root, state, ticket["题包编号"])
    current = checked_baseline_pack(root, state, work)
    ability, kind = ticket["能力编号"], ticket["题型"]
    previous = original["题组"].get(ability, {}).get(kind)
    require(previous is not None and current["题组"].get(ability, {}).get(kind) == previous,
            "当前待答题在新题包中已变化，请先撤下这道题再登记新题包")
    work["在问题目"] = {**ticket, "题包编号": work["题包编号"]}


def check_baseline(root, state, work):
    if baseline_mode(work) in DIRECT_START:
        return
    require(not work.get("在问题目"), "须完成并清空当前待答题")
    position = baseline_position(state, work)
    require(position["步骤"] == "展示或交接小测结论",
            position.get("待核对", position["步骤"]))
    checked_baseline_pack(root, state, work)
    require(work.get("结论已展示") is True, "须展示已掌握和还需补充两部分")


def route_topics(state):
    ladder = previous_handoff(state, 3)["学习阶梯"]
    return [topic for level in ladder["层级"] for topic in level["主题"]]


def route_unit(state, unit_id):
    return next((topic, unit) for topic in route_topics(state) for unit in topic["单元"] if unit["编号"] == unit_id)


def active_topic(state):
    topic = next(topic for topic in route_topics(state) if topic["编号"] == state["当前主题"])
    return topic_scope(state, topic)


def topic_scope(state, topic):
    units = [unit for unit in topic["单元"] if not unit_abandoned(state, unit["编号"])]
    if len(units) == len(topic["单元"]):
        return topic
    if not units:
        return {**topic, "单元": [], "起点缺口": [], "须掌握": []}

    def covered(unit, field):
        labels = {unit["小目标"], *unit["知识点"], *unit["完成标准"]}
        return labels.union(unit.get("起点缺口", [])) if field == "起点缺口" else labels

    scope = {**topic, "单元": units}
    for field in ("起点缺口", "须掌握"):
        retained = set().union(*(covered(unit, field) for unit in units))
        abandoned = set().union(*(covered(unit, field) for unit in topic["单元"] if unit_abandoned(state, unit["编号"])))
        scope[field] = [label for label in topic[field] if label not in abandoned - retained]
    if not scope["须掌握"]:
        scope["须掌握"] = list(dict.fromkeys(point for unit in units for point in unit["知识点"]))
    return scope


def unit_done(state, unit_id):
    return state["单元进度"].get(unit_id, {}).get("已达标") is True


def unit_abandoned(state, unit_id):
    return bool(state["单元进度"].get(unit_id, {}).get("已放弃"))


def prior_reviews_needed(state, root):
    pending = []
    lookup = historical_lookup(state)
    for topic in route_topics(state):
        for unit in topic["单元"]:
            progress = state["单元进度"].get(unit["编号"], {})
            if progress.get("已达标") is not True or unit_abandoned(state, unit["编号"]):
                continue
            acceptance = progress.get("验收")
            review = progress.get("证据核验")
            try:
                unit_coverage(state, unit, acceptance)
                conclusions = review["逐项核对"]
                counter = progress["反证核验"]
                digest = unit_review_digest(unit, progress)
                validate_counter_review(state, root, unit, acceptance, counter, digest, lookup)
                valid = (
                    review["摘要"] == digest
                    and set(conclusions) == set(unit["完成标准"])
                    and all(item["结论"] == "通过" and text_value(item["说明"]) for item in conclusions.values())
                    and counter_review_passed(counter)
                )
            except (ValueError, KeyError, TypeError, AttributeError):
                valid = False
            if not valid:
                pending.append(unit["编号"])
    return pending


def blocked_sources(state):
    return {key: item for key, item in state["缺依据"].items()
            if not (item.get("已核对出处") or item.get("放弃单元") or item.get("放弃主题"))}


def suspended_units(state):
    blocked = blocked_sources(state)
    suspended = {}
    for topic in route_topics(state):
        for unit in topic["单元"]:
            key = unit["编号"]
            progress = state["单元进度"].get(key, {})
            missing = [point for point in progress.get("挂起", []) if point in blocked]
            if missing and not unit_done(state, key) and not unit_abandoned(state, key):
                suspended[key] = {"小目标": unit["小目标"], "缺依据": missing}
    return suspended


def study_next_unit(state, *, after_hang=False):
    topics = route_topics(state)
    start = next(i for i, topic in enumerate(topics) if topic["编号"] == state["当前主题"])
    blocked = blocked_sources(state)
    state["当前单元"] = None
    if all(unit_done(state, unit["编号"]) or unit_abandoned(state, unit["编号"]) for unit in topics[start]["单元"]):
        return
    for topic in topics[start:] if after_hang else topics[start:start + 1]:
        for unit in topic["单元"]:
            unit_id = unit["编号"]
            unit_blocked = any(item["单元"] == unit_id for item in blocked.values())
            if unit_done(state, unit_id) or unit_abandoned(state, unit_id) or unit_blocked or set(unit["知识点"]) & blocked.keys():
                continue
            if all(unit_done(state, required) for required in unit["前置单元"]):
                state["当前单元"] = unit_id
                state["单元进度"].get(unit_id, {}).pop("挂起", None)
                return


def record_sources(state, entries, topic):
    require(isinstance(entries, list), "缺依据记录须为列表")
    for entry in entries:
        key, claim = entry.get("知识点"), entry.get("说法")
        rounds = entry.get("轮次")
        require(text_value(key) and text_value(claim), "须注明缺依据的知识点和具体说法")
        previous = state["缺依据"].get(key, {})
        if previous.get("放弃单元") or previous.get("放弃主题"):
            previous = {}
        require(type(rounds) is int and previous.get("轮次", 0) <= rounds <= 3, "检索轮次须保留累计值，最多三轮")
        source = entry.get("已核对出处", previous.get("已核对出处") if previous.get("说法") == claim else None)
        require(source is None or text_value(source), "补齐依据时须留存已核对的链接或本地位置")
        scope = {} if previous.get("已核对出处") and not source else previous
        state["缺依据"][key] = {
            "说法": claim,
            "轮次": rounds,
            "已核对出处": source,
            "阶段": scope.get("阶段", state["阶段"]),
            "主题": scope.get("主题", topic),
            "单元": scope.get("单元", state["当前单元"]),
            "学习者无法提供": scope.get("学习者无法提供"),
        }


def record_unit(state, root, update, pending):
    unit_id = state["当前单元"]
    require(state["阶段"] == 4 and unit_id, "当前没有可更新的学习单元")
    _, unit = route_unit(state, unit_id)
    progress = state["单元进度"].setdefault(unit_id, {})
    fields = {"教学记录", "步进", "理解作答", "验收", "证据核验", "反证核验", "成果", "已核实资料", "已学内容", "个人误解", "降级", "补学", "复用已有证据", "完成", "挂起"}
    require(isinstance(update, dict) and set(update) <= fields, "单元进度包含不支持的字段")
    require(not (update.get("完成") and update.get("挂起")), "单元不能同时完成和挂起")
    require(sum(key in update for key in ("验收", "证据核验", "反证核验")) <= 1, "须分别保存验收、初审和反证核验")
    current_step = progress.get("步进", 0)
    step = update.get("步进", current_step)
    require(type(step) is int and current_step <= step <= 6 and (step <= 3 or current_step >= 3),
            "单元须先发出理解检查，再处理实际作答与练习")
    regression = progress.setdefault("待补基础", {})
    if "降级" in update:
        marked = previous_handoff(state, 3)["学习阶梯"]["已掌握"]
        downgraded_at = progress.setdefault("降级版本", {})
        for point in text_list(update["降级"], "降级知识点"):
            require(point in marked, f"降级须引用已掌握标记：{point}")
            regression[point] = None
            downgraded_at[point] = state["版本"] + 1
            state["掌握状态"][point] = "待补学"
        path = artifact(state, root, "01_个人学习阶梯.md")
        progress["阶梯读回摘要"] = hashlib.sha256(path.read_bytes()).hexdigest()
    for point, evidence in update.get("补学", {}).items():
        require(point in regression, f"没有待补的前置内容：{point}")
        proof(state, evidence, after=progress.get("降级版本", {}).get(point))
        regression[point] = evidence
        state["掌握状态"][point] = "已掌握"
    if step > current_step:
        require(all(regression.values()), "先补齐降级的必要基础")
        if current_step < 3 and step == 3:
            require(text_value(pending), "进入理解检查前须登记一个待答问题")
            progress["理解提问版本"] = state["版本"] + 1
        if current_step == 3 and step >= 4:
            response = update.get("理解作答", progress.get("理解作答"))
            answer(state, response, stage=4, unit=unit_id, after=progress.get("理解提问版本"))
        if step == 5:
            require(not pending, "进入专业版前须处理当前理解检查的待答问题")
        if step == 6:
            require(text_value(pending), "进入练习前须登记待提交的任务")
    if state.get("质量版本") and "教学记录" in update and progress.get("验收"):
        require("验收" in update or update["教学记录"] == progress.get("教学记录"), "更正教学记录须同时重交验收并重新核验")
    previous_lesson = progress.get("教学记录")
    previous_acceptance = progress.get("验收")
    previous_review = progress.get("证据核验")
    previous_counter = progress.get("反证核验")
    progress.update({key: value for key, value in update.items() if key not in {"降级", "补学", "完成", "挂起"}})
    if "验收" in update:
        require(isinstance(update["验收"], dict), "单元验收须为对象")
        if previous_acceptance and update["验收"] != previous_acceptance:
            initial_disagreed = previous_review and any(
                item["结论"] != "通过" for item in previous_review["逐项核对"].values()
            )
            counter_disagreed = previous_counter and not counter_review_passed(previous_counter)
            disputed = progress.setdefault("异议材料摘要", [])
            if initial_disagreed or counter_disagreed:
                old_material = evidence_material_digest(unit, previous_acceptance)
                if old_material not in disputed:
                    disputed.append(old_material)
            if disputed:
                # 有异议后，候选必须完整有效，且不能切回曾被否决的相同材料。
                unit_coverage(state, unit, update["验收"])
                require(evidence_material_digest(unit, update["验收"]) not in disputed,
                        "已有核验异议，须更正证据或覆盖，仅修改说明不能解除，调整顺序或重复证据亦不行")
        if state.get("质量版本"):
            quality.check_lesson(state, unit, progress.get("教学记录"))
        if update["验收"] != previous_acceptance or previous_lesson != progress.get("教学记录"):
            progress.pop("证据核验", None)
            progress.pop("反证核验", None)
            progress.pop("复判起始版本", None)
        progress["待核验摘要"] = unit_review_digest(unit, progress)
    if "证据核验" in update:
        review = update["证据核验"]
        require(exact_fields(review, {"摘要", "逐项核对"}), "证据核验须包含摘要和逐项核对")
        require(review["摘要"] == progress.get("待核验摘要"), "证据核验摘要不符，请重新读取并核对")
        unit_coverage(state, unit, progress.get("验收"))
        conclusions = review["逐项核对"]
        require(exact_fields(conclusions, set(unit["完成标准"])), "证据核验须覆盖全部完成标准")
        for criterion, conclusion in conclusions.items():
            require(exact_fields(conclusion, {"结论", "说明"}), f"完成标准缺少核验结论：{criterion}")
            require(conclusion["结论"] in ("通过", "未通过", "待核实") and text_value(conclusion["说明"]), f"完成标准的核验结论无效：{criterion}")
        if previous_review and previous_review != review:
            require(not previous_counter or counter_review_passed(previous_counter),
                    "反证核验仍有异议，请先核对证据，误判时走复判验收")
            require(all(item["结论"] == "通过" for item in previous_review["逐项核对"].values()),
                    "初审仍有异议，请先核对证据，误判时走复判验收")
            progress.pop("反证核验", None)
        if any(item["结论"] != "通过" for item in conclusions.values()):
            disputed = progress.setdefault("异议材料摘要", [])
            material = evidence_material_digest(unit, progress["验收"])
            if material not in disputed:
                disputed.append(material)
    if "反证核验" in update:
        acceptance = progress.get("验收")
        unit_coverage(state, unit, acceptance)
        digest = unit_review_digest(unit, progress)
        require(progress.get("证据核验", {}).get("摘要") == digest, "须先完成当前证据的初审")
        counter = update["反证核验"]
        require(isinstance(counter, dict) and counter.get("审阅方式") in ("独立 Agent", "同一 Agent 反查"),
                "新反证核验须如实填写审阅方式")
        validate_counter_review(state, root, unit, acceptance, counter, digest)
        if previous_counter and previous_counter != counter:
            require(counter_review_passed(previous_counter), "反证核验仍有异议，请先核对证据，误判时走复判验收")
        if not counter_review_passed(counter):
            disputed = progress.setdefault("异议材料摘要", [])
            material = evidence_material_digest(unit, acceptance)
            if material not in disputed:
                disputed.append(material)
    if step >= 5:
        answer(state, progress.get("理解作答"), stage=4, unit=unit_id,
               after=progress.get("理解提问版本"), marks=PERFORMANCE[:2])
    blockers = {
        point: item for point, item in blocked_sources(state).items()
        if item["单元"] == unit_id or point in unit["知识点"]
    }
    if update.get("挂起"):
        response = update["挂起"]
        answer(state, response, stage=4, unit=unit_id)
        require(blockers, "挂起单元须先登记所缺的可靠依据")
        for item in blockers.values():
            item["学习者无法提供"] = response
        progress["挂起"] = list(blockers)
        progress["挂起版本"] = state["版本"] + 1
    if update.get("完成") is True:
        require(not blockers and all(regression.values()), f"单元仍有待补依据或基础：{unit_id}")
        require(step == 6 or progress.get("复用已有证据") is True, "须走完教学练习或引用覆盖全单元的已有证据")
        acceptance = progress.get("验收")
        unit_coverage(state, unit, acceptance)
        review = progress.get("证据核验", {})
        digest = unit_review_digest(unit, progress)
        require(review.get("摘要") == digest, "须先对当前证据逐项完成语义核验")
        require(all(result["结论"] == "通过" for result in review["逐项核对"].values()), "单元仍有未通过或待核实的完成标准")
        counter = progress.get("反证核验")
        require(counter is not None, "须先完成反证核验")
        validate_counter_review(state, root, unit, acceptance, counter, digest)
        require(counter_review_passed(counter), "反证核验仍有未通过或待核实的标准片段")
        if state.get("质量版本"):
            quality.check_lesson(state, unit, progress.get("教学记录"))
        progress["已达标"] = True
    if update.get("挂起") or update.get("完成") is True:
        previous = state.pop("复核前单元", None) if "复核前单元" in state else None
        if previous and all(unit_done(state, required) for required in route_unit(state, previous)[1]["前置单元"]):
            state["当前单元"] = previous
        else:
            study_next_unit(state, after_hang=bool(update.get("挂起")) or any(
                item.get("学习者无法提供") for item in blocked_sources(state).values()
            ))


def record_unit_abandonment(state, update, previous_question, pending):
    require(state["阶段"] == 4 and set(update) <= {"放弃", "单元编号"}, "放弃须单独登记阶段四的挂起单元")
    suspended = suspended_units(state)
    unit_id = update.get("单元编号")
    if unit_id is None and len(suspended) == 1:
        unit_id = next(iter(suspended))
    require(text_value(unit_id) and unit_id in suspended, "请选择仍缺可靠依据的挂起单元")
    detail = suspended[unit_id]
    points = set(detail["缺依据"])
    blocked = blocked_sources(state)
    progress = state["单元进度"][unit_id]
    previous_responses = [blocked[point].get("学习者无法提供") for point in points]
    require(all(previous_responses), "须先记录学习者无法提供可靠依据")
    hang_version = progress.get("挂起版本") or max(answer(state, key, stage=4)["记录版本"] for key in previous_responses)
    response_id = update["放弃"]
    response = answer(state, response_id, stage=4, after=hang_version)
    already_used = any(item.get("已放弃", {}).get("确认作答") == response_id for item in state["单元进度"].values())
    require(not already_used, "这条确认已用于放弃单元，请取得本项的明确确认")
    reply = unicodedata.normalize("NFKC", response.get("原文", "")).strip()
    clarified = re.search(r"(?:确认|同意|决定|我)\s*(?:放弃|移出)|^放弃(?:这个|该|当前|单元|知识点|$)", reply)
    disputed = re.search(r"[?？]|如果|只要|前提|但|不过|(?:不|别|不要|不想|暂不)(?:先)?\s*(?:放弃|移出)", reply)
    refused = re.search(r"(?:不|没|未|拒绝|反对|不能|不要|别|无意|并非|不是)\s*(?:同意|确认|决定|愿意|打算|想)?\s*(?:放弃|移出)|不同意|不确认|拒绝|保留该单元", reply)
    require(clarified and not (disputed or refused or withdrawn(reply)), "须保留学习者明确放弃该单元的原话")
    labels = (unit_id, detail["小目标"], *points)
    named = any(value in (response.get("对应问题") or "") or value in reply for value in labels)
    require(named or len(suspended) == 1, "有多个挂起单元，确认原话或对应问题须写明放弃哪一个")
    if previous_question and pending != previous_question:
        require(pending is None and "放弃" in previous_question and any(value in previous_question for value in labels),
                "放弃单元时须保留其他单元原有的待答")

    for topic in route_topics(state):
        for other in topic["单元"]:
            key = other["编号"]
            if key != unit_id and not unit_abandoned(state, key):
                require(unit_id not in other["前置单元"] and not points.intersection(other["知识点"]),
                        f"单元 {key} 仍依赖此单元或相关知识点，须先核对剩余学习范围")
    progress["已放弃"] = {"确认作答": response_id, "缺依据": sorted(points)}
    progress.pop("挂起", None)
    for point in points:
        blocked[point]["放弃单元"] = unit_id
    if state["当前单元"] is None:
        study_next_unit(state, after_hang=any(item.get("学习者无法提供") for item in blocked_sources(state).values()))


def scope_change_units(state, plan):
    selected = set(text_list(plan.get("移出单元", []), "移出单元", allow_empty=True))
    topics = route_topics(state) if state["阶段"] >= 4 else []
    units = {unit["编号"]: unit for topic in topics for unit in topic["单元"]}
    require(selected <= units.keys(), "移出单元须引用已确认阶梯中的编号")
    removed_topics = set()
    for topic in topics:
        active = {unit["编号"] for unit in topic_scope(state, topic)["单元"]}
        if active and active <= selected:
            removed_topics.add(topic["编号"])
    removed_sources = {point: item for point, item in blocked_sources(state).items()
                       if item["单元"] in selected or item["主题"] in removed_topics}
    for key, unit in units.items():
        if key not in selected and not unit_abandoned(state, key):
            require(not selected.intersection(unit["前置单元"]) and not removed_sources.keys() & set(unit["知识点"]),
                    f"保留单元 {key} 仍依赖拟移出的内容")
    return units, removed_sources


def scope_change_message(plan, marker, units):
    goal = plan["目标"]
    lines = ["# 确认缩小后的学习范围", ""]
    lines.extend(f"- {field}：{escape(goal[field], quote=False)}" for field in GOAL_FIELDS[:-1])
    lines.append("- 保留的验收依据")
    lines.extend(f"  - {escape(criterion, quote=False)}" for criterion in goal["验收依据"])
    if plan.get("移出知识"):
        lines.extend(["", "移出本次范围的知识", *["- " + escape(k, quote=False) for k in plan["移出知识"]]])
    if plan["移出单元"]:
        lines += ["", "移出必学范围的单元"]
        lines.extend(f"- {escape(units[key]['小目标'], quote=False)}" for key in plan["移出单元"])
    lines += ["", "请确认是否按这份调整后的范围继续。"]
    return "\n".join(lines)


def record_scope_change(state, root, payload):
    from 题包隔离 import save_pack, visible_confirmation

    require(state["阶段"] >= 2 and set(payload) <= {"版本", "作答", "缩小范围"}, "缩小范围须与其他进度更新分开登记")
    request = payload["缩小范围"]
    require(isinstance(request, dict), "缩小范围须提供方案、确认或取消")
    if request == {"取消": True}:
        state.pop("范围草案", None)
        return
    goal = confirmed_goal(state)
    if "目标" in request:
        allowed = {"目标", "移出单元"}
        if state.get("质量版本") and state["阶段"] in (2, 3):
            allowed.add("移出知识")
        require(set(request) <= allowed, "确认阶梯前按知识点缩小范围，之后按单元调整")
        updated = request["目标"]
        check_goal(updated)
        require(all(updated[field] == goal[field] for field in ("学习对象", "用途", "目标类型")),
                "缩小范围须保留同一个学习对象、用途和目标类型")
        require(set(updated["验收依据"]) <= set(goal["验收依据"]), "缩小范围只可保留已确认的验收标准")
        plan = {"目标": updated, "移出单元": request.get("移出单元", [])}
        if "移出知识" in request:
            selected = text_list(request["移出知识"], "移出知识")
            active = {k for k, item in quality.confirmed_scope(state).items() if item["范围"] == "本次"}
            require(set(selected) < active, "只能移出部分已确认的本次知识")
            plan["移出知识"] = selected
        require(updated != goal or plan["移出单元"] or plan.get("移出知识"), "请填写需要调整的范围")
        units, _ = scope_change_units(state, plan)
        marker = uuid4().hex
        state["范围草案"] = {"方案": plan, "标记": marker, "登记版本": state["版本"] + 1,
                         "展示消息": scope_change_message(plan, marker, units)}
        return

    require(set(request) == {"确认"} and state.get("范围草案"), "须先登记并展示范围草案")
    draft = state["范围草案"]
    plan = draft["方案"]
    units, removed_sources = scope_change_units(state, plan)
    shown = scope_change_message(plan, draft["标记"], units)
    legacy = shown + f"\n\n<!-- 学习范围展示:{draft['标记']} -->"
    require(draft["展示消息"] in (shown, legacy), "范围草案所引用的阶梯已变化，请重新展示")
    if "作答" in payload:
        record(state, root, {"版本": payload["版本"], "作答": payload["作答"]})
    response = answer(state, request["确认"], stage=state["阶段"], after=draft["登记版本"])
    reply = response.get("原文")
    require(explicit_confirmation(reply, 1) or reply in ("确认范围", "确认缩小范围"), "须明确确认刚展示的完整范围")
    receipt = visible_confirmation(state["对话标识"], shown, reply, sys.modules[__name__])
    if not receipt and draft["展示消息"] == legacy:
        receipt = visible_confirmation(state["对话标识"], legacy, reply, sys.modules[__name__])
    require(receipt, "须在原学习对话完整展示调整后的范围并取得其后的确认")
    stage = state["阶段"]
    checkpoint = state["阶段记录"].setdefault(checkpoint_key(state), {})
    work = checkpoint.setdefault("交接", {})
    if stage == 2 and work.get("题包编号"):
        old_pack = checked_baseline_pack(root, state, work)
        saved = save_pack(root, state, work, plan["目标"], {"版本": state["版本"], "题组": old_pack["题组"]},
                          sys.modules[__name__])
        work["题包编号"] = saved["题包编号"]
        if work.get("在问题目"):
            work["在问题目"]["题包编号"] = saved["题包编号"]
        work.pop("结论已展示", None)
    state.setdefault("范围修订", []).append({**plan, "确认作答": request["确认"],
                                          "展示消息编号": receipt[0], "答复消息编号": receipt[1]})
    state.pop("范围草案")
    if stage == 3:
        for field in ("确认", "确认凭证", "确认展示", "待答"):
            checkpoint.pop(field, None)
        checkpoint["下一步"] = "按已确认的范围更新并展示学习阶梯"
    if stage < 4:
        return

    selected = set(plan["移出单元"])
    for key in selected:
        progress = state["单元进度"].setdefault(key, {})
        progress.setdefault("已放弃", {"确认作答": request["确认"], "原因": "缩小范围"})
        progress.pop("挂起", None)
    for item in removed_sources.values():
        if item["单元"] in selected:
            item["放弃单元"] = item["单元"]
        else:
            item["放弃主题"] = item["主题"]
    if stage == 4 and state["当前单元"] in selected:
        study_next_unit(state)
    if stage in (5, 6, 7) and not active_topic(state)["单元"]:
        state["阶段"] = 4
        state["当前单元"] = None
    elif stage == 5 and work.get("在问题目"):
        question = work["题目记录"][work["在问题目"]]
        if selected.intersection(question["涉及单元"]):
            question["撤题原因"] = "学习者已确认缩小范围"
            work.pop("在问题目")
            checkpoint["待答"] = None
    if stage == 8:
        criteria = plan["目标"]["验收依据"]
        for field in ("各项达标", "收尾证据核验"):
            if field in work:
                work[field] = {key: work[field][key] for key in criteria if key in work[field]}

    ladder = previous_handoff(state, 3)["学习阶梯"]
    levels = []
    for level in ladder["层级"]:
        topics = [topic_scope(state, topic) for topic in level["主题"]]
        topics = [topic for topic in topics if topic["单元"]]
        if topics:
            levels.append({**level, "主题": topics})
    return ladder_preview(state, root, {**ladder, "层级": levels}, revised=True)


def merge_handoff(state, work, handoff):
    for field, value in handoff.items():
        if field not in HANDOFF_UPSERT_FIELDS.get(state["阶段"], ()):
            work[field] = value
            continue
        require(isinstance(value, dict), f"{field}须按名称或编号提交局部映射")
        merged = dict(work.get(field, {}))
        for key, item in value.items():
            require(text_value(key), f"{field}的名称或编号不能为空")
            if item is None:
                merged.pop(key, None)
            elif field == "提示后复核":
                require(text_value(item), "提示后复核须引用独立作答编号")
                merged[key] = item
            else:
                require(isinstance(item, dict), f"{field}的每项写入须为对象")
                merged[key] = {**merged.get(key, {}), **item}
        work[field] = merged


def record(state, root, payload):
    allowed = {"版本", "下一步", "待答", "交接", "作答", "作答分项", "展示", "确认", "缺依据", "单元", "复核单元", "小测处置",
               "复判验收", "主题题", "综合题核验", "复述题", "复述核验", "变化证据核验", "收尾证据核验",
               "缩小范围", "恢复复核"}
    require(set(payload) <= allowed, "记录请求包含不支持的字段")
    require("展示" not in payload or type(payload["展示"]) is bool, "展示须为布尔值")
    if "缩小范围" in payload:
        return record_scope_change(state, root, payload)
    for key, handler, needs_root in (
        ("收尾证据核验", record_wrap_review, True),
        ("复述核验", record_retell_review, True),
        ("变化证据核验", record_retell_task_review, True),
        ("综合题核验", record_integrated_review, False),
        ("复判验收", reopen_unit_review, False),
    ):
        if key in payload:
            require(set(payload) == {"版本", key}, f"{key}须单独提交")
            if needs_root:
                handler(state, root, payload[key])
            else:
                handler(state, payload[key])
            return
    if "复核单元" in payload:
        require(set(payload) == {"版本", "复核单元"}, "复核单元须单独提交")
        require(state["阶段"] == 4 and payload["复核单元"] in prior_reviews_needed(state, root), "该单元无需复核既有验收")
        require("复核前单元" not in state, "请先完成正在复核的单元")
        current = current_checkpoint(state)
        require(not current.get("待答"), "先处理当前待答，再复核既有单元")
        unit_id = payload["复核单元"]
        progress = state["单元进度"][unit_id]
        progress.setdefault("历史验收", []).append({
            "验收": progress.get("验收"), "证据核验": progress.get("证据核验"),
            "反证核验": progress.get("反证核验"),
        })
        progress["已达标"] = False
        state["复核前单元"] = state["当前单元"]
        state["当前单元"] = unit_id
        reopened = state["阶段记录"].setdefault(checkpoint_key(state), {})
        reopened["下一步"] = "复核当前单元的原题、作答与验收证据，再完成两轮核验"
    checkpoint = state["阶段记录"].setdefault(checkpoint_key(state), {})
    require(isinstance(payload.get("作答", []), list), "作答须为列表")
    handoff = payload.get("交接", {})
    require(isinstance(handoff, dict), "交接须为对象")
    if "小测处置" in payload:
        require(state["阶段"] == 2 and set(payload) <= {"版本", "作答", "待答", "下一步", "小测处置"}
                and "待答" in payload and payload["待答"] is None, "小测处置须与本轮原始作答及清空待答一同提交")
    if state["阶段"] == 2:
        require("未测" not in handoff, "请用小测处置登记跳过或提前结束，依赖剪枝由工具计算")
    if state["阶段"] in (5, 7):
        require("复核恢复" not in handoff, "复核恢复须引用补讲后的实际作答登记")
    if state["阶段"] == 5:
        require(not {"题目记录", "在问题目", "综合题核验"} & set(handoff), "题目记录和综合题核验须通过各自操作登记")
        record_topic_question(state, checkpoint, payload)
    else:
        require("主题题" not in payload, "主题题仅用于第五阶段")
    if state["阶段"] == 6:
        require(not SHEET_FILE_FIELDS & set(handoff), "请使用文件工具保存和登记速查表")
        require(not SHEET_DISPLAY_FIELDS & set(handoff), "请使用核验速查表展示，不能用摘要直接登记展示")
    if state["阶段"] == 8:
        if state.get("质量版本") and "终审" in handoff:
            audit = handoff["终审"]
            quality.fields(audit, ("目标","覆盖","深度","掌握","流程","局限"), "五项终审")
            text_list(audit.get("未解决"), "终审未解决问题", allow_empty=True)
        require(not WRAP_TOOL_FIELDS & set(handoff), "收尾证据核验和展示凭证须通过对应的工具操作登记")
    if state["阶段"] == 7:
        require(not {"复述轮次", "完整复述", "变化证据核验"} & set(handoff), "请通过复述题和核验操作登记复述")
        record_retell_turn(state, checkpoint, payload)
    else:
        require("复述题" not in payload, "复述题仅用于第七阶段")
    previous_question = checkpoint.get("待答")
    answered_question = text_value(previous_question) and "待答" in payload and payload["待答"] != previous_question
    if answered_question:
        withdrawn_question = state["阶段"] == 5 and "撤题原因" in (payload.get("主题题") or {})
        replacement = payload.get("展示") and text_value(payload.get("待答"))
        def current_reply(row):
            if not isinstance(row, dict):
                return False
            prior = state["作答"].get(row.get("编号"))
            if prior is None:
                return True
            ticket = checkpoint.get("交接", {}).get("在问题目")
            since = checkpoint.get("待答版本")
            if since is None and state["阶段"] == 2 and isinstance(ticket, dict):
                since = ticket.get("提取版本", state["版本"]) + 1
            return (prior.get("阶段") == state["阶段"] and
                    prior.get("记录版本", 0) > (since if since is not None else state["版本"]) and
                    prior.get("对应问题", previous_question) == previous_question)
        require(withdrawn_question or replacement or payload.get("确认") or
                any(current_reply(row) for row in payload.get("作答", [])),
                "请保留待答，收到对应作答后再清空或替换")
    for field in ("下一步", "待答"):
        if field in payload:
            value = payload[field]
            require(value is None or text_value(value), f"{field}须为文本或空值")
            if field == "待答" and value and value != previous_question:
                checkpoint["待答版本"] = state["版本"] + 1
                plain = re.sub(r"(?s)```.*?```|`[^`]*`|https?://[^\s？。，]+|「[^」]*」|“[^”]*”", "", value)
                combined = state["阶段"] == 1 and re.search(r"学什么|学习对象", plain) and re.search(r"用途|用来做什么", plain)
                require(len(re.findall(r"[?？]+", plain)) <= (2 if combined else 1), "每次只登记一个问题，请保留一项待答")
            checkpoint[field] = value
    work = checkpoint.setdefault("交接", {})
    before = dict(work)
    if state["阶段"] == 2:
        mode = baseline_mode(before)
        if "起点选择" in handoff:
            choice = handoff["起点选择"]
            require(not before.get("能力清单") and not before.get("题包编号"), "已开始小测，请用小测处置")
            require(exact_fields(choice, {"方式", "作答"}) and choice["方式"] in (*DIRECT_START, "简短小测", "完整小测")
                    and text_value(choice["作答"]), "须登记起点方式和原答编号")
            mode = choice["方式"]
        if set(handoff) & {"能力清单", "题包编号", "清单已展示", "逐项", "在问题目", "结论已展示"}:
            require(mode in ("简短小测", "完整小测"), "先按学习者意愿选择小测方式")
        if mode == "简短小测" and "能力清单" in handoff:
            require(len(handoff["能力清单"]) == 1, "简测只选一项核心能力")
    merge_handoff(state, work, handoff)
    if state["阶段"] == 2 and {"能力清单", "逐项"} & handoff.keys():
        abilities = baseline_abilities(work)
        require(set(handoff.get("逐项", {})) <= set(abilities), "逐项结论须引用当前能力编号")
        if "能力清单" in handoff:
            for field in ("逐项", "未测"):
                if field in work:
                    work[field] = {key: item for key, item in work[field].items() if key in abilities}
        if "逐项" in handoff and "未测" in work:
            work["未测"] = {key: item for key, item in work["未测"].items() if key not in handoff["逐项"]}
        if "结论已展示" not in handoff and any(before.get(field) != work.get(field) for field in ("能力清单", "逐项", "未测")):
            work.pop("结论已展示", None)
    if state["阶段"] == 2 and "题包编号" in handoff:
        keep_pending_baseline_ticket(root, state, before, work)
    if payload.get("展示") or payload.get("确认"):
        require(state["阶段"] in (1, 3), "目标和阶梯确认仅适用于对应阶段")
        require(not (payload.get("展示") and payload.get("确认")), "须在展示后取得学习者另一次明确答复")
    topic, unit = state["当前主题"], state["当前单元"]
    if state["阶段"] == 4 and unit is not None:
        topic = route_unit(state, unit)[0]["编号"]
    for response in payload.get("作答", []):
        require(isinstance(response, dict), "每条作答须为对象")
        require(set(response) <= {"编号", "原文", "附件", "表现", "题型", "考点"}, "作答包含不支持的字段")
        key = response.get("编号")
        require(text_value(key), "须为原始作答提供稳定编号")
        attachments = text_list(response.get("附件", []), "附件位置", allow_empty=True)
        require(isinstance(response.get("原文", ""), str) and (text_value(response.get("原文")) or attachments), "须保留原文或附件位置")
        require(response.get("表现") in (*PERFORMANCE, None), f"表现标记无效：{key}")
        stored = state["作答"].get(key)
        if stored is None or (response.get("表现") and not stored.get("表现")):
            for name in (stored or response).get("附件", []):
                file = root / name
                require(file.is_file(), "作答附件不存在或不是文件，请核对位置")
                try:
                    with file.open("rb") as stream:
                        stream.read(1)
                except OSError as error:
                    raise GateError("作答附件不可读，请核对位置") from error
        if stored is not None:
            refinements = {"表现", "题型", "考点"}
            for field, value in response.items():
                if field in refinements and stored.get(field) is None:
                    stored[field] = value
                else:
                    require(stored.get(field) == value, f"已有作答不能被覆盖：{key}")
            continue
        stored_response = {
            **response, "阶段": state["阶段"], "主题": topic, "单元": unit, "记录版本": state["版本"] + 1,
        }
        ticket = before.get("在问题目") if state["阶段"] == 2 else None
        if ticket and response.get("考点") == ticket["能力编号"] and response.get("题型") == ticket["题型"]:
            stored_response["题包编号"] = ticket["题包编号"]
        if answered_question:
            stored_response["对应问题"] = previous_question
        state["作答"][key] = stored_response
    if state["阶段"] == 2 and "起点选择" in handoff:
        reply = answer(state, handoff["起点选择"]["作答"])
        require(reply["阶段"] in (1, 2) and text_value(reply.get("原文"))
                and reply["原文"].strip() not in ("确认", "继续", "好的", "是"), "须引用学习者说明基础或测试意愿的原话")
        selected = re.fullmatch(r"(?:我选|选|第)?([1-4一二三四])(?:项)?[。.!！]?", unicodedata.normalize("NFKC", reply["原文"].strip()))
        if selected:
            expected = ("零基础", "简短小测", "完整小测", "主动跳过")["1234一二三四".index(selected[1]) % 4]
            require(expected == handoff["起点选择"]["方式"], "起点方式与选项编号不符")
    if "作答分项" in payload:
        record_fragments(state, payload["作答分项"])
    if "恢复复核" in payload:
        require(not checkpoint.get("待答"), "先处理当前待答，再恢复复核")
        record_review_resume(state, work, payload["恢复复核"])
    if "小测处置" in payload:
        record_baseline_disposition(state, root, work, payload["小测处置"])
    if payload.get("确认"):
        register_confirmation(state, root, checkpoint, work, payload["确认"])
    record_sources(state, payload.get("缺依据", []), topic)
    if state["阶段"] == 8 and "各项达标" in handoff:
        validate_wrap_findings(state, handoff["各项达标"])
    if "单元" in payload:
        update = payload["单元"]
        require(isinstance(update, dict), "单元进度须为对象")
        if "放弃" in update:
            require(set(payload) <= {"版本", "单元", "作答", "待答", "下一步"}, "单元放弃须与其他进度更新分开提交")
            record_unit_abandonment(state, update, previous_question, checkpoint.get("待答"))
        else:
            if update.get("挂起") or update.get("完成"):
                require(not checkpoint.get("待答"), "当前单元仍在等待学习者作答")
            if update.get("步进") == 6 and previous_question and checkpoint.get("待答") == previous_question:
                progress = state["单元进度"].get(unit, {})
                require(progress.get("步进") == 6, "进入练习前须用本轮实际作答处理理解问题")
            record_unit(state, root, update, checkpoint.get("待答"))
    elif state["阶段"] == 4 and unit is None and payload.get("缺依据"):
        study_next_unit(state, after_hang=any(item.get("学习者无法提供") for item in blocked_sources(state).values()))
    if payload.get("展示"):
        return prepare_confirmation(state, root, checkpoint, work, checkpoint.get("待答"))


def topic_hinted(state, topic_id):
    hinted = {}
    topic = active_topic(state)
    retained = {*topic["起点缺口"], *topic["须掌握"],
                *(point for unit in topic["单元"] for point in unit["知识点"])}

    def include(key, response, source, reference):
        if response["阶段"] in (4, 5) and response["主题"] == topic_id and source.get("表现") == "提示后完成":
            point = source.get("考点") or key
            if response["阶段"] == 4 and unit_abandoned(state, response.get("单元")) and point not in retained:
                return
            item = hinted.setdefault(point, {"最近提示版本": 0, "证据": []})
            item["最近提示版本"] = max(item["最近提示版本"], response["记录版本"])
            item["证据"].append(reference)

    for key, response in state["作答"].items():
        include(key, response, response, key)
    for key, fragment in state.get("作答分项", {}).items():
        original = answer(state, fragment["作答"])
        include(key, original, fragment, {"分项": key})
    return hinted


def topic_baseline(state, topic):
    gaps = set(topic["起点缺口"])
    work = previous_handoff(state, 2)
    unmeasured = baseline_unmeasured(state, work)
    return {key: item for key, item in work.get("逐项", {}).items()
            if key not in unmeasured and gaps.intersection(item.get("具体缺口", []))}


def topic_review_points(state, topic):
    return {*topic["起点缺口"], *topic["须掌握"], *topic_hinted(state, topic["编号"])}


def topic_review_attempts(state, work, points):
    fragments = {}
    for item in state.get("作答分项", {}).values():
        point = item.get("考点")
        if text_value(point) and point in points:
            fragments.setdefault((item["作答"], point), set()).add(item["表现"])

    questions = work.get("题目记录", {}).values()
    for question in sorted(questions, key=lambda item: item["出题版本"]):
        if question.get("撤题原因") or question["题型"] not in TOPIC_VARIATIONS:
            continue
        response_id = question.get("作答")
        response = state["作答"].get(response_id)
        if not response:
            continue
        reported = response.get("考点")
        checked = set(question.get("复核考点", []))
        if text_value(reported) and reported in points:
            checked.add(reported)
        independent = response.get("表现") == "独立完成" and not question.get("已给关键帮助")
        for point in checked & points:
            marks = fragments.get((response_id, point))
            if question.get("已给关键帮助") and (len(checked) == 1 or reported == point):
                yield point, False, response_id, response["记录版本"]
            elif marks:
                yield point, marks == {"独立完成"}, response_id, response["记录版本"]
            elif independent or len(checked) == 1 or reported == point:
                yield point, independent, response_id, response["记录版本"]


def retell_review_attempts(state, work, points):
    for turn in work.get("复述轮次", []):
        response_id = turn.get("作答")
        response = state["作答"].get(response_id)
        if not response:
            continue
        for point, finding in turn.get("逐项核验", {}).items():
            if point not in points:
                continue
            verdict = finding["结论"]
            if verdict == "讲清" or (turn["题型"] == "要点补述" and verdict in ("遗漏", "讲错")):
                yield point, verdict == "讲清", response_id, response["记录版本"]


def paused_reviews(state, work, points):
    resumed = work.get("复核恢复", {})
    single_retry = set(resumed) if state["阶段"] == 5 else set()
    attempts = topic_review_attempts if state["阶段"] == 5 else retell_review_attempts
    failures = {}
    for point, passed, response_id, version in attempts(state, work, points):
        if version <= resumed.get(point, {}).get("版本", 0):
            continue
        if passed:
            failures.pop(point, None)
            single_retry.discard(point)
            continue
        count = failures.get(point, {}).get("连续未通过", 0) + 1
        failures[point] = {"连续未通过": count, "最后作答": response_id, "最后版本": version}
    return {point: item for point, item in failures.items()
            if item["连续未通过"] >= (1 if point in single_retry else REVIEW_FAILURE_LIMIT)}


def record_review_resume(state, work, request):
    stage = state["阶段"]
    require(stage in (5, 7), "恢复复核仅用于第五或第七阶段")
    require(exact_fields(request, {"考点", "作答"}), "恢复复核须指定考点和学习者作答")
    topic = active_topic(state)
    points = topic_review_points(state, topic) if stage == 5 else set(topic["须掌握"])
    paused = paused_reviews(state, work, points)
    point = request["考点"]
    require(text_value(point) and point in paused, "指定的考点当前无需恢复")
    response_id = request["作答"]
    response = answer(state, response_id, stage=stage, topic=topic["编号"], after=paused[point]["最后版本"])
    used = work.setdefault("复核恢复", {})
    require(all(item["作答"] != response_id for item in used.values()), "请登记针对该考点的新理解确认")
    reply = unicodedata.normalize("NFKC", response.get("原文", ""))
    negative = re.search(
        r"[?]|(?:不|没(?:有)?|未)(?:太|很|完全|能)?\s*(?:懂|明白|理解|弄懂|清楚)"
        r"|还有疑问|(?:理解|明白|懂)了(?:一半|部分)|(?:不|不能|暂缓)(?:可以)?(?:复核|再试)",
        reply,
    )
    affirmative = re.search(r"(?:理解|明白|弄懂|懂)了|(?:已经|现在)(?:理解|明白|懂了)|可以(?:复核|再试)", reply)
    explained = response.get("考点") == point and response.get("表现") in PERFORMANCE[:2]
    require(not negative and (affirmative or explained), "补讲后须保存学习者确认理解的原话或实际解释")
    require(response.get("考点") in (None, point), "恢复须引用该考点的理解确认")
    require(len(paused) == 1 or response.get("考点") == point or point in reply, "多个考点暂停时须注明本次确认的考点")
    used[point] = {"作答": response_id, "版本": response["记录版本"]}


def topic_prompt_key(prompt):
    # 忽略中文行文标点、空白和句末标点，保留题内的代码运算符和数字分隔符。
    prompt = unicodedata.normalize("NFC", prompt)
    prompt = re.sub(r"[\s，。！？；：、]+", "", prompt)
    return prompt.rstrip(".!?;,:")


def require_new_topic_prompt(state, prompt, issued):
    key = topic_prompt_key(prompt)
    previous = historical_question_texts(state, {"阶段": 4, "单元": None})
    previous.extend(response.get("对应问题") for response in state["作答"].values() if response["阶段"] == 4)
    for label, checkpoint in state["阶段记录"].items():
        stage = json.loads(label)[0]
        if stage == "4":
            previous.append(checkpoint.get("待答"))
        elif stage == "5":
            previous.extend(item["题面"] for item in checkpoint.get("交接", {}).get("题目记录", {}).values()
                            if item["出题版本"] < issued)
    require(all(topic_prompt_key(old) != key for old in previous if text_value(old)),
            "独立复核须使用新变化情境，不能重复第四阶段原题或第五阶段已出题面")


def record_topic_question(state, checkpoint, payload):
    work = checkpoint.setdefault("交接", {})
    questions = work.setdefault("题目记录", {})
    active = work.get("在问题目")
    pending = checkpoint.get("待答")
    responses = payload.get("作答", [])
    if "主题题" in payload:
        request = payload["主题题"]
        require(isinstance(request, dict), "主题题须为对象")
        require(not responses, "主题题操作与作答须分开登记")
        if set(request) == {"已给关键帮助"}:
            require(active and request["已给关键帮助"] is True and "待答" not in payload, "须对正在等待的一题登记帮助")
            questions[active]["已给关键帮助"] = True
            return
        if set(request) == {"撤题原因"}:
            require(active and text_value(request["撤题原因"]) and "待答" in payload and payload["待答"] is None,
                    "撤题须注明题目或材料错误并清空待答")
            questions[active]["撤题原因"] = request["撤题原因"]
            work.pop("在问题目")
            return
        require(not active and not pending, "当前已有一道待答题，请先处理")
        require(set(request) == {"编号", "题型", "复核考点", "涉及单元"} and text_value(payload.get("待答")),
                "须为一道题登记完整待答、编号、题型、复核考点和涉及单元")
        key, kind = request["编号"], request["题型"]
        require(text_value(key) and key not in questions, "主题题编号须非空且未使用")
        require(kind in TOPIC_KINDS, "主题题题型无效")
        points = text_list(request["复核考点"], "复核考点", allow_empty=True)
        units = text_list(request["涉及单元"], "涉及单元", allow_empty=True)
        topic = active_topic(state)
        require(set(units) <= {item["编号"] for item in topic["单元"]}, "涉及单元须属于当前主题")
        require(kind != "跨单元" or len(units) >= 2, "跨单元题须涉及当前主题至少两个单元")
        if points:
            known_points = topic_review_points(state, topic)
            require(kind in TOPIC_VARIATIONS and set(points) <= known_points,
                    "复核考点须用本主题的变化任务、跨单元题或综合场景题核对")
            paused = set(points) & paused_reviews(state, work, known_points).keys()
            require(not paused, f"考点已暂停复核，请先补讲并确认理解：{'、'.join(sorted(paused))}")
            require_new_topic_prompt(state, payload["待答"], state["版本"] + 1)
        questions[key] = {**request, "题面": payload["待答"], "出题版本": state["版本"] + 1}
        work["在问题目"] = key
    elif "待答" in payload and payload["待答"] != pending:
        require(active and payload["待答"] is None, "须先处理当前题，再单独登记下一题")
        require(len(responses) == 1 and isinstance(responses[0], dict), "当前题须绑定本轮一条原始作答")
        response = responses[0]
        key = response.get("编号")
        require(text_value(key) and key not in state["作答"], "当前题须绑定新的原始作答编号")
        question = questions[active]
        require(response.get("题型") == question["题型"] and response.get("表现") in PERFORMANCE,
                "作答须记录与当前题一致的题型及实际表现")
        require(not question.get("已给关键帮助") or response["表现"] != "独立完成", "接受关键帮助的作答不能记为独立完成")
        question["作答"] = key
        work.pop("在问题目")


def topic_question_for_answer(work, response_id, response):
    question = next((item for item in work.get("题目记录", {}).values() if item.get("作答") == response_id), None)
    require(question and question["出题版本"] < response["记录版本"]
            and question["题面"] == response.get("对应问题"), f"作答须关联本主题已经作答的登记题目：{response_id}")
    require(question["题型"] != "诊断", "诊断问题不能计作掌握证据")
    return question


def integrated_review_material(state):
    require(state["阶段"] == 5, "综合题核验仅用于第五阶段")
    work = current_checkpoint(state).get("交接", {})
    topic = active_topic(state)
    candidate = work.get("综合题")
    require(text_value(candidate), "须通过至少一道本主题的跨单元或综合场景题")
    response = answer(state, candidate, stage=5, topic=topic["编号"], kinds=TOPIC_INTEGRATED)
    question = topic_question_for_answer(work, candidate, response)
    material = {
        "主题": topic["编号"], "目标": confirmed_goal(state),
        "题号": question["编号"], "出题版本": question["出题版本"],
        "题型": question["题型"], "题面": question["题面"],
        "涉及单元": {unit["编号"]: unit["完成标准"] for unit in topic["单元"] if unit["编号"] in question["涉及单元"]},
        "作答": candidate, "原始作答": response.get("原文", ""), "附件": response.get("附件", []),
    }
    material["摘要"] = content_digest(material)
    return material


def check_integrated_review(material, review):
    require(exact_fields(review, {"作答", "摘要", "审阅方式", "任务检查", "单元检查"}),
            "综合题核验须登记作答、摘要、审阅方式、任务检查和单元检查")
    require(review["作答"] == material["作答"] and review["摘要"] == material["摘要"], "综合题候选已变更，请重新读取核验材料")
    require(review["审阅方式"] in ("独立 Agent", "同一 Agent 反查"), "须如实登记综合题审阅方式")
    tasks = review["任务检查"]
    units = review["单元检查"]
    require(isinstance(tasks, list) and tasks, "综合题核验至少须检查交付成果与题目条件")
    require(exact_fields(units, set(material["涉及单元"])), "综合题核验须逐项覆盖登记的单元")

    passed = True
    for item in [*tasks, *units.values()]:
        require(exact_fields(item, {"检查项", "题面依据", "作答依据", "结论", "说明"}),
                "综合题检查须有检查项、题面依据、作答依据、结论和说明")
        excerpt = item["题面依据"]
        require(text_value(excerpt) and excerpt in material["题面"], "题面依据须逐字引自该题")
        require(text_value(item["检查项"]) and text_value(item["说明"]), "须写明实际检查项和判断理由")
        require(item["结论"] in ("通过", "未通过", "待核实"), "综合题检查结论无效")
        evidence = item["作答依据"]
        if evidence is None:
            require(item["结论"] != "通过", "通过的检查须引用实际作答或交付成果")
        else:
            require(isinstance(evidence, dict), "作答依据须引用原文片段或已登记的附件及定位")
            if set(evidence) == {"原文片段"}:
                quote = evidence["原文片段"]
                require(text_value(quote) and quote in material["原始作答"], "作答依据须逐字引自该题的原始作答")
            else:
                require(set(evidence) == {"附件", "定位"} and evidence["附件"] in material["附件"]
                        and text_value(evidence["定位"]), "作答依据须引用原作答登记的附件并注明定位")
        passed = passed and item["结论"] == "通过"
    return passed


def record_integrated_review(state, review):
    material = integrated_review_material(state)
    checkpoint = state["阶段记录"][checkpoint_key(state)]
    require(not checkpoint.get("待答"), "请先处理正在等待的题目")
    check_integrated_review(material, review)
    checkpoint["交接"]["综合题核验"] = review


def check_topic_proof(state, work, evidence, topic_id, label, *, baseline=False):
    proof(state, evidence)
    for field in ("讲清", "变化"):
        reference = evidence[field]
        response_id = reference if isinstance(reference, str) else state["作答分项"][reference["分项"]]["作答"]
        response = answer(state, response_id)
        if baseline and response["阶段"] == 2:
            baseline_work = previous_handoff(state, 2)
            unmeasured = baseline_unmeasured(state, baseline_work)
            mastered = (item.get("掌握证据") or baseline_evidence(item) for key, item in baseline_work.get("逐项", {}).items()
                        if key not in unmeasured and item.get("已掌握"))
            require(any(response_id in baseline_response_ids(item.get(field), f"{label} {field}掌握证据") for item in mastered),
                    f"须引用起点小测已掌握证据：{label}")
            continue
        require(response["阶段"] in (4, 5) and response["主题"] == topic_id, f"须引用本主题学习后的证据：{label}")
        if response["阶段"] == 5:
            question = topic_question_for_answer(work, response_id, response)
            require(field != "变化" or question["题型"] in TOPIC_VARIATIONS, f"须用变化情境核验：{label}")


def check_topic(state, work):
    topic = active_topic(state)
    topic_id = topic["编号"]
    require(not work.get("在问题目"), "当前主题仍有一道待答题")
    points = topic_review_points(state, topic)
    require(not paused_reviews(state, work, points), "当前主题有暂停复核的考点")
    need_retry = {point: item["版本"] for point, item in work.get("复核恢复", {}).items() if point in points}
    if need_retry:
        for point, passed, _, version in topic_review_attempts(state, work, points):
            if passed and point in need_retry and version > need_retry[point]:
                need_retry.pop(point)
        require(not need_retry, "补讲及理解确认后仍须通过一道新的独立变化题")
    material = integrated_review_material(state)
    answer(state, material["作答"], marks=PERFORMANCE[:2])
    review = work.get("综合题核验")
    require(review is not None, "须核验综合题的原始作答和实际交付成果")
    require(check_integrated_review(material, review), "综合题仍有未通过或待核实的检查项")
    if state.get("质量版本"):
        quality.transfer(state, topic, work)
    for field, labels, baseline in (
        ("缺口复核", topic["起点缺口"], False), ("掌握证据", topic["须掌握"], True)
    ):
        mapping = work.get(field, {})
        require(isinstance(mapping, dict) and set(labels) <= set(mapping), f"请补齐本主题的{field}")
        for label in labels:
            check_topic_proof(state, work, mapping[label], topic_id, label, baseline=baseline)
    evidence = work.get("提示后复核", {})
    require(isinstance(evidence, dict), "提示后复核须按考点登记")
    for point, item in topic_hinted(state, topic_id).items():
        response_id = evidence.get(point)
        require(text_value(response_id), f"须独立复核提示后考点：{point}")
        response = answer(state, response_id, stage=5, topic=topic_id, after=item["最近提示版本"],
                          marks=("独立完成",), kinds=TOPIC_VARIATIONS)
        question = topic_question_for_answer(work, response_id, response)
        require(point in question["复核考点"] and question["出题版本"] > item["最近提示版本"]
                and not question.get("已给关键帮助"), f"须在提示后另用一道未给关键帮助的变化题复核：{point}")
        require_new_topic_prompt(state, question["题面"], question["出题版本"])


def validate_sheet_markdown(content):
    require(text_value(content), "速查表正文不能为空")
    sections = {}
    current = None
    fence = None
    for line in content.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
            if current is not None:
                sections[current].append("代码块")
            continue
        inline = re.sub(r"(`+).+?\1", "", line)
        require(not re.search(r"<!--|</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*|\s*/?)>", inline),
                "速查表正文须使用可见 Markdown，代码块和行内代码之外不能使用 HTML 注释或标签")
        heading = re.fullmatch(r"##[ \t]+(.+?)\s*", line)
        if heading:
            current = heading[1]
            require(current not in sections, f"速查表正文标题重复：{current}")
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    require(fence is None, "速查表含未闭合的代码块")
    require(tuple(sections) == SHEET_SECTIONS, "速查表正文须按顺序包含六项固定内容")
    for title, lines in sections.items():
        require(any(text_value(line) for line in lines), f"速查表内容为空：{title}")
    parts = {}
    current = None
    for line in sections["自测题与答案"]:
        heading = re.fullmatch(r"###[ \t]+(.+?)\s*", line)
        if heading:
            current = heading[1]
            require(current not in parts, f"自测题区标题重复：{current}")
            parts[current] = []
        elif current is not None:
            number = re.match(r"^([0-9]+)\.[ \t]+\S", line)
            if number:
                parts[current].append(number[1])
    require(tuple(parts) == ("自测题", "参考答案"), "须先单列自测题，再单列参考答案")
    for title, numbers in parts.items():
        require(numbers == ["1", "2", "3", "4", "5"], f"{title}须按序列出 1 至 5 共五项")


def sheet_path(state, root, filename):
    require(text_value(filename) and re.fullmatch(r'02_主题速查表_[^<>:"/\\|?*\x00-\x1f]+\.md', filename),
            "速查表文件名无效")
    folder = artifact_directory(state, root)
    path = folder / filename
    require(path.resolve().parent == folder and not path.is_symlink(), "速查表须是本对话产物目录中的文件")
    return path


def sheet_readonly(path):
    info = path.stat()
    return bool(info.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY) if os.name == "nt" else not info.st_mode & 0o222


def verified_sheet(state, root, work):
    filename = work.get("速查表")
    require(text_value(filename), "请先核对、保存并锁定速查表")
    path = sheet_path(state, root, filename)
    require(set(work.get("核对项", [])) == set(SHEET_SECTIONS), "速查表须核对六项固定内容")
    require(work.get("自测题数") == work.get("参考答案数") == 5, "须核对五道自测题和对应答案")
    require(path.is_file(), "缺少已登记的速查表文件")
    require(sheet_readonly(path), "速查表尚未加只读锁")
    data = path.read_bytes()
    content = data.decode("utf-8")
    validate_sheet_markdown(content)
    digest = hashlib.sha256(data).hexdigest()
    require(work.get("速查表摘要") == digest, "速查表内容已变更，请核对当前文件")
    return path, content, digest


def check_sheet(state, root, work):
    path, _, digest = verified_sheet(state, root, work)
    prepared = work.get("速查表展示准备", {})
    receipt = work.get("速查表展示凭证", {})
    require(receipt.get("摘要") == prepared.get("摘要") == digest
            and display_message_id(receipt.get("消息编号")) and text_value(prepared.get("标记"))
            and receipt.get("标记") == prepared["标记"],
            "须在原学习对话完整展示锁定正文并通过展示核验")
    filename = path.name
    for key, checkpoint in state["阶段记录"].items():
        scope = json.loads(key)
        if scope[0] == "6" and scope[1] != state["当前主题"]:
            other = checkpoint.get("交接", {}).get("速查表")
            require(not other or os.path.normcase(other) != os.path.normcase(filename), "不同主题须保存为不同的速查表文件")


def unreviewed_retell(rounds):
    return next((turn["作答"] for turn in rounds if turn["题型"] != "变化任务"
                 and turn.get("作答") and not turn.get("逐项核验")), None)


def record_retell_turn(state, checkpoint, payload):
    work = checkpoint.setdefault("交接", {})
    rounds = work.setdefault("复述轮次", [])
    pending = checkpoint.get("待答")
    responses = payload.get("作答", [])
    if "复述题" in payload:
        require(not pending, "当前还有一项待答，请先处理")
        unfinished = unreviewed_retell(rounds)
        require(not unfinished, f"请先核验已作答的复述：{unfinished}")
        require(not responses and text_value(payload.get("待答")), "须先单独登记一道复述任务")
        question = payload["复述题"]
        require(exact_fields(question, {"题型", "要点"}), "复述题须注明题型和要点")
        kind, point = question["题型"], question["要点"]
        points = set(active_topic(state)["须掌握"])
        if kind == "完整复述":
            require(point is None, "完整复述须覆盖本主题全部必讲要点")
            if state.get("质量版本"):
                quality.check_conflicts(rounds, points)
        else:
            require(kind in ("要点补述", "变化任务") and point in points,
                    "补述或变化任务须只针对一个本主题必讲要点")
            require(rounds, "请先邀请学习者完整复述主题")
        paused = paused_reviews(state, work, points)
        require(not (paused and (kind == "完整复述" or (kind == "要点补述" and point in paused))),
                "要点已暂停复述，请先补讲并确认理解")
        rounds.append({**question, "题面": payload["待答"], "提问版本": state["版本"] + 1})
        if kind != "变化任务":
            work.pop("完整复述", None)
    elif "待答" in payload and payload["待答"] != pending:
        require(pending and payload["待答"] is None and rounds and not rounds[-1].get("作答"),
                "请先处理当前复述任务，再登记下一项")
        require(len(responses) == 1 and isinstance(responses[0], dict), "当前复述任务须绑定一条原始作答")
        response = responses[0]
        key = response.get("编号")
        require(text_value(key) and key not in state["作答"], "当前复述任务须绑定新的作答编号")
        require(response.get("题型") == rounds[-1]["题型"] and response.get("表现") in PERFORMANCE,
                "作答须记录与待答一致的题型及实际表现")
        rounds[-1]["作答"] = key


def check_retell_own_words(state, root, original):
    def key(text):
        return "".join(char for char in unicodedata.normalize("NFKC", text) if char.isalnum())

    raw = original.get("原文", "")
    if not text_value(raw):
        return  # 语音或其他附件中的表达由审阅者实际核对。
    sheet = topic_stage_work(state, 6)
    path = sheet_path(state, root, sheet.get("速查表"))
    content = path.read_text(encoding="utf-8-sig")
    stored = key(content)
    require(not stored or key(raw) != stored, "整篇照读或照抄速查表不能视为用自己的话讲清")


def record_retell_review(state, root, review):
    require(state["阶段"] == 7, "复述核验仅用于第七阶段")
    checkpoint = current_checkpoint(state)
    work = checkpoint.get("交接", {})
    rounds = work.get("复述轮次", [])
    require(isinstance(review, dict), "复述核验须为对象")
    review = dict(review)
    expected = {"作答", "逐项", "对照"} if state.get("质量版本") else {"作答", "逐项"}
    require(exact_fields(review, expected), "复述核验须包含：" + "、".join(sorted(expected)))
    require(text_value(review["作答"]), "复述核验须关联已经作答的完整复述或要点补述")
    turn = next((item for item in rounds if item["题型"] != "变化任务" and item.get("作答") == review["作答"]), None)
    require(turn, "复述核验须关联已经作答的完整复述或要点补述")
    topic = active_topic(state)
    original = answer(state, review["作答"], stage=7, topic=topic["编号"])
    labels = topic["须掌握"] if turn["题型"] == "完整复述" else [turn["要点"]]
    findings = review["逐项"]
    require(exact_fields(findings, set(labels)), "复述核验须逐项覆盖本轮要求讲的要点")
    for item in findings.values():
        require(exact_fields(item, {"结论", "证据", "说明"}), "复述核验须保存结论、证据和说明")
        require(item["结论"] in ("讲清", "遗漏", "讲错", "待核实") and text_value(item["说明"]), "复述核验结论或说明无效")
        evidence = item["证据"]
        if evidence is None:
            require(item["结论"] != "讲清", "讲清须引用本轮原始复述证据")
        elif exact_fields(evidence, {"原文片段"}):
            quote = evidence["原文片段"]
            require(text_value(quote) and quote in original.get("原文", ""), "复述证据须逐字引自本轮原文")
        else:
            require(exact_fields(evidence, {"附件", "定位"})
                    and evidence["附件"] in original.get("附件", []) and text_value(evidence["定位"]),
                    "复述证据须引用原答登记的附件及可核对的位置")
    complete = all(item["结论"] == "讲清" for item in findings.values())
    if complete:
        check_retell_own_words(state, root, original)
    if state.get("质量版本"):
        quality.review_retell(state, turn, rounds, review)
    turn["逐项核验"] = findings
    latest = next(item for item in reversed(rounds) if item["题型"] != "变化任务")
    if turn is latest and turn["题型"] == "完整复述":
        if complete:
            require(original.get("表现") in PERFORMANCE[:2], "完整复述的实际表现仍不足")
            work["完整复述"] = review["作答"]
        else:
            work.pop("完整复述", None)


def topic_stage_work(state, stage):
    key = json.dumps([str(stage), state["当前主题"]], ensure_ascii=False)
    return state["阶段记录"].get(key, {}).get("交接", {})


def record_retell_task_review(state, root, review):
    require(state["阶段"] == 7, "变化证据核验仅用于第七阶段")
    require(exact_fields(review, {"要点", "引用", "题面依据", "作答依据", "说明"}),
            "变化证据核验须注明要点、引用、题面依据、作答依据和说明")
    topic = active_topic(state)
    point, reference = review["要点"], review["引用"]
    require(point in topic["须掌握"], "变化证据核验须针对本主题的必讲要点")
    original = evidence_answer(state, reference, marks=PERFORMANCE[:2])
    require(original["主题"] == topic["编号"], "补核的变化任务须属于当前主题")
    work = state["阶段记录"].setdefault(checkpoint_key(state), {}).setdefault("交接", {})
    if original["阶段"] == 5:
        question = topic_question_for_answer(topic_stage_work(state, 5), original["编号"], original)
        require(question["题型"] in TOPIC_VARIATIONS, "变化证据须来自变化情境")
    elif original["阶段"] == 7:
        require(any(turn["题型"] == "变化任务" and turn["要点"] == point and turn.get("作答") == original["编号"]
                    for turn in work.get("复述轮次", [])), "须引用为该要点登记的变化任务")
    else:
        require(original["阶段"] == 4, "补核须引用本主题的学习或检验任务")
    prompt = evidence_question(state, root, original)
    task_material = {key: value for key, value in prompt.items() if key not in ("来源", "说明")}
    excerpt = review["题面依据"]
    require(text_value(excerpt) and contains_recorded_text(task_material, excerpt), "题面依据须逐字引自该任务题面或材料")
    response = selected_evidence(state, reference, original)
    evidence = review["作答依据"]
    require(isinstance(evidence, dict), "须引用实际结果或成果位置")
    if set(evidence) == {"原文片段"}:
        quote = evidence["原文片段"]
        require(text_value(quote) and quote in response.get("原文片段", response.get("原文", "")),
                "作答依据须逐字引自所引用的原答或分项")
    else:
        require(set(evidence) == {"附件", "定位"} and text_value(evidence["定位"])
                and (evidence["附件"] in response.get("附件", []) if response is original
                     else evidence["附件"] == response.get("附件") and evidence["定位"] == response.get("定位")),
                "作答依据须引用所选原答或分项的附件位置")
    require(text_value(review["说明"]), "须说明这项变化任务的实际结果如何支持该要点")
    work.setdefault("变化证据核验", {})[point] = review


def check_retell(state, root, work):
    topic = active_topic(state)
    rounds = work.get("复述轮次", [])
    unfinished = unreviewed_retell(rounds)
    require(not unfinished, f"请先核验已作答的复述：{unfinished}")
    retell = work.get("完整复述")
    require(text_value(retell), "须完成一次用自己的话讲清全部必讲要点的完整复述")
    original = answer(state, retell, stage=7, topic=topic["编号"], marks=PERFORMANCE[:2], kinds=("完整复述",))
    check_retell_own_words(state, root, original)
    last = next((turn for turn in reversed(rounds) if turn["题型"] != "变化任务"), {})
    require(last.get("作答") == retell and original.get("对应问题") == last.get("题面")
            and original["记录版本"] > last["提问版本"], "须核验本次完整复述，补述不能代替完整复述")
    findings = last.get("逐项核验", {})
    require(set(findings) == set(topic["须掌握"]) and all(item["结论"] == "讲清" for item in findings.values()),
            "完整复述仍有未讲清的必讲要点")
    prior = topic_stage_work(state, 5)
    evidence_map = work.get("掌握证据", {})
    require(isinstance(evidence_map, dict) and set(topic["须掌握"]) <= set(evidence_map), "须逐项登记本主题的掌握证据")
    for point in topic["须掌握"]:
        evidence = evidence_map[point]
        proof(state, evidence, retell=retell)
        reference = evidence["变化"]
        if reference == prior.get("掌握证据", {}).get(point, {}).get("变化"):
            continue
        reviewed = work.get("变化证据核验", {}).get(point, {})
        require(reviewed.get("引用") == reference, f"变化证据须与该要点已有核验对应：{point}")


def validate_wrap_findings(state, findings):
    goal = confirmed_goal(state)
    criteria = goal["验收依据"]
    require(exact_fields(findings, set(criteria)), "收尾核对须逐项对应原定验收标准")
    fields = {"讲清", "变化", "业务"} if goal["目标类型"] != "理解型" else {"讲清", "变化"}
    for criterion in criteria:
        item = findings[criterion]
        require(exact_fields(item, {"结论", "依据", "证据"}), f"须记录结论、依据和证据：{criterion}")
        require(item["结论"] in ("待核对", "达标", "尚未核实") and text_value(item["依据"]), f"须记录核对状态和依据：{criterion}")
        if item["结论"] == "尚未核实":
            require(item["证据"] is None, "尚未核实的项目在依据中说明缺项")
            continue
        evidence = item["证据"]
        require(exact_fields(evidence, fields), f"验收标准缺少共同掌握证据：{criterion}")


def wrap_evidence(state, root, criterion, kind, reference):
    original = evidence_answer(state, reference, marks=PERFORMANCE[:2])
    selected = selected_evidence(state, reference, original)
    stage, question_type = original["阶段"], original.get("题型")
    require(stage in (2, 4, 5, 7, 8), "验收证据须来自实际学习或检验任务")
    if kind != "讲清":
        require(stage != 2 or question_type in ("变化", "变化任务"), "起点小测的基础题或等价题不足以证明变化任务或业务成果")
        require(stage != 7 or question_type == "变化任务", "复述原话不能充当变化任务或业务成果")
        if INDEPENDENT_REQUIREMENT.search(criterion):
            require(selected.get("表现") == "独立完成", "原标准要求独立完成，所引用的任务或成果未独立完成")
    if stage == 8:
        require(text_value(original.get("对应问题")), "收尾补证须与实际登记的任务对应")

    attachments = original.get("附件", [])
    if selected is not original:
        attachments = [selected["附件"]] if "附件" in selected else []
    files = {}
    for attachment in attachments:
        path = root / attachment
        if path.is_file():
            files[attachment] = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "引用": reference, "原题": evidence_question(state, root, original), "题型": question_type,
        "原始作答": original.get("原文", ""), "选用原文": selected.get("原文片段", selected.get("原文", "")),
        "附件": attachments, "附件摘要": files, "附件定位": selected.get("定位"),
        "表现": selected["表现"], "阶段": stage, "记录版本": original["记录版本"],
    }


def wrap_review_material(state, root, criterion, item):
    materials = {}
    if item["证据"]:
        for kind, reference in item["证据"].items():
            try:
                materials[kind] = wrap_evidence(state, root, criterion, kind, reference)
            except (ValueError, OSError, KeyError, TypeError) as error:
                materials[kind] = {"引用": reference, "缺项": str(error)}
    data = {"标准": criterion, "证据": materials}
    digest = content_digest(data)
    return {**data, "摘要": digest}


def wrap_materials(state, root, work):
    findings = work.get("各项达标")
    validate_wrap_findings(state, findings)
    return {criterion: wrap_review_material(state, root, criterion, item) for criterion, item in findings.items()}


def verify_wrap_role(state, root, proof_material, review):
    require(isinstance(review, dict) and review.get("结论") in ("支持", "尚未核实") and text_value(review.get("说明")),
            "须说明证据能否支持它的用途")
    if review["结论"] == "尚未核实":
        require(set(review) == {"结论", "说明"}, "待核实证据须写明不足")
        return
    require(set(review) == {"结论", "说明", "题面来源", "题面依据", "作答依据"}, "支持的证据须定位原题和实际作答")
    require("缺项" not in proof_material, proof_material.get("缺项"))
    original = evidence_answer(state, proof_material["引用"])
    validate_question_reference(state, root, original, {**review, "判断": "支持"})
    anchor = review["作答依据"]
    require(isinstance(anchor, dict), "须引用实际作答或附件成果")
    if set(anchor) == {"原文片段"}:
        quote = anchor["原文片段"]
        require(text_value(quote) and quote in proof_material["选用原文"], "作答依据须逐字引自所选原答或分项")
    else:
        require(set(anchor) == {"附件", "定位"} and text_value(anchor["定位"])
                and anchor["附件"] in proof_material["附件摘要"]
                and proof_material["附件定位"] in (None, anchor["定位"]),
                "成果依据须引用所选原答的可读附件及其实际位置")


def wrap_requires_quotation(text):
    return bool(re.search(r"逐字引用|引用[^，。；！？]{0,16}原文|从原文[^，。；！？]{0,6}引用", text))


def question_names_attachment(value, name):
    if isinstance(value, str):
        path = re.escape(name.replace("\\", "/"))
        return bool(re.search(r"(?<![A-Za-z0-9_./-])" + path + r"(?=$|[\s，。；：、,;:）)\]】>」』”’\"'])",
                              value.replace("\\", "/")))
    if isinstance(value, (dict, list)):
        values = value.values() if isinstance(value, dict) else value
        return any(question_names_attachment(child, name) for child in values)
    return False


def read_question_attachment(root, name):
    require(text_value(name) and "://" not in name and not name.startswith(("//", "\\\\")), "原题附件须为本地文件")
    workspace = root.resolve()
    path = (workspace / name).resolve()
    require(path.is_relative_to(workspace), "原题附件须位于学习工作区内")
    require(path.is_file(), "未找到原题附件")
    data = path.read_bytes()
    return data.decode("utf-8-sig"), hashlib.sha256(data).hexdigest()


def verify_wrap_quotation(root, part, kinds, material, roles):
    if not kinds or not wrap_requires_quotation(part["标准片段"]):
        require(not {"原文引文", "原文附件"} & set(part), "原文引文和附件只用于有证据的引用要求")
        return False
    if "原文附件" not in part and any("附件" in roles[kind]["作答依据"] for kind in kinds):
        return True
    quote = part.get("原文引文")
    require(text_value(quote), "原标准要求引用原文，须给出实际引用的原句")
    answers = [material["证据"][kind] for kind in kinds if quote in material["证据"][kind]["选用原文"]]
    if "原文附件" in part:
        name = part["原文附件"]
        require(text_value(name) and any(question_names_attachment(item["原题"], name) for item in answers),
                "原文附件须为支持该引文的作答对应原题中明确提供的文件")
        source, digest = read_question_attachment(root, name)
        require(quote.replace("\r\n", "\n") in source.replace("\r\n", "\n"), "原题附件中没有逐字匹配的引文")
        part["原文附件摘要"] = digest
        return True
    require(any(
        contains_recorded_text(item["原题"], quote) for item in answers
    ), "引文须逐字出现在所选作答和留存的原题材料中")
    return True


def record_wrap_review(state, root, request):
    require(state["阶段"] == 8, "收尾证据核验仅用于第八阶段")
    require(exact_fields(request, {"逐项核对"}), "须提交原定标准的逐项核对")
    submitted = request["逐项核对"]
    work = state["阶段记录"][checkpoint_key(state)]["交接"]
    materials = wrap_materials(state, root, work)
    require(isinstance(submitted, dict) and submitted and set(submitted) <= set(materials), "核对须对应原定验收标准")
    for criterion, review in submitted.items():
        material = materials[criterion]
        require(exact_fields(review, {"摘要", "用途核对", "逐项覆盖"}), "核对须含摘要、用途核对和逐项覆盖")
        require(review["摘要"] == material["摘要"], "证据已变化，请重新读取收尾核验材料")
        roles, parts = review["用途核对"], review["逐项覆盖"]
        require(isinstance(roles, dict) and roles and set(roles) == set(material["证据"]), "须核对每份候选证据的实际用途")
        for kind, finding in roles.items():
            verify_wrap_role(state, root, material["证据"][kind], finding)
        require(isinstance(parts, list) and parts, "须逐段核对原定验收标准")
        quotation_checked = False
        for part in parts:
            require(isinstance(part, dict) and set(part) - {"原文引文", "原文附件"} == {"标准片段", "证据用途", "说明"}
                    and text_value(part["标准片段"]) and text_value(part["说明"]), "须保留标准原文片段并说明覆盖或缺项")
            require(not re.search(r"[。；！？]\s*[^”’」』）】\s]", part["标准片段"]), "标准中的不同句子须分别核对")
            kinds = text_list(part["证据用途"], "片段证据用途", allow_empty=True)
            for kind in kinds:
                require(kind in roles and roles[kind]["结论"] == "支持", "标准片段只能引用已核实用途的证据")
            if kinds and INDEPENDENT_REQUIREMENT.search(part["标准片段"]):
                require(any(material["证据"][kind]["表现"] == "独立完成" for kind in kinds),
                        "要求独立的标准片段须有独立完成的证据")
            if verify_wrap_quotation(root, part, kinds, material, roles):
                quotation_checked = True
        require("".join(part["标准片段"] for part in parts) == criterion, "覆盖须按原文逐段对应整个验收标准")
        if wrap_requires_quotation(criterion) and all(part["证据用途"] for part in parts):
            require(quotation_checked, "原标准的原文引用要求须单独核对")
    work.setdefault("收尾证据核验", {}).update(submitted)


def resolved_wrap_findings(state, root, work):
    results = {}
    materials = wrap_materials(state, root, work)
    for criterion, item in work["各项达标"].items():
        if item["结论"] == "尚未核实":
            results[criterion] = item
            continue
        material = materials[criterion]
        audit = work.get("收尾证据核验", {}).get(criterion, {})
        issues = [f"{kind}：{entry['缺项']}" for kind, entry in material["证据"].items() if "缺项" in entry]
        if audit.get("摘要") == material["摘要"]:
            issues.extend(finding["说明"] for finding in audit["用途核对"].values() if finding["结论"] != "支持")
            issues.extend(part["说明"] for part in audit["逐项覆盖"] if not part["证据用途"])
            for part in audit["逐项覆盖"]:
                if "原文附件" in part:
                    try:
                        _, digest = read_question_attachment(root, part["原文附件"])
                        require(digest == part.get("原文附件摘要"), "原题附件已变化，须重新核对引文")
                    except (ValueError, OSError) as error:
                        issues.append(str(error))
        elif not issues:
            issues.append("候选证据尚未逐项核对原定标准及实际作答。")
        if issues:
            explanation = " ".join(
                issue if issue.endswith(("。", "！", "？", ".", "!", "?")) else f"{issue}。"
                for issue in dict.fromkeys(issues)
            )
            results[criterion] = {"结论": "尚未核实", "依据": explanation, "证据": None}
        else:
            observations = dict.fromkeys(part["说明"] for part in audit["逐项覆盖"])
            results[criterion] = {"结论": "达标", "依据": " ".join(observations), "证据": item["证据"]}
    return results


def wrap_unit_status(state, root):
    review_needed = set(prior_reviews_needed(state, root))
    return [{
        "主题": topic["名称"],
        "编号": topic["编号"],
        "单元": [{
            "编号": unit["编号"], "小目标": unit["小目标"],
            "结论": ("已放弃" if unit_abandoned(state, unit["编号"]) else
                   "达标" if unit_done(state, unit["编号"]) and unit["编号"] not in review_needed else "尚未核实"),
        } for unit in topic["单元"]],
    } for topic in route_topics(state)]


def wrap_report(state, findings, themes):
    goal = confirmed_goal(state)
    required = [unit for theme in themes for unit in theme["单元"] if unit["结论"] != "已放弃"]
    pending = [unit for unit in required if unit["结论"] != "达标"]

    def line(text):
        return escape(" ".join(text.split()), quote=False)

    def theme_result(stage, topic_id, field):
        key = json.dumps([stage, topic_id], ensure_ascii=False)
        return state["阶段记录"].get(key, {}).get("交接", {}).get(field)

    lines = ["# 学习路线收尾", "", "## 原定学习目标与验收标准", ""]
    lines.extend(f"- {field}：{line(goal[field])}" for field in GOAL_FIELDS if field != "验收依据")
    lines += ["", "原定验收标准", ""]
    lines.extend(f"{i}. {line(criterion)}" for i, criterion in enumerate(goal["验收依据"], 1))
    lines += ["", "## 当前进度与成果", "", f"- 必学单元验收达标 {len(required) - len(pending)}/{len(required)}。"]
    for theme in themes:
        units = theme["单元"]
        waived = [unit for unit in units if unit["结论"] == "已放弃"]
        passed = sum(unit["结论"] == "达标" for unit in units)
        tasks = [f"{label} {line(ref)}" for label, ref in (
            ("综合题", theme_result("5", theme["编号"], "综合题")),
            ("复述", theme_result("7", theme["编号"], "完整复述")),
        ) if text_value(ref)]
        results = f"已记录{'、'.join(tasks)}。" if tasks else ""
        lines.append(f"- {line(theme['主题'])}：{passed}/{len(units) - len(waived)} 个必学单元达标。{results}")
        lines.extend(f"  - 经学习者确认移出必学范围：{line(unit['小目标'])}" for unit in waived)
    lines.extend(f"- 尚未核实的单元：{line(unit['小目标'])}" for unit in pending)
    if blocked_sources(state):
        lines.append("- 尚有资料依据需要补齐。")
    lines += ["", "## 各项达标情况及依据", ""]
    for i, criterion in enumerate(goal["验收依据"], 1):
        item = findings[criterion]
        references = item["证据"] or {}
        anchors = []
        for kind in ("讲清", "变化", "业务"):
            if kind in references:
                reference = references[kind]
                anchors.append(f"{kind} {line(reference if isinstance(reference, str) else reference['分项'])}")
        lines.append(f"{i}. **{item['结论']}**。{line(item['依据'])}" + (f"（{'、'.join(anchors)}）" if anchors else ""))
    if state.get("质量版本"):
        lines.extend(quality.report(state))
    return "\n".join(lines) + "\n"


def wrap_display(state, root, operation):
    from 题包隔离 import artifact_display_message, matching_visible_message, legacy_artifact_message

    require(state["阶段"] == 8, "路线收尾展示仅用于第八阶段")
    work = state["阶段记录"].setdefault(checkpoint_key(state), {}).setdefault("交接", {})
    findings = resolved_wrap_findings(state, root, work)
    content = wrap_report(state, findings, wrap_unit_status(state, root))
    data = content.encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    folder = artifact_directory(state, root)
    path = folder / WRAP_FILENAME
    require(path.resolve().parent == folder and not path.is_symlink() and folder.is_dir(), "收尾文件须位于本对话产物目录")
    prepared = work.get("收尾展示准备", {})
    if operation == "准备展示路线收尾":
        if not path.is_file() or path.read_bytes() != data:
            write_artifact(path, data)
        if prepared.get("摘要") != digest:
            prepared = {"摘要": digest, "标记": uuid4().hex}
            work["收尾展示准备"] = prepared
            work.pop("收尾展示凭证", None)
    else:
        require(prepared.get("摘要") == digest and text_value(prepared.get("标记"))
                and path.is_file() and path.read_bytes() == data, "收尾结果已变化，请重新准备展示")
    message = artifact_display_message(path, content, prepared["标记"], "下载学习路线收尾", "学习路线收尾展示")
    if operation == "准备展示路线收尾":
        return {"收尾路径": str(path), "展示消息": message, "轮末提示": WRAP_CONTINUE_PROMPT}
    message_id = matching_visible_message(state["对话标识"], message, sys.modules[__name__], footer=WRAP_CONTINUE_PROMPT,
        legacy=legacy_artifact_message(message, path, "学习路线收尾展示", prepared["标记"]))
    require(message_id, "原学习对话中未找到已发出的完整收尾消息")
    work["收尾展示凭证"] = {**prepared, "消息编号": message_id}
    return {"收尾已核验": True, "收尾路径": str(path)}


def check_wrap_up(state, root, work, themes=None, findings=None):
    require(not blocked_sources(state), "路线仍有待补依据")
    if themes is None:
        themes = wrap_unit_status(state, root)
    require(all(unit["结论"] in ("达标", "已放弃") for topic in themes for unit in topic["单元"]),
            "路线还有尚未核实的必学单元")
    if findings is None:
        findings = resolved_wrap_findings(state, root, work)
    require(all(item["结论"] == "达标" for item in findings.values()), "路线还有尚未核实的原定验收标准")
    if state.get("质量版本"):
        quality.final_check(state, artifact_directory(state, root))
        for topic in route_topics(state):
            if topic_scope(state, topic)["单元"]:
                check_sheet(dict(state, 当前主题=topic["编号"]), root, quality.hand(state, "6", topic["编号"]))
    content = wrap_report(state, findings, themes).encode("utf-8")
    path = artifact(state, root, WRAP_FILENAME)
    require(path.read_bytes() == content and not path.is_symlink(), "收尾文件未对应最新达标情况，请重新准备展示")
    digest = hashlib.sha256(content).hexdigest()
    prepared = work.get("收尾展示准备", {})
    receipt = work.get("收尾展示凭证", {})
    require(receipt.get("摘要") == prepared.get("摘要") == digest and text_value(prepared.get("标记"))
            and receipt.get("标记") == prepared["标记"] and display_message_id(receipt.get("消息编号")),
            "请在原学习对话完整展示收尾结果并核验")


def check_sources(state):
    require(not any(item["阶段"] == state["阶段"] and item["主题"] == state["当前主题"]
                    for item in blocked_sources(state).values()), "当前阶段仍缺可靠依据")


def check_topic_stage(state, root, work):
    if state["阶段"] == 5:
        check_topic(state, work)
    elif state["阶段"] == 6:
        check_sheet(state, root, work)
    else:
        check_retell(state, root, work)


def advance(state, root):
    stage = state["阶段"]
    require(not state.get("范围草案"), "请先处理待确认的学习范围")
    checkpoint = current_checkpoint(state)
    work = checkpoint.get("交接", {})
    require(not checkpoint.get("待答"), "当前仍在等待学习者作答")
    if stage == 4:
        require(all(unit_done(state, unit["编号"]) for unit in active_topic(state)["单元"]), "当前主题还有未达标或挂起的单元")
        require(not prior_reviews_needed(state, root), "既有单元的验收证据尚待复核")
    check_sources(state)
    next_stage = stage + 1
    if stage in (1, 3):
        prepared = checkpoint.get("确认展示", {})
        receipt = checkpoint.get("确认凭证", {})
        require(checkpoint.get("确认") and all(display_message_id(receipt.get(field))
                for field in ("展示消息编号", "答复消息编号")), "当前阶段须核验完整展示及学习者明确确认")
        require(receipt["标记"] == prepared.get("标记") and receipt["摘要"] == preview_digest(state, root, work),
                "请展示最新内容并重新确认")
    if stage == 2:
        check_baseline(root, state, work)
    if stage in (5, 6, 7):
        check_topic_stage(state, root, work)
    if stage == 7 or (stage == 4 and not active_topic(state)["单元"]):
        topics = route_topics(state)
        next_index = next(i for i, topic in enumerate(topics) if topic["编号"] == state["当前主题"]) + 1
        next_stage = 4 if next_index < len(topics) else 8
    if stage == 8:
        check_wrap_up(state, root, work)
        if state.get("质量版本"):
            state["已验阶段"].append(8)
        state["路线完成"] = True
        return
    require_stage(next_stage)
    if state.get("质量版本"):
        if stage == 6:
            quality.publish_notes(state, artifact_directory(state, root), write_artifact)
        if stage not in state.setdefault("已验阶段", []):
            state["已验阶段"].append(stage)
    if stage == 3:
        state["掌握状态"] = dict.fromkeys(work["学习阶梯"]["已掌握"], "已掌握")
    state["阶段"] = next_stage
    if next_stage == 4:
        state["当前主题"] = route_topics(state)[0 if stage == 3 else next_index]["编号"]
        study_next_unit(state)
    elif next_stage == 8:
        state["当前主题"] = None


def status(state, root, *, include_answers=False):
    result = dict(state)
    if not include_answers:
        result.pop("作答")
        result.pop("作答分项", None)
    if state.get("质量版本") and state["阶段"] > 1:
        result["已确认知识地图"] = quality.confirmed_scope(state)
    result["当前阶段"] = stage_info(state["阶段"])
    result["当前位置"] = current_checkpoint(state)
    if state.get("范围草案"):
        draft = state["范围草案"]
        result["范围展示消息"] = draft["展示消息"].removesuffix(
            f"\n\n<!-- 学习范围展示:{draft['标记']} -->")
    if state["阶段"] in (1, 3):
        prepared = result["当前位置"].get("确认展示")
        work = result["当前位置"].get("交接", {})
        if prepared:
            try:
                if prepared["摘要"] == preview_digest(state, root, work):
                    result["展示消息"] = confirmation_message(state, root, work, prepared)
            except (ValueError, OSError, KeyError, TypeError):
                pass
    if state["阶段"] in (2, 3, 4, 5, 6, 7):
        result["已确认目标"] = confirmed_goal(state)
    if state["阶段"] == 3:
        result["起点小测结论"] = baseline_findings(state)
    if state["阶段"] == 2:
        checkpoint = result["当前位置"]
        work = checkpoint.get("交接", {})
        position = baseline_position(state, work)
        if work.get("清单已展示") is True and text_value(work.get("题包编号")):
            try:
                checked_baseline_pack(root, state, work)
            except (ValueError, OSError, KeyError, TypeError) as error:
                position = {"步骤": "核对隔离题包", "待核对": str(error)}
        if position["步骤"] == "展示或交接小测结论":
            if checkpoint.get("待答") or work.get("在问题目"):
                position = {"步骤": "核对待答题", "待核对": "须完成并清空当前待答题"}
            elif any(item["阶段"] == 2 for item in blocked_sources(state).values()):
                position = {"步骤": "核对小测依据", "待核对": "当前阶段仍缺可靠依据"}
            else:
                result["起点小测结论"] = baseline_findings(state, work)
        result["起点小测位置"] = position
    if state["阶段"] == 4:
        result["挂起单元"] = suspended_units(state)
        prior_reviews = prior_reviews_needed(state, root)
        result["既有单元待复核"] = prior_reviews
        pending_ids = set(prior_reviews)
        result["当前主题单元已达标"] = all(
            unit_done(state, unit["编号"]) and unit["编号"] not in pending_ids
            for unit in active_topic(state)["单元"]
        )
        if state["当前单元"] is not None:
            topic, unit = route_unit(state, state["当前单元"])
            result["单元所属主题"] = topic["编号"]
            result["当前单元详情"] = unit
            progress = state["单元进度"].get(unit["编号"], {})
            objections = disputed_criteria(progress)
            result["当前验收异议"] = objections
            if objections or "复判起始版本" in progress:
                result["当前位置"] = dict(result["当前位置"])
                if result["当前位置"].get("待答"):
                    next_step = "先处理当前待答，再继续验收"
                elif objections:
                    next_step = "核对异议涉及的原题和作答。审阅有误时复判原证据，确有缺口时只补不足部分"
                elif not progress.get("证据核验"):
                    next_step = "复判已开启，沿用原证据重新初审"
                elif not progress.get("反证核验"):
                    next_step = "重新读取反证材料并逐项反查"
                else:
                    next_step = "复判两轮通过，核对完成条件并提交单元完成"
                result["当前位置"]["下一步"] = next_step
    stage = state["阶段"]
    if stage in (5, 6, 7):
        name = {5: "主题检验", 6: "速查表", 7: "复述"}[stage]
        topic = active_topic(state)
        checkpoint = result["当前位置"]
        work = checkpoint.get("交接", {})
        inputs = {"主题": topic}
        if stage == 7:
            inputs["速查表"] = topic_stage_work(state, 6).get("速查表")
        inputs["单元学习记录"] = {u["编号"]: state["单元进度"][u["编号"]] for u in topic["单元"]}
        if stage == 5:
            inputs["起点缺口来源"] = topic_baseline(state, topic)
            inputs["提示后考点"] = topic_hinted(state, topic["编号"])
        else:
            inputs["主题检验"] = topic_stage_work(state, 5)
        result[name + "输入"] = inputs
        if stage != 6:
            points = topic_review_points(state, topic) if stage == 5 else set(topic["须掌握"])
            result["暂停复核"] = paused_reviews(state, work, points)
        try:
            require(not checkpoint.get("待答"), "当前仍在等待学习者作答")
            check_sources(state)
            check_topic_stage(state, root, work)
        except (ValueError, KeyError, TypeError, OSError) as error:
            if isinstance(error, OSError) and stage != 6:
                raise
            result[name + "验收"] = {"已达标": False, "待处理": str(error)}
        else:
            result[name + "验收"] = {"已达标": True}
    if state["阶段"] == 8:
        themes = wrap_unit_status(state, root)
        result["收尾输入"] = {"原定目标": confirmed_goal(state), "主题单元验收": themes}
        try:
            work = result["当前位置"].get("交接", {})
            findings = resolved_wrap_findings(state, root, work)
            result["收尾逐项结果"] = findings
            require(not state["路线完成"] or "收尾证据核验" in work, "这是已完结的历史路线，收尾证据未按当前规则核验")
            require(not result["当前位置"].get("待答"), "当前仍在等待学习者作答")
            check_wrap_up(state, root, work, themes, findings)
        except (ValueError, OSError, KeyError, TypeError) as error:
            result["收尾验收"] = {"已达标": False, "待处理": str(error)}
        else:
            result["收尾验收"] = {"已达标": True}
    folder = artifact_directory(state, root)
    result["产物目录"] = str(folder) if folder is not None else None
    return result


def conversation_token(explicit_id):
    if explicit_id is None:
        legacy_id = os.environ.get("CODEX_THREAD_ID")
        require(text_value(legacy_id), "缺少稳定的学习对话标识，请传入 --对话标识")
        explicit_id = legacy_id
    require(text_value(explicit_id), "--对话标识须为非空文本")
    try:
        value = UUID(explicit_id)
        # 文本标识历史上使用 UUIDv5，显式传入的 v5 单独分区，保留其他宿主 UUID 路径。
        return ("uuid-" if value.version == 5 else "") + str(value)
    except ValueError:
        return str(uuid5(NAMESPACE_URL, f"personal-learning-controller:{explicit_id}"))


def state_path(root, thread):
    return root / "learning_artifacts" / ".状态" / f".state_{thread}.json"


WRAP_OPS = ("准备展示路线收尾", "核验路线收尾展示")
OPERATIONS = ("读取", "记录", "推进", *WRAP_OPS)
VIEWS = ("含作答", "反证材料", "综合题材料", "收尾核验材料")


def main(argv=None, payload=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("操作", choices=OPERATIONS)
    parser.add_argument("--工作区", type=Path, default=Path.cwd())
    parser.add_argument("--对话标识", help="学习对话的固定标识，其他宿主可传入带命名空间的会话标识")
    parser.add_argument("--输入", default="-", help="UTF-8 JSON 文件路径。默认从标准输入读取")
    parser.add_argument("--含作答", action="store_true")
    parser.add_argument("--反证材料", action="store_true", help="只读返回原题和实际证据，不包含初审结论")
    parser.add_argument("--综合题材料", action="store_true", help="只读返回综合题原题和实际作答，不包含作答表现或核验结论")
    parser.add_argument("--收尾核验材料", action="store_true", help="按原定标准只读返回收尾候选证据，不包含初步结论")
    args = vars(parser.parse_args(argv))
    if argv is not None:
        args["数据"] = payload
    return dispatch(args["工作区"].resolve(strict=True), conversation_token(args["对话标识"]), args)


def dispatch(root, thread, args):
    path = state_path(root, thread)
    operation = args["操作"]
    if operation == "读取":
        require(sum(bool(args.get(view)) for view in VIEWS) <= 1, "各类读取视图须分别调用")
        state = read_state(path, thread)
        if args.get("反证材料", False):
            return counter_review_material(state, root)
        if args.get("综合题材料", False):
            return integrated_review_material(state)
        if args.get("收尾核验材料", False):
            require(state["阶段"] == 8, "收尾核验材料仅用于第八阶段")
            work = current_checkpoint(state).get("交接", {})
            return {"版本": state["版本"], "对话标识": thread, "目标": confirmed_goal(state),
                    "逐项材料": wrap_materials(state, root, work)}
        return status(state, root, include_answers=args.get("含作答", False))
    require(not any(args.get(view) for view in VIEWS), "专用材料视图只在读取状态时使用")
    payload = args.get("数据")
    if "数据" not in args:
        source = args["输入"]
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") if source == "-" else Path(source).read_text(encoding="utf-8-sig"))
    require(isinstance(payload, dict), "输入须为 JSON 对象")
    if not path.is_file() and not path.with_suffix(".sqlite3").exists():
        require_stage(1)
    with state_lock(path):
        state = read_state(path, thread)
        require(type(payload.get("版本")) is int and payload["版本"] == state["版本"], "状态已更新或缺少版本，请重新读取")
        require(not state["路线完成"], "路线已完成，可回看已保存的学习产物")
        require_stage(state["阶段"])
        if "接答核对" in args:
            unit, question = args["接答核对"]
            require(state["阶段"] == 4 and text_value(unit) and unit == state["当前单元"]
                    and text_value(question) and question == current_checkpoint(state).get("待答")
                    and not state.get("范围草案"), "单元或原题不匹配，请重新读取")
            require(payload["作答"][0]["编号"] not in state["作答"], "该编号已保存，请重新读取")
        extra = {}
        publication = None
        if operation == "记录":
            publication = record(state, root, payload)
        elif operation in WRAP_OPS:
            require(set(payload) == {"版本"}, "收尾展示操作只接收当前版本")
            extra = wrap_display(state, root, operation)
        else:
            require(set(payload) == {"版本"}, "推进只接收当前版本")
            advance(state, root)
        state["版本"] += 1
        with publish_ladder(*publication) if publication else nullcontext():
            result = status(state, root)
            result.update(extra)
            save_state(path, state)
    return result


if __name__ == "__main__":
    try:
        result = main()
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
        print(json.dumps({"错误": str(error)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
