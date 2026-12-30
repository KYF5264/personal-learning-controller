"""个人学习助手 · 起点小测。"""

import re
import unicodedata
from 学习基础 import (
    GateError, require, text_value, text_list, indexed, previous_handoff, DIRECT_START,
    baseline_mode, exact_fields, checked_baseline_pack,
)
from 证据核验 import (
    answer,
)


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
        used = set()
        for kind in ("讲清", "变化"):
            ids = baseline_response_ids(evidence.get(kind), f"{key} {kind}掌握证据")
            require(used.isdisjoint(ids), f"讲清和变化须引用不同的作答：{key}")
            used.update(ids)
            if not gaps:
                checked = baseline_response_ids(follow_up.get(kind), f"{key} {kind}作答编号")
                require(set(ids) == set(checked), f"须以讲清和变化任务的核对结果为掌握证据：{key}")
            for response_id in ids:
                record = answer(state, response_id, stage=2, kinds=(kind, "首题") if initial["判断"] == "答对" else (kind,),
                                marks=follow_up_marks if gaps else ("独立完成",))
                require(record.get("考点") == key, f"作答能力不符：{response_id}")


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
