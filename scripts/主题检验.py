"""个人学习助手 · 主题检验。"""

import 教学质量 as quality
import json
import re
import unicodedata
from 学习基础 import (
    PERFORMANCE, TOPIC_INTEGRATED, TOPIC_VARIATIONS, TOPIC_KINDS, REVIEW_FAILURE_LIMIT,
    require, content_digest, text_value, text_list, checkpoint_key, current_checkpoint,
    previous_handoff, confirmed_goal, exact_fields, unit_abandoned,
)
from 证据核验 import (
    answer, proof, historical_question_texts,
)
from 起点小测 import (
    baseline_response_ids, baseline_evidence, baseline_unmeasured,
)
from 单元进度 import (
    active_topic,
)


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
