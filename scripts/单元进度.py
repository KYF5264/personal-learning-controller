"""个人学习助手 · 单元进度。"""

import 教学质量 as quality
import hashlib
import re
import unicodedata
from 学习基础 import (
    PERFORMANCE, require, text_value, text_list, previous_handoff, artifact, exact_fields,
    withdrawn, route_topics, route_unit, unit_abandoned,
)
from 证据核验 import (
    answer, proof, unit_coverage, unit_review_digest, evidence_material_digest,
    historical_lookup, validate_counter_review, counter_review_passed,
)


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
