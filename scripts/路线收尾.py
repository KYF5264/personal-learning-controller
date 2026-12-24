"""个人学习助手 · 路线收尾。"""

import 教学质量 as quality
import hashlib
from html import escape
import json
import re
from uuid import uuid4
import 学习基础 as core
from 学习基础 import (
    GOAL_FIELDS, PERFORMANCE, WRAP_FILENAME, WRAP_CONTINUE_PROMPT, INDEPENDENT_REQUIREMENT,
    require, content_digest, text_value, display_message_id, text_list, checkpoint_key,
    confirmed_goal, artifact_directory, artifact, exact_fields, route_topics, unit_abandoned,
)
from 目标与阶梯 import (
    write_artifact,
)
from 证据核验 import (
    evidence_answer, selected_evidence, evidence_question, contains_recorded_text,
    validate_question_reference,
)
from 单元进度 import (
    topic_scope, unit_done, prior_reviews_needed, blocked_sources,
)
from 速查与复述 import (
    check_sheet,
)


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
    message_id = matching_visible_message(state["对话标识"], message, core, footer=WRAP_CONTINUE_PROMPT,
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
