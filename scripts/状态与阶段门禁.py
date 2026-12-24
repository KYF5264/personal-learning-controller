"""个人学习助手的本地状态、阶段调度与兼容入口。"""

import argparse
import 教学质量 as quality
from contextlib import contextmanager
from contextlib import nullcontext
from functools import cache
import json
import os
from pathlib import Path
import stat
import sys
# 对外保留旧版函数和常量，供题包工具、历史脚本和第三方调用。
from 学习基础 import (
    STAGES, GOAL_FIELDS, PERFORMANCE, SHEET_SECTIONS, SHEET_FILE_FIELDS, SHEET_DISPLAY_FIELDS,
    WRAP_FILENAME, WRAP_CONTINUE_PROMPT, WRAP_TOOL_FIELDS, TOPIC_INTEGRATED, TOPIC_VARIATIONS,
    TOPIC_KINDS, REVIEW_FAILURE_LIMIT, HANDOFF_UPSERT_FIELDS, INDEPENDENT_REQUIREMENT,
    GateError, require, content_digest, text_value, display_message_id, text_list, indexed,
    new_state, checkpoint_key, current_checkpoint, previous_handoff, confirmed_goal,
    DIRECT_START, baseline_mode, artifact_directory, artifact, exact_fields, check_goal,
    withdrawn, checked_baseline_pack, route_topics, route_unit, unit_abandoned,
    conversation_token,
)
from 起点小测 import (
    baseline_findings, quiz_response, baseline_response_ids, quiz_responses,
    baseline_evidence, check_ability, baseline_abilities, baseline_concluded,
    baseline_unmeasured, record_baseline_disposition, baseline_position,
    keep_pending_baseline_ticket, check_baseline,
)
from 目标与阶梯 import (
    check_ladder, preview_digest, ladder_preview, write_artifact, publish_ladder,
    confirmation_message, prepare_confirmation, GOAL_COMPONENT, GOAL_CHANGE,
    GOAL_CONFIRMATION_CONFLICT, GOAL_CONDITIONAL_CLAUSE, standalone_confirmation,
    explicit_confirmation, register_confirmation,
)
from 证据核验 import (
    answer, proof, evidence_answer, selected_evidence, record_fragments, unit_coverage,
    require_unit_independent, acceptance_digest, unit_review_digest, evidence_material_digest,
    historical_lookup, historical_question_texts, question_texts, evidence_question,
    counter_review_material, contains_recorded_text, validate_question_reference,
    validate_counter_review, counter_review_passed, disputed_criteria, reopen_unit_review,
)
from 单元进度 import (
    active_topic, topic_scope, unit_done, prior_reviews_needed, blocked_sources,
    suspended_units, study_next_unit, record_sources, record_unit, record_unit_abandonment,
)
from 学习记录 import (
    scope_change_units, scope_change_message, record_scope_change, merge_handoff, record,
)
from 主题检验 import (
    topic_hinted, topic_baseline, topic_review_points, topic_review_attempts,
    retell_review_attempts, paused_reviews, record_review_resume, topic_prompt_key,
    require_new_topic_prompt, record_topic_question, topic_question_for_answer,
    integrated_review_material, check_integrated_review, record_integrated_review,
    check_topic_proof, check_topic,
)
from 速查与复述 import (
    validate_sheet_markdown, sheet_path, sheet_readonly, verified_sheet, check_sheet,
    unreviewed_retell, record_retell_turn, check_retell_own_words, record_retell_review,
    topic_stage_work, record_retell_task_review, check_retell,
)
from 路线收尾 import (
    validate_wrap_findings, wrap_evidence, wrap_review_material, wrap_materials,
    verify_wrap_role, wrap_requires_quotation, question_names_attachment,
    read_question_attachment, verify_wrap_quotation, record_wrap_review,
    resolved_wrap_findings, wrap_unit_status, wrap_report, wrap_display, check_wrap_up,
)


FAST_SESSION = False


def read_state(path, thread):
    try:
        database = path.with_suffix(".sqlite3")
        if database.exists():
            import 增量进度
            require(not path.exists(), "同一对话存在两份不同格式的进度，请核对")
            state = 增量进度.read(database)
        else:
            state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return new_state(thread)
    require(isinstance(state, dict) and state.get("对话标识") == thread, "内部状态的对话标识不匹配")
    require(type(state.get("阶段")) is int and 1 <= state["阶段"] <= len(STAGES), "内部状态的阶段无效")
    return state


