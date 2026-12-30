"""按用户指定的复习档案汇总证据。仅对原进度执行读取。"""
import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sys
import unicodedata
from uuid import uuid4

import 状态与阶段门禁 as gate
import 教学质量 as quality

ACTIONS = dict(zip("enable join status due weak ask grade cancel disable resume schedule practice history".split(),
                   "开启 加入 概览 到期 薄弱 出题 提交 取消 关闭 恢复 设置间隔 自选 历史".split()))
require = gate.require


def profile_path(root, profile):
    require(gate.text_value(profile), "请指定复习档案 / Specify a profile")
    return root / "learning_artifacts" / ".复习" / (gate.content_digest(profile) + ".json")


def hinted(state, item):
    for part in item["覆盖"]:
        for ref in part["证据"]:
            source = (state["作答分项"][ref["分项"]] if "分项" in ref
                      else state["作答"][ref["作答"]])
            if source.get("表现") == "提示后完成":
                return True
    return False


def candidates(state, root):
    if state["阶段"] < 4 or state.get("范围草案") or state.get("质量版本") != 1:
        return
    pending = set(gate.prior_reviews_needed(state, root))
    scope = quality.confirmed_scope(state)
    blocked = gate.blocked_sources(state)
    for topic in gate.route_topics(state):
        for unit in topic["单元"]:
            uid = unit["编号"]
            if uid in pending or gate.unit_abandoned(state, uid) or not gate.unit_done(state, uid):
                continue
            if any(row.get("单元") == uid for row in blocked.values()):
                continue
            progress = state["单元进度"][uid]
            for point, criterion in unit.get("逐点标准", {}).items():
                spec = scope.get(point, {})
                if (spec.get("范围") != "本次" or state["掌握状态"].get(point) == "待补学"
                        or point in blocked):
                    continue
                info = {"学习对象": gate.confirmed_goal(state)["学习对象"], "主题": topic["编号"],
                        "单元": uid, "知识点": point, "标准": criterion, "出处": spec["出处"],
                        "深度": spec["深度"], "必须实操": spec.get("必须实操", False)}
                key = gate.content_digest([state["对话标识"], info, progress["证据核验"]["摘要"]])
                yield key, info, hinted(state, progress["验收"][criterion])


def next_date(days, today, streak):
    if streak >= len(days):
        return None
    return (today + timedelta(days=days[streak])).isoformat()


def validate_days(days):
    require(isinstance(days, list) and all(type(n) is int and n > 0 for n in days), "间隔须为正整数天数，传空列表可取消")
    return days


def source_points(root, thread):
    require(isinstance(thread, str) and re.fullmatch(
        r"(uuid-)?[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}", thread), "来源标识异常")
    path = gate.state_path(root, thread)
    with gate.state_lock(path):
        database = path.with_suffix(".sqlite3")
        if path.exists() and database.exists():
            return [], "进度格式冲突 / Conflicting progress files"
        if not (path.is_file() or database.is_file()):
            return [], "找不到进度 / Missing progress"
        state = gate.read_state(path, thread)
        # 全部读完再合入，避免部分读取失败时留下半份课程。
        return list(candidates(state, root)), None


def refresh(root, book, today):
    cards, errors = {}, {}
    for thread in book["来源"]:
        # 仅隔离单个来源的读取失败。档案自身损坏或保存失败仍向调用者报错。
        try:
            points, reason = source_points(root, thread)
        except OSError:
            reason = "无法访问进度 / Progress inaccessible"
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
            reason = "进度数据无法核对 / Invalid progress data"
        if reason:
            errors[thread] = reason
            continue
        for key, info, weak in points:
            card = book["卡片"].get(key)
            if card is None:
                card = {"编号": key, **info, "来源对话": thread, "连续独立": 0,
                        "表现": "提示后完成" if weak else "单元已达标", "历史": [],
                        "到期日": next_date(book["间隔"], today, 0)}
            cards[key] = card
    book["卡片"].update(cards)
    return cards, errors


def reconcile_pending(book, errors):
    # 离线的题目保留原题号，不抢占当前正在作答的其他题目。
    def offline(task):
        return book["卡片"][task["编号"]]["来源对话"] in errors

    held = book.setdefault("暂存待答", [])
    if book["待答"] and offline(book["待答"]):
        held.append(book["待答"])
        book["待答"] = None
    if not book["待答"]:
        for index, task in enumerate(held):
            if not offline(task):
                book["待答"] = held.pop(index)
                break


def rank(card):
    return ({"仍有困难": 0, "提示后完成": 1}.get(card["表现"], 2),
            card["到期日"] or "", card["编号"])


