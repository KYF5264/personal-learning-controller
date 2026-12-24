"""个人学习助手 · 学习记录。"""

import 教学质量 as quality
from html import escape
import re
import unicodedata
from uuid import uuid4
import 学习基础 as core
from 学习基础 import (
    GOAL_FIELDS, PERFORMANCE, SHEET_FILE_FIELDS, SHEET_DISPLAY_FIELDS, WRAP_TOOL_FIELDS,
    HANDOFF_UPSERT_FIELDS, GateError, require, text_value, text_list, checkpoint_key,
    current_checkpoint, previous_handoff, confirmed_goal, DIRECT_START, baseline_mode,
    exact_fields, check_goal, checked_baseline_pack, route_topics, route_unit, unit_abandoned,
)
from 目标与阶梯 import (
    ladder_preview, prepare_confirmation, explicit_confirmation, register_confirmation,
)
from 证据核验 import (
    answer, record_fragments, reopen_unit_review,
)
from 起点小测 import (
    baseline_abilities, record_baseline_disposition, keep_pending_baseline_ticket,
)
from 单元进度 import (
    active_topic, topic_scope, prior_reviews_needed, blocked_sources, study_next_unit,
    record_sources, record_unit, record_unit_abandonment,
)
from 主题检验 import (
    record_review_resume, record_topic_question, record_integrated_review,
)
from 速查与复述 import (
    record_retell_turn, record_retell_review, record_retell_task_review,
)
from 路线收尾 import (
    validate_wrap_findings, record_wrap_review,
)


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
    receipt = visible_confirmation(state["对话标识"], shown, reply, core)
    if not receipt and draft["展示消息"] == legacy:
        receipt = visible_confirmation(state["对话标识"], legacy, reply, core)
    require(receipt, "须在原学习对话完整展示调整后的范围并取得其后的确认")
    stage = state["阶段"]
    checkpoint = state["阶段记录"].setdefault(checkpoint_key(state), {})
    work = checkpoint.setdefault("交接", {})
    if stage == 2 and work.get("题包编号"):
        old_pack = checked_baseline_pack(root, state, work)
        import 状态与阶段门禁 as gate
        saved = save_pack(root, state, work, plan["目标"], {"版本": state["版本"], "题组": old_pack["题组"]},
                          gate)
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
