"""仅从宿主提供的可见消息导出或 Codex 原始会话读取确认依据。"""
import json
import os
from pathlib import Path


def default_thread():
    return os.environ.get("CODEX_THREAD_ID")


def visible_messages(thread, gate):
    export = os.environ.get("PERSONAL_LEARNING_VISIBLE_TRANSCRIPT")
    if export:
        transcript = json.loads(Path(export).read_text(encoding="utf-8-sig"))
        supplied = transcript.get("对话标识")
        # 导出可携带规范化后的进度标识。显式 v5 的导出必须保留 uuid- 前缀。
        gate.require(gate.text_value(supplied) and (supplied == thread or
                (not thread.startswith("uuid-") and gate.conversation_token(supplied) == thread)),
                "宿主可见消息记录与原学习对话不符")
        for item in transcript["可见消息"]:
            if item.get("角色") in ("assistant", "user"):
                yield item.get("编号"), item["角色"], item.get("正文")
        return

    yield from codex_messages(thread, gate)


def codex_messages(thread, gate):
    host = default_thread()
    gate.require(host and gate.conversation_token(host) == thread and host == thread.removeprefix("uuid-"), "宿主须提供原学习对话的可见消息记录")
    thread = host
    home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
    logs = list((home / "sessions").rglob(f"rollout-*-{thread}.jsonl"))
    gate.require(len(logs) == 1, "未找到唯一的原学习对话记录")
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
