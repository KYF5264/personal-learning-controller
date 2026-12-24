"""个人学习助手 · 证据核验。"""

from functools import cache
import json
import re
from 学习基础 import (
    PERFORMANCE, INDEPENDENT_REQUIREMENT, require, content_digest, text_value,
    previous_handoff, confirmed_goal, exact_fields, checked_baseline_pack, route_unit,
)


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
