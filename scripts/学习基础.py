"""个人学习助手 · 学习基础。"""

import hashlib
import json
import re
from uuid import NAMESPACE_URL
from uuid import UUID
from uuid import uuid5
from 宿主消息 import default_thread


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


def withdrawn(text):
    return re.search(r"撤回|撤销|收回|作废|算了|反悔|先别|先停|暂停|暂缓|先等等|先不开始|"
                     r"忽略.{0,12}(?:确认|同意)|(?:上一|前一|旧)(?:个|份)?版本|上一版|"
                     r"\b(?:withdraw|retract|never mind|previous version|hold on)\b", text, re.I)


def checked_baseline_pack(root, state, work):
    try:
        from 题包隔离 import active_pack
    except ImportError as error:
        raise GateError("缺少题包隔离工具") from error
    return active_pack(root, state, work, confirmed_goal(state))


def route_topics(state):
    ladder = previous_handoff(state, 3)["学习阶梯"]
    return [topic for level in ladder["层级"] for topic in level["主题"]]


def route_unit(state, unit_id):
    return next((topic, unit) for topic in route_topics(state) for unit in topic["单元"] if unit["编号"] == unit_id)


def unit_abandoned(state, unit_id):
    return bool(state["单元进度"].get(unit_id, {}).get("已放弃"))


def conversation_token(explicit_id):
    if explicit_id is None:
        legacy_id = default_thread()
        require(text_value(legacy_id), "缺少稳定的学习对话标识，请传入 --对话标识")
        explicit_id = legacy_id
    require(text_value(explicit_id), "--对话标识须为非空文本")
    if re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", explicit_id):
        value = UUID(explicit_id)
        # 文本标识历史上使用 UUIDv5，显式传入的 v5 单独分区，保留其他宿主 UUID 路径。
        return ("uuid-" if value.version == 5 else "") + str(value)
    return str(uuid5(NAMESPACE_URL, f"personal-learning-controller:{explicit_id}"))