@contextmanager
def state_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import ctypes
        attributes = path.parent.stat().st_file_attributes
        if not attributes & stat.FILE_ATTRIBUTE_HIDDEN:
            if not ctypes.windll.kernel32.SetFileAttributesW(str(path.parent), attributes | stat.FILE_ATTRIBUTE_HIDDEN):
                raise ctypes.WinError()
    with path.with_suffix(".lock").open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield


def save_state(path, state):
    if path.name.startswith(".state_"):
        database = path.with_suffix(".sqlite3")
        if database.exists() or (FAST_SESSION and not path.exists()):
            import 增量进度
            require(not path.exists(), "同一对话存在两份不同格式的进度，请核对")
            return 增量进度.write(database, state)
    text = json.dumps(state, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    write_artifact(path, text.replace("\n", os.linesep).encode("utf-8"))


@cache
def module_directory(script):
    return Path(script).resolve().parents[1] / "references"


def stage_info(stage):
    title, slug = STAGES[stage - 1]
    entry = module_directory(__file__) / slug / f"{title}.md"
    try:
        info = entry.stat()
        available = stat.S_ISREG(info.st_mode) and info.st_size > 0
    except OSError:
        available = False
    return {"阶段": stage, "名称": title, "入口": str(entry), "可用": available}


def require_stage(stage):
    info = stage_info(stage)
    require(info["可用"], f"缺少{info['名称']} Skill 入口：{info['入口']}")


def check_sources(state):
    require(not any(item["阶段"] == state["阶段"] and item["主题"] == state["当前主题"]
                    for item in blocked_sources(state).values()), "当前阶段仍缺可靠依据")


def check_topic_stage(state, root, work):
    if state["阶段"] == 5:
        check_topic(state, work)
    elif state["阶段"] == 6:
        check_sheet(state, root, work)
    else:
        check_retell(state, root, work)


def advance(state, root):
    stage = state["阶段"]
    require(not state.get("范围草案"), "请先处理待确认的学习范围")
    checkpoint = current_checkpoint(state)
    work = checkpoint.get("交接", {})
    require(not checkpoint.get("待答"), "当前仍在等待学习者作答")
    if stage == 4:
        require(all(unit_done(state, unit["编号"]) for unit in active_topic(state)["单元"]), "当前主题还有未达标或挂起的单元")
        require(not prior_reviews_needed(state, root), "既有单元的验收证据尚待复核")
    check_sources(state)
    next_stage = stage + 1
    if stage in (1, 3):
        prepared = checkpoint.get("确认展示", {})
        receipt = checkpoint.get("确认凭证", {})
        require(checkpoint.get("确认") and all(display_message_id(receipt.get(field))
                for field in ("展示消息编号", "答复消息编号")), "当前阶段须核验完整展示及学习者明确确认")
        require(receipt["标记"] == prepared.get("标记") and receipt["摘要"] == preview_digest(state, root, work),
                "请展示最新内容并重新确认")
    if stage == 2:
        check_baseline(root, state, work)
    if stage in (5, 6, 7):
        check_topic_stage(state, root, work)
    if stage == 7 or (stage == 4 and not active_topic(state)["单元"]):
        topics = route_topics(state)
        next_index = next(i for i, topic in enumerate(topics) if topic["编号"] == state["当前主题"]) + 1
        next_stage = 4 if next_index < len(topics) else 8
    if stage == 8:
        check_wrap_up(state, root, work)
        if state.get("质量版本"):
            state["已验阶段"].append(8)
        state["路线完成"] = True
        return
    require_stage(next_stage)
    if state.get("质量版本"):
        if stage == 6:
            quality.publish_notes(state, artifact_directory(state, root), write_artifact)
        if stage not in state.setdefault("已验阶段", []):
            state["已验阶段"].append(stage)
    if stage == 3:
        state["掌握状态"] = dict.fromkeys(work["学习阶梯"]["已掌握"], "已掌握")
    state["阶段"] = next_stage
    if next_stage == 4:
        state["当前主题"] = route_topics(state)[0 if stage == 3 else next_index]["编号"]
        study_next_unit(state)
    elif next_stage == 8:
        state["当前主题"] = None


def status(state, root, *, include_answers=False):
    result = dict(state)
    if not include_answers:
        result.pop("作答")
        result.pop("作答分项", None)
    if state.get("质量版本") and state["阶段"] > 1:
        result["已确认知识地图"] = quality.confirmed_scope(state)
    result["当前阶段"] = stage_info(state["阶段"])
    result["当前位置"] = current_checkpoint(state)
    if state.get("范围草案"):
        draft = state["范围草案"]
        result["范围展示消息"] = draft["展示消息"].removesuffix(
            f"\n\n<!-- 学习范围展示:{draft['标记']} -->")
    if state["阶段"] in (1, 3):
        prepared = result["当前位置"].get("确认展示")
        work = result["当前位置"].get("交接", {})
        if prepared:
            try:
                if prepared["摘要"] == preview_digest(state, root, work):
                    result["展示消息"] = confirmation_message(state, root, work, prepared)
            except (ValueError, OSError, KeyError, TypeError):
                pass
    if state["阶段"] in (2, 3, 4, 5, 6, 7):
        result["已确认目标"] = confirmed_goal(state)
    if state["阶段"] == 3:
        result["起点小测结论"] = baseline_findings(state)
    if state["阶段"] == 2:
        checkpoint = result["当前位置"]
        work = checkpoint.get("交接", {})
        position = baseline_position(state, work)
        if work.get("清单已展示") is True and text_value(work.get("题包编号")):
            try:
                checked_baseline_pack(root, state, work)
            except (ValueError, OSError, KeyError, TypeError) as error:
                position = {"步骤": "核对隔离题包", "待核对": str(error)}
        if position["步骤"] == "展示或交接小测结论":
            if checkpoint.get("待答") or work.get("在问题目"):
                position = {"步骤": "核对待答题", "待核对": "须完成并清空当前待答题"}
            elif any(item["阶段"] == 2 for item in blocked_sources(state).values()):
                position = {"步骤": "核对小测依据", "待核对": "当前阶段仍缺可靠依据"}
            else:
                result["起点小测结论"] = baseline_findings(state, work)
        result["起点小测位置"] = position
    if state["阶段"] == 4:
        result["挂起单元"] = suspended_units(state)
        prior_reviews = prior_reviews_needed(state, root)
        result["既有单元待复核"] = prior_reviews
        pending_ids = set(prior_reviews)
        result["当前主题单元已达标"] = all(
            unit_done(state, unit["编号"]) and unit["编号"] not in pending_ids
            for unit in active_topic(state)["单元"]
        )
        if state["当前单元"] is not None:
            topic, unit = route_unit(state, state["当前单元"])
            result["单元所属主题"] = topic["编号"]
            result["当前单元详情"] = unit
            progress = state["单元进度"].get(unit["编号"], {})
            objections = disputed_criteria(progress)
            result["当前验收异议"] = objections
            if objections or "复判起始版本" in progress:
                result["当前位置"] = dict(result["当前位置"])
                if result["当前位置"].get("待答"):
                    next_step = "先处理当前待答，再继续验收"
                elif objections:
                    next_step = "核对异议涉及的原题和作答。审阅有误时复判原证据，确有缺口时只补不足部分"
                elif not progress.get("证据核验"):
                    next_step = "复判已开启，沿用原证据重新初审"
                elif not progress.get("反证核验"):
                    next_step = "重新读取反证材料并逐项反查"
                else:
                    next_step = "复判两轮通过，核对完成条件并提交单元完成"
                result["当前位置"]["下一步"] = next_step
    stage = state["阶段"]
    if stage in (5, 6, 7):
        name = {5: "主题检验", 6: "速查表", 7: "复述"}[stage]
        topic = active_topic(state)
        checkpoint = result["当前位置"]
        work = checkpoint.get("交接", {})
        inputs = {"主题": topic}
        if stage == 7:
            inputs["速查表"] = topic_stage_work(state, 6).get("速查表")
        inputs["单元学习记录"] = {u["编号"]: state["单元进度"][u["编号"]] for u in topic["单元"]}
        if stage == 5:
            inputs["起点缺口来源"] = topic_baseline(state, topic)
            inputs["提示后考点"] = topic_hinted(state, topic["编号"])
        else:
            inputs["主题检验"] = topic_stage_work(state, 5)
        result[name + "输入"] = inputs
        if stage != 6:
            points = topic_review_points(state, topic) if stage == 5 else set(topic["须掌握"])
            result["暂停复核"] = paused_reviews(state, work, points)
        try:
            require(not checkpoint.get("待答"), "当前仍在等待学习者作答")
            check_sources(state)
            check_topic_stage(state, root, work)
        except (ValueError, KeyError, TypeError, OSError) as error:
            if isinstance(error, OSError) and stage != 6:
                raise
            result[name + "验收"] = {"已达标": False, "待处理": str(error)}
        else:
            result[name + "验收"] = {"已达标": True}
    if state["阶段"] == 8:
        themes = wrap_unit_status(state, root)
        result["收尾输入"] = {"原定目标": confirmed_goal(state), "主题单元验收": themes}
        try:
            work = result["当前位置"].get("交接", {})
            findings = resolved_wrap_findings(state, root, work)
            result["收尾逐项结果"] = findings
            require(not state["路线完成"] or "收尾证据核验" in work, "这是已完结的历史路线，收尾证据未按当前规则核验")
            require(not result["当前位置"].get("待答"), "当前仍在等待学习者作答")
            check_wrap_up(state, root, work, themes, findings)
        except (ValueError, OSError, KeyError, TypeError) as error:
            result["收尾验收"] = {"已达标": False, "待处理": str(error)}
        else:
            result["收尾验收"] = {"已达标": True}
    folder = artifact_directory(state, root)
    result["产物目录"] = str(folder) if folder is not None else None
    return result


def state_path(root, thread):
    return root / "learning_artifacts" / ".状态" / f".state_{thread}.json"


WRAP_OPS = ("准备展示路线收尾", "核验路线收尾展示")
OPERATIONS = ("读取", "记录", "推进", *WRAP_OPS)
VIEWS = ("含作答", "反证材料", "综合题材料", "收尾核验材料")


def main(argv=None, payload=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("操作", choices=OPERATIONS)
    parser.add_argument("--工作区", type=Path, default=Path.cwd())
    parser.add_argument("--对话标识", help="学习对话的固定标识，其他宿主可传入带命名空间的会话标识")
    parser.add_argument("--输入", default="-", help="UTF-8 JSON 文件路径。默认从标准输入读取")
    parser.add_argument("--含作答", action="store_true")
    parser.add_argument("--反证材料", action="store_true", help="只读返回原题和实际证据，不包含初审结论")
    parser.add_argument("--综合题材料", action="store_true", help="只读返回综合题原题和实际作答，不包含作答表现或核验结论")
    parser.add_argument("--收尾核验材料", action="store_true", help="按原定标准只读返回收尾候选证据，不包含初步结论")
    args = vars(parser.parse_args(argv))
    if argv is not None:
        args["数据"] = payload
    return dispatch(args["工作区"].resolve(strict=True), conversation_token(args["对话标识"]), args)


def dispatch(root, thread, args):
    path = state_path(root, thread)
    operation = args["操作"]
    if operation == "读取":
        require(sum(bool(args.get(view)) for view in VIEWS) <= 1, "各类读取视图须分别调用")
        state = read_state(path, thread)
        if args.get("反证材料", False):
            return counter_review_material(state, root)
        if args.get("综合题材料", False):
            return integrated_review_material(state)
        if args.get("收尾核验材料", False):
            require(state["阶段"] == 8, "收尾核验材料仅用于第八阶段")
            work = current_checkpoint(state).get("交接", {})
            return {"版本": state["版本"], "对话标识": thread, "目标": confirmed_goal(state),
                    "逐项材料": wrap_materials(state, root, work)}
        return status(state, root, include_answers=args.get("含作答", False))
    require(not any(args.get(view) for view in VIEWS), "专用材料视图只在读取状态时使用")
    payload = args.get("数据")
    if "数据" not in args:
        source = args["输入"]
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") if source == "-" else Path(source).read_text(encoding="utf-8-sig"))
    require(isinstance(payload, dict), "输入须为 JSON 对象")
    if not path.is_file() and not path.with_suffix(".sqlite3").exists():
        require_stage(1)
    with state_lock(path):
        state = read_state(path, thread)
        require(type(payload.get("版本")) is int and payload["版本"] == state["版本"], "状态已更新或缺少版本，请重新读取")
        require(not state["路线完成"], "路线已完成，可回看已保存的学习产物")
        require_stage(state["阶段"])
        if "接答核对" in args:
            unit, question = args["接答核对"]
            require(state["阶段"] == 4 and text_value(unit) and unit == state["当前单元"]
                    and text_value(question) and question == current_checkpoint(state).get("待答")
                    and not state.get("范围草案"), "单元或原题不匹配，请重新读取")
            require(payload["作答"][0]["编号"] not in state["作答"], "该编号已保存，请重新读取")
        extra = {}
        publication = None
        if operation == "记录":
            publication = record(state, root, payload)
        elif operation in WRAP_OPS:
            require(set(payload) == {"版本"}, "收尾展示操作只接收当前版本")
            extra = wrap_display(state, root, operation)
        else:
            require(set(payload) == {"版本"}, "推进只接收当前版本")
            advance(state, root)
        state["版本"] += 1
        with publish_ladder(*publication) if publication else nullcontext():
            result = status(state, root)
            result.update(extra)
            save_state(path, state)
    return result


if __name__ == "__main__":
    try:
        result = main()
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
        print(json.dumps({"错误": str(error)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
