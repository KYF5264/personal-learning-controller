"""个人学习助手 · 速查与复述。"""

import 教学质量 as quality
import hashlib
import json
import os
import re
import stat
import unicodedata
from 学习基础 import (
    PERFORMANCE, SHEET_SECTIONS, TOPIC_VARIATIONS, require, text_value, display_message_id,
    checkpoint_key, current_checkpoint, artifact_directory, exact_fields,
)
from 证据核验 import (
    answer, proof, evidence_answer, selected_evidence, evidence_question,
    contains_recorded_text,
)
from 单元进度 import (
    active_topic,
)
from 主题检验 import (
    paused_reviews, topic_question_for_answer,
)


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