def rotation(card):
    # 旧历史只有日期，同日新作答再按档案内的递增序号区分。
    latest = card["历史"][-1] if card["历史"] else {}
    return (latest.get("日期", ""), latest.get("顺序", 0), rank(card))


def queue(cards, today, weak=False):
    if weak:
        return sorted((c for c in cards.values() if rank(c)[0] < 2), key=rotation)
    return sorted((c for c in cards.values() if c["到期日"] and c["到期日"] <= today.isoformat()), key=rank)


def summary(card):
    view = {k:v for k,v in card.items() if k not in ("历史", "来源对话")}
    view["复习次数"] = len(card["历史"])
    view["建议补讲"] = (len(card["历史"]) >= 2 and
                       all(row["表现"] == "仍有困难" for row in card["历史"][-2:]))
    if card["历史"]:
        view["上次反馈"] = card["历史"][-1]["反馈"]
    return view


def ask(book, cards, data, today):
    require(not book["待答"], "先完成或取消已有复习题")
    require(data.get("模式") in ("到期","薄弱","自选"), "请选择到期、薄弱或自选")
    if data["模式"] == "自选":
        require(data.get("编号") in cards, "请从概览选择有效知识点")
    else:
        choices = queue(cards, today, data["模式"] == "薄弱")
        require(choices and choices[0]["编号"] == data.get("编号"), "复习队列已变化，请重新读取")
    quality.fields(data, ("题面","条件变化","出处"), "复习题")
    card = cards[data["编号"]]
    require(all(row["题面"].strip() != data["题面"].strip() for row in card["历史"]), "须更换题面")
    book["待答"] = {"题号": uuid4().hex, "编号": card["编号"],
                   **{k:data[k] for k in ("题面","条件变化","出处")}}


NO_ANSWER = re.compile(
    r"^(?:我|我们)?(?:完全|真的|还|也|暂时)?(?:不知道|不清楚|不懂|不会(?:做|答|解|弄|操作|用|了|[,.。!?\s]|$)|没学过|不明白|没想好|不确定|答不出|想不出|忘了|猜的|跳过(?:这题|此题|本题|$))"
    r"|^(?:i\s+)?(?:don['’]?t know|do not know|have no idea|can['’]?t answer|not sure|no idea|idk|skip)\b", re.I)


def check_quotes(data):
    """检查引文结构。含义、正确性和独立性仍由助手结合原题复核。"""
    answer = data["原答"]
    quotes = []
    for field in ("讲清片段", "迁移片段"):
        quote = data.get(field)
        require(quality.text(quote) and quote in answer, "缺少原答中的" + field)
        quotes.append(quote.strip())
    for text in [answer, *quotes]:
        normalized = unicodedata.normalize("NFKC", text).strip(" \t\r\n“”「」\"'。!,.")
        require(not NO_ANSWER.match(normalized), "作答或引文表示未能作答，须先补问核实")
    why, change = quotes

    def words(value):
        return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", value).casefold())

    explanation, application = words(why), words(change)
    require(explanation and application and explanation != application,
            "须有不同的解释与迁移证据")
    acknowledgements = {"好","嗯","好的","可以","知道了","明白了","ok","okay","yes","sure"}
    require(acknowledgements.isdisjoint((explanation, application)), "确认收到不能替代解释或迁移证据")
    require(answer.find(why) + len(why) <= answer.rfind(change)
            or answer.find(change) + len(change) <= answer.rfind(why), "讲清与迁移引文不能重叠")


def grade(book, cards, data, today):
    task = book["待答"]
    require(task and data.get("题号") == task["题号"], "题号不匹配，请重新读取")
    require(task["编号"] in cards, "原单元证据已变化，取消本题后重新选择")
    card = cards[task["编号"]]
    quality.fields(data, ("原答","反馈","核对依据"), "复习作答")
    mark = data.get("表现")
    require(mark in gate.PERFORMANCE, "表现无效")
    if mark == "独立完成":
        check_quotes(data)
        if card["必须实操"]:
            quality.fields(data, ("实操结果", "成果依据"), "实操复习")
    streak = card["连续独立"] + 1 if mark == "独立完成" else 0
    book["作答顺序"] = book.get("作答顺序", 0) + 1
    card["历史"].append({**task, "顺序":book["作答顺序"], "日期": today.isoformat(), "表现": mark,
                         "原答摘要": gate.content_digest(data["原答"]), "反馈": data["反馈"],
                         "核对依据": data["核对依据"]})
    index = card.get("间隔位置", 0) + 1 if mark == "独立完成" and book["间隔"] else 0
    card.update(连续独立=streak, 表现=mark, 间隔位置=index, 到期日=next_date(book["间隔"], today, index))
    book["待答"] = None
    return summary(card)


