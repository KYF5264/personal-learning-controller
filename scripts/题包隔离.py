"""隔离起点小测题包，并保存、锁定和回看主题速查表。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from uuid import uuid4


QUESTION_KINDS = ("首题", "等价题", "讲清", "变化")
PUBLIC_FIELDS = ("题面", "作答材料", "提交要求", "模拟")
REVIEW_FIELDS = ("参考答案", "合理不同解法", "判断依据", "可识别缺口", "出处")
SHEET_CONTINUE_PROMPT = "看完速查表后，回复「继续」进入费曼复述。"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(contents):
    data = json.dumps(contents, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def pack_path(root, thread, pack_id):
    require(isinstance(pack_id, str) and re.fullmatch(r"[0-9a-f]{64}", pack_id), "题包编号无效")
    return root / "learning_artifacts" / ".状态" / "起点题包" / f"{thread}_{pack_id}.json"


def read_pack(root, state, pack_id):
    path = pack_path(root, state["对话标识"], pack_id)
    try:
        pack = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError("当前对话缺少已保存的题包") from None
    require(fingerprint(pack) == pack_id, "题包已变更或损坏，须重新核对")
    require(pack["对话标识"] == state["对话标识"], "题包的对话标识不匹配")
    return pack


def active_pack(root, state, work, goal):
    pack = read_pack(root, state, work.get("题包编号"))
    require(pack["目标"] == goal, "题包与已确认的目标不匹配")
    require(pack["能力清单"] == work.get("能力清单"), "题包与当前能力清单不匹配")
    return pack


def validate_questions(groups, abilities, gate):
    require(isinstance(groups, dict) and set(groups) == set(abilities), "题组须覆盖能力清单的每一项")
    for key, questions in groups.items():
        require(isinstance(questions, dict) and "首题" in questions and set(questions) <= set(QUESTION_KINDS),
                f"{key} 须准备首题，可按需追加等价题、讲清和变化任务")
        public_prompts = set()
        for kind, question in questions.items():
            label = f"{key} 的{kind}"
            require(isinstance(question, dict) and set(question) == set(PUBLIC_FIELDS + REVIEW_FIELDS),
                    f"{label}的题面、判题或出处字段不完整")
            for field in ("题面", "提交要求", "参考答案"):
                require(gate.text_value(question[field]), f"{label}缺少{field}")
            for field in ("作答材料", "合理不同解法", "判断依据", "可识别缺口", "出处"):
                gate.text_list(question[field], f"{label}的{field}", allow_empty=field in ("作答材料", "合理不同解法"))
            require(type(question["模拟"]) is bool, f"{label}须明确标记是否模拟")
            prompt_id = fingerprint([question["题面"], question["作答材料"]])
            require(prompt_id not in public_prompts, f"{label}重复使用同一题面和材料")
            public_prompts.add(prompt_id)


def save_pack(root, state, work, goal, payload, gate):
    require(isinstance(payload, dict) and set(payload) <= {"版本", "题组", "沿用题包"}, "题包入参无效")
    require(type(payload.get("版本")) is int and payload["版本"] == state["版本"], "状态已更新或缺少版本，请重新读取")
    abilities = gate.baseline_abilities(work)
    require(all(gate.text_value(item.get("能力")) and gate.text_value(item.get("与目标的关系"))
                for item in abilities.values()), "能力清单须说明各项能力及其作用与目标的关系")
    updates = payload.get("题组")
    require(isinstance(updates, dict) and set(updates) <= set(abilities), "题组须按能力编号提供")
    groups = {}
    if "沿用题包" in payload:
        require(payload["沿用题包"] == work.get("题包编号"), "更正须沿用当前登记的题包")
        source = read_pack(root, state, payload["沿用题包"])
        require(source["目标"] == goal, "沿用的题包与已确认的目标不匹配")
        groups = {key: group for key, group in source["题组"].items() if key in abilities}
    for key, updates_for_key in updates.items():
        require(isinstance(updates_for_key, dict), f"{key} 的题组须为对象")
        groups[key] = {**groups.get(key, {}), **updates_for_key}
    validate_questions(groups, abilities, gate)
    pack = {
        "对话标识": state["对话标识"],
        "目标": goal,
        "能力清单": work["能力清单"],
        "题组": groups,
    }
    pack_id = fingerprint(pack)
    path = pack_path(root, state["对话标识"], pack_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    gate.save_state(path, pack)
    return {"版本": state["版本"], "题包编号": pack_id, "能力数": len(abilities)}


def current_question(root, state, work, goal, gate):
    require(work.get("清单已展示") is True, "须先展示能力清单")
    pack = active_pack(root, state, work, goal)
    position = gate.baseline_position(state, work)
    kind = position.get("题型")
    require(kind in QUESTION_KINDS, "当前位置无需提取题目，请按小测位置核对证据或展示结论")
    ability = position["能力编号"]
    ticket = {"题包编号": work["题包编号"], "能力编号": ability, "题型": kind}
    pending = work.get("在问题目") or {}
    pending_version = pending.get("提取版本")
    if all(pending.get(key) == value for key, value in ticket.items()) and type(pending_version) is int:
        require(0 <= pending_version < state["版本"], "已登记题目的版本无效")
        ticket["提取版本"] = pending_version
    else:
        checkpoint = state["阶段记录"].get(gate.checkpoint_key(state), {})
        require(not checkpoint.get("待答"), "仍有待答问题，须先核对或更正当前待答")
        ticket["提取版本"] = state["版本"]
    return ticket, pack["题组"][ability].get(kind)


def read_input(source):
    raw = sys.stdin.buffer.read().decode("utf-8-sig") if source == "-" else Path(source).read_text(encoding="utf-8-sig")
    return json.loads(raw)


def sheet_topic(state, topic_id, gate, *, reading=False):
    if reading:
        require(state["阶段"] >= 4, "尚无可回看的主题速查表")
    else:
        require(state["阶段"] >= 6, "尚未进入主题速查表阶段")
    topic_id = topic_id or state["当前主题"]
    require(topic_id, "回看或更正须指定主题编号")
    topic = next((item for item in gate.route_topics(state) if item["编号"] == topic_id), None)
    require(topic, "主题编号不在已确认的学习阶梯中")
    return topic


def sheet_filename(topic, records):
    def clean(part):
        return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", part).strip(" .")[:56].rstrip(" .")

    name = clean(topic["名称"]) or clean(topic["编号"]) or "主题"
    occupied = {
        os.path.normcase(item.get("交接", {}).get("速查表") or "")
        for key, item in records.items()
        if json.loads(key)[0] == "6" and json.loads(key)[1] != topic["编号"]
    }
    filename = f"02_主题速查表_{name}.md"
    if os.path.normcase(filename) in occupied:
        suffix = hashlib.sha256(topic["编号"].encode("utf-8")).hexdigest()[:10]
        filename = f"02_主题速查表_{name}_{suffix}.md"
    require(os.path.normcase(filename) not in occupied, "速查表文件名已属于另一主题")
    return filename


def replace_locked_sheet(path, data, *, replacing):
    temporary = None
    old_mode = path.stat().st_mode if replacing else None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        temporary.chmod(temporary.stat().st_mode & ~0o222)
        if replacing and os.name == "nt":
            # Windows 需要先解除旧目标的只读属性才能原子替换。
            path.chmod(old_mode | stat.S_IWRITE)
        try:
            os.replace(temporary, path)
        except OSError:
            if replacing and os.name == "nt":
                path.chmod(old_mode)
            raise
    finally:
        if temporary and temporary.exists():
            temporary.chmod(temporary.stat().st_mode | stat.S_IWRITE)
            temporary.unlink()


def sheet_result(state, topic, path, work, gate, *, include_body=False):
    data = path.read_bytes()
    result = {
        "版本": state["版本"], "主题编号": topic["编号"], "文件名": path.name, "路径": str(path),
        "只读": gate.sheet_readonly(path), "摘要": hashlib.sha256(data).hexdigest(),
        "已登记摘要": work.get("速查表摘要"),
    }
    if include_body:
        result["正文"] = data.decode("utf-8")
    return result


def artifact_display_message(path, content, marker, label, tag):
    separator = "\n" if content.endswith("\n") else "\n\n"
    return content + separator + f"[{label}](<{path.as_posix()}>)"


def legacy_artifact_message(message, path, tag, marker):
    # 仅用于核对旧版已发送的消息。
    return message + f"\n\n完整路径：{path}\n\n<!-- {tag}:{marker} -->"


def sheet_display_message(path, content, marker):
    return artifact_display_message(path, content, marker, "下载速查表", "速查表展示")


def visible_messages(thread, gate):
    export = os.environ.get("PERSONAL_LEARNING_VISIBLE_TRANSCRIPT")
    if export:
        transcript = json.loads(Path(export).read_text(encoding="utf-8-sig"))
        supplied = transcript.get("对话标识")
        # 导出可携带规范化后的进度标识。显式 v5 的导出必须保留 uuid- 前缀。
        require(gate.text_value(supplied) and (supplied == thread or
                (not thread.startswith("uuid-") and gate.conversation_token(supplied) == thread)),
                "宿主可见消息记录与原学习对话不符")
        for item in transcript["可见消息"]:
            if item.get("角色") in ("assistant", "user"):
                yield item.get("编号"), item["角色"], item.get("正文")
        return

    host = os.environ.get("CODEX_THREAD_ID")
    require(host and gate.conversation_token(host) == thread and host == thread.removeprefix("uuid-"), "宿主须提供原学习对话的可见消息记录")
    thread = host
    home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
    logs = list((home / "sessions").rglob(f"rollout-*-{thread}.jsonl"))
    require(len(logs) == 1, "未找到唯一的原学习对话记录")
    matches_thread = False
    with logs[0].open(encoding="utf-8") as log:
        for line in log:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            message = event.get("payload", {})
            if event.get("type") == "session_meta":
                matches_thread = message.get("id") == thread
            elif matches_thread and event.get("type") == "response_item" and message.get("type") == "message":
                if message.get("role") == "user":
                    body = "".join(part.get("text", "") for part in message.get("content", [])
                                   if part.get("type") == "input_text")
                    yield message.get("id"), "user", body
                elif (message.get("role") == "assistant" and message.get("status") == "completed"
                      and message.get("phase") in ("commentary", "final_answer")):
                    body = "".join(part.get("text", "") for part in message.get("content", [])
                                   if part.get("type") == "output_text")
                    yield message.get("id"), "assistant", body


def normalize_visible_body(body):
    return body.replace("\r\n", "\n").rstrip("\n")


def matching_visible_message(thread, expected, gate, *, footer=None, legacy=None):
    expected = normalize_visible_body(expected)
    allowed = {expected}
    if legacy is not None:
        allowed.add(normalize_visible_body(legacy))
    if footer is not None:
        allowed |= {body + "\n\n" + footer for body in allowed}
    return next((key for key, role, body in visible_messages(thread, gate)
                 if role == "assistant" and gate.display_message_id(key) and isinstance(body, str)
                 and normalize_visible_body(body) in allowed), None)


def visible_confirmation(thread, expected, reply, gate, *, legacy_goal_marker=None):
    expected = normalize_visible_body(expected)
    legacy = (expected + f"\n\n<!-- 学习目标展示:{legacy_goal_marker} -->"
              if legacy_goal_marker else None)
    reply = normalize_visible_body(reply).strip()
    shown = matched = None
    for key, role, body in visible_messages(thread, gate):
        if not gate.display_message_id(key) or not isinstance(body, str):
            shown = None
            continue
        body = normalize_visible_body(body)
        if role == "assistant":
            exact = body == expected or (legacy and (body == legacy or body.endswith("\n\n" + legacy)))
            shown = key if exact else None
            if exact:
                matched = None
        elif role == "user":
            matched = (shown, key) if shown and body.strip() == reply else None
    return matched


def sheet_display_operation(operation, payload, state, work, root, state_file, gate):
    require(state["阶段"] == 6, "展示登记仅用于当前主题的第六阶段")
    require(set(payload) == {"版本"}, "速查表展示操作只接收当前版本")
    path, content, digest = gate.verified_sheet(state, root, work)
    prepared = work.get("速查表展示准备")
    if operation == "准备展示速查表":
        if not prepared or prepared.get("摘要") != digest:
            prepared = {"摘要": digest, "标记": uuid4().hex}
            work["速查表展示准备"] = prepared
            state["版本"] += 1
            gate.save_state(state_file, state)
        return {"版本": state["版本"], "摘要": digest, "路径": str(path),
                "展示消息": sheet_display_message(path, content, prepared["标记"]), "轮末提示": SHEET_CONTINUE_PROMPT}

    require(prepared and prepared.get("摘要") == digest, "须先准备当前锁定版本的速查表展示")
    expected = sheet_display_message(path, content, prepared["标记"])
    message_id = matching_visible_message(state["对话标识"], expected, gate, footer=SHEET_CONTINUE_PROMPT,
        legacy=legacy_artifact_message(expected, path, "速查表展示", prepared["标记"]))
    require(message_id, "原学习对话中未找到已发出的完整速查表消息")
    receipt = {**prepared, "消息编号": message_id}
    if work.get("速查表展示凭证") != receipt:
        work["速查表展示凭证"] = receipt
        state["版本"] += 1
        gate.save_state(state_file, state)
    return {"版本": state["版本"], "摘要": digest, "消息编号": message_id, "展示已核验": True}


def sheet_operation(args, root, state_file, thread, gate):
    operation = args["操作"]
    reading = operation == "回看速查表"
    replacing = operation == "更正速查表"
    payload = None if reading else (args["数据"] if "数据" in args else read_input(args["输入"]))
    with gate.state_lock(state_file):
        state = gate.read_state(state_file, thread)
        topic = sheet_topic(state, args["主题编号"], gate, reading=reading)
        records = state["阶段记录"]
        key = json.dumps(["6", topic["编号"]], ensure_ascii=False)
        work = records.get(key, {}).get("交接", {})
        filename = work.get("速查表")
        if reading:
            require(filename, "该主题还没有已登记的速查表")
            target = gate.sheet_path(state, root, filename)
            require(target.is_file(), "缺少已登记的速查表文件")
            return sheet_result(state, topic, target, work, gate, include_body=True)

        require(isinstance(payload, dict), "速查表写入入参须为对象")
        require(type(payload.get("版本")) is int and payload["版本"] == state["版本"], "状态已更新，请重新读取")
        if operation in ("准备展示速查表", "核验速查表展示"):
            require(topic["编号"] == state["当前主题"], "只能登记当前主题的速查表展示")
            return sheet_display_operation(operation, payload, state, work, root, state_file, gate)

        fields = {"版本", "正文"} | ({"原摘要"} if replacing else set())
        require(set(payload) == fields, "速查表写入字段不完整")
        if replacing:
            require(filename, "该主题还没有可更正的速查表")
        else:
            require(state["阶段"] == 6 and topic["编号"] == state["当前主题"], "仅可在第六阶段保存当前主题速查表")
        content = payload["正文"]
        gate.validate_sheet_markdown(content)
        data = content.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        target = gate.sheet_path(state, root, filename or sheet_filename(topic, records))
        require(target.parent.is_dir(), "缺少原学习对话的产物目录")
        if replacing:
            require(target.is_file(), "缺少已登记的速查表文件")
            require(hashlib.sha256(target.read_bytes()).hexdigest() == payload["原摘要"], "原速查表已变化，请先回看再更正")
            replace_locked_sheet(target, data, replacing=True)
        elif filename:
            require(target.is_file() and gate.sheet_readonly(target)
                    and hashlib.sha256(target.read_bytes()).hexdigest() == digest == work.get("速查表摘要"),
                    "速查表已登记，如需更正请使用更正速查表")
            return sheet_result(state, topic, target, work, gate)
        elif target.exists():
            require(target.is_file() and gate.sheet_readonly(target) and target.read_bytes() == data,
                    "目标文件已存在且不匹配本次正文")
        else:
            replace_locked_sheet(target, data, replacing=False)
        require(gate.sheet_readonly(target), "速查表只读属性设置失败")
        work = records.setdefault(key, {}).setdefault("交接", {})
        work.update({"速查表": target.name, "速查表摘要": digest, "核对项": list(gate.SHEET_SECTIONS),
                     "自测题数": 5, "参考答案数": 5})
        for name in gate.SHEET_DISPLAY_FIELDS:
            work.pop(name, None)
        state["版本"] += 1
        gate.save_state(state_file, state)
        return sheet_result(state, topic, target, work, gate)


SHEET_OPS = ("保存速查表", "回看速查表", "更正速查表", "准备展示速查表", "核验速查表展示")
OPERATIONS = ("保存", "提取", "核对", *SHEET_OPS)


def main(argv=None, payload=None):
    import 状态与阶段门禁 as gate

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("操作", choices=OPERATIONS)
    parser.add_argument("--工作区", type=Path, default=Path.cwd())
    parser.add_argument("--对话标识", help="沿用总控调用的固定对话标识")
    parser.add_argument("--输入", default="-", help="默认从标准输入读取 UTF-8 JSON。速查表写入操作也接受文件路径")
    parser.add_argument("--作答编号", help="核对当前题目时对应的原始作答编号")
    parser.add_argument("--主题编号", help="速查表操作所用的阶梯主题编号。省略时使用当前主题")
    args = vars(parser.parse_args(argv))
    if argv is not None:
        args["数据"] = payload
    return dispatch(args["工作区"].resolve(strict=True), gate.conversation_token(args["对话标识"]), args)


def dispatch(root, thread, args):
    import 状态与阶段门禁 as gate
    path = gate.state_path(root, thread)
    operation = args["操作"]
    if operation in SHEET_OPS:
        return sheet_operation(args, root, path, thread, gate)
    state = gate.read_state(path, thread)
    require(state["阶段"] == 2, "仅在起点小测阶段使用题包")
    if operation == "保存":
        require(args["输入"] == "-", "保存题包须通过标准输入传入 UTF-8 JSON")
        payload = args["数据"] if "数据" in args else read_input("-")
        with gate.state_lock(path):
            state = gate.read_state(path, thread)
            require(state["阶段"] == 2, "仅在起点小测阶段保存题包")
            work = state["阶段记录"].get(gate.checkpoint_key(state), {}).get("交接", {})
            return save_pack(root, state, work, gate.confirmed_goal(state), payload, gate)

    work = state["阶段记录"].get(gate.checkpoint_key(state), {}).get("交接", {})
    ticket, question = current_question(root, state, work, gate.confirmed_goal(state), gate)
    if question is None:
        require(operation == "提取", "须先补充、登记当前题目再核对")
        return {"状态": "待补充题目", "版本": state["版本"], "题包编号": ticket["题包编号"],
                "能力编号": ticket["能力编号"], "题型": ticket["题型"]}
    fields = PUBLIC_FIELDS
    if operation == "核对":
        require(gate.text_value(args["作答编号"]), "核对须指定已登记的作答编号")
        require(work.get("在问题目") == ticket, "须先登记当前待答题")
        gate.quiz_response(state, args["作答编号"], ticket["能力编号"], ticket["题型"], after=ticket["提取版本"] + 1)
        fields = REVIEW_FIELDS
    return {"版本": state["版本"], "在问题目": ticket, **{field: question[field] for field in fields}}


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
        print(json.dumps({"错误": str(error)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