def run(root, profile, action, *, thread=None, data=None, today=None):
    today = today or date.today()
    action = ACTIONS.get(action, action)
    require(action in ACTIONS.values(), "未知操作")
    data = {} if data is None else data
    require(isinstance(data, dict), "请求须为 JSON 对象")
    require("间隔" not in data or action in ("设置间隔","开启"), "间隔只可在开启或设置间隔时指定")
    path = profile_path(root, profile)
    if not path.exists() and action != "开启":
        require(action in ("概览","到期","薄弱","关闭"), "请先开启复习")
        return {"已开启":False}
    with gate.state_lock(path):
        if path.exists():
            book = json.loads(path.read_text(encoding="utf8"))
            require(book["格式"] == 1, "无法识别档案版本")
            require(action != "开启", "已有档案，请使用加入或恢复")
        else:
            days = validate_days(data.get("间隔", []))
            book = {"格式":1, "已开启":True, "间隔":days, "来源":[], "卡片":{}, "待答":None}
        if action == "关闭":
            book["已开启"] = False
        if action == "恢复":
            book["已开启"] = True
        if not book["已开启"]:
            require(action in ("概览","到期","薄弱","关闭"), "复习已关闭")
            if action == "关闭":
                gate.save_state(path, book)
            return {"已开启":False}
        if action in ("开启","加入"):
            require(gate.text_value(thread), "需提供原对话标识")
            token = gate.conversation_token(thread)
            source = gate.state_path(root, token)
            require(source.is_file() or source.with_suffix(".sqlite3").is_file(), "尚无该对话的学习进度")
            if token not in book["来源"]:
                book["来源"].append(token)
        if action == "设置间隔":
            book["间隔"] = validate_days(data.get("间隔"))
            for card in book["卡片"].values():
                card["间隔位置"] = 0
                card["到期日"] = next_date(book["间隔"], today, 0)
        cards, errors = refresh(root, book, today)
        reconcile_pending(book, errors)
        result = {"已开启":True, "间隔":book["间隔"], "对话数":len(book["来源"]), "知识点数":len(cards)}
        result["可用对话数"] = len(book["来源"]) - len(errors)
        result["异常来源"] = [
            {"序号": index, "原因": errors[token],
             "学习对象": sorted({card["学习对象"] for card in book["卡片"].values()
                                if card["来源对话"] == token})}
            for index, token in enumerate(book["来源"], 1) if token in errors
        ]
        if action == "出题":
            ask(book, cards, data, today)
        elif action == "提交":
            result["本次"] = grade(book, cards, data, today)
        elif action == "取消":
            require(book["待答"] and data.get("题号") == book["待答"]["题号"], "题号不匹配")
            book["待答"] = None
        if action in ("提交", "取消"):
            reconcile_pending(book, errors)
        result["暂存待答数"] = len(book["暂存待答"])
        pending = book["待答"]
        result.update(待答=pending, 到期数=len(queue(cards, today)), 薄弱数=len(queue(cards, today, True)))
        if pending:
            result["待答有效"] = pending["编号"] in cards
        if action == "历史":
            require(data.get("编号") in cards, "请从概览选择有效知识点")
            card = cards[data["编号"]]
            result["知识点"] = summary(card)
            result["历史"] = card["历史"]
        if action in ("概览","自选"):
            result["记录"] = [summary(c) for c in sorted(cards.values(), key=rank)]
        if action in ("到期","薄弱") and not pending:
            items = queue(cards, today, action == "薄弱")
            result["下一项"] = summary(items[0]) if items else None
        gate.save_state(path, book)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=[*ACTIONS, *ACTIONS.values()])
    parser.add_argument("--档案","--profile",dest="profile",required=True)
    parser.add_argument("--对话标识","--thread",dest="thread")
    parser.add_argument("--工作区","--workspace",dest="root",type=Path,default=Path.cwd())
    parser.add_argument("--请求","--request",dest="source")
    args = parser.parse_args()
    data = {}
    if args.source:
        raw = sys.stdin.buffer.read() if args.source == "-" else Path(args.source).read_bytes()
        data = json.loads(raw.decode("utf-8-sig"))
    return run(args.root.resolve(strict=True),args.profile,args.action,thread=args.thread,data=data)


if __name__ == "__main__":
    try:
        print(json.dumps(main(),ensure_ascii=False))
    except (ValueError,OSError,TypeError,KeyError,AttributeError,OverflowError) as exc:
        print(json.dumps({"错误":str(exc)},ensure_ascii=False),file=sys.stderr)
        sys.exit(1)
