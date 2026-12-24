"""仅新路线使用。校验可证实的关系，事实、难度和解释是否充分仍须阅读原文。"""
import hashlib
import json
from html import escape
from pathlib import Path

DEPTH = {
    "认识": ("定义", "示例"),
    "理解": ("定义", "示例", "原理", "边界"),
    "应用": ("定义", "示例", "原理", "边界", "操作", "纠错"),
    "深入": ("定义", "示例", "原理", "边界", "操作", "纠错", "推演", "取舍"),
}
NOTE = "04_完整学习笔记.md"


def need(condition, error):
    if not condition:
        raise ValueError(error)


def text(x):
    return isinstance(x, str) and x.strip() not in ("", "无", "略", "暂无", "待补", "同上", "通过", "已完成", "TODO")


def fields(row, names, label):
    need(isinstance(row, dict), f"缺少{label}")
    for k in names:
        need(text(row.get(k)), f"{label}缺少{k}")


def hand(s, *keys):
    return s["阶段记录"].get(json.dumps(list(keys), ensure_ascii=False), {}).get("交接", {})


def check_range(work):
    scope = work.get("知识地图")
    need(isinstance(scope, dict) and scope, "先根据来源建立知识地图，再展示目标")
    fields(work.get("范围复查"), ("对照基准", "查漏结果", "范围理由"), "范围复查")
    outline = work["范围复查"].get("资料目录")
    need(isinstance(outline, dict) and outline, "先逐条对照资料目录与知识地图")
    covered = set()
    for title, names in outline.items():
        need(text(title) and isinstance(names, list) and names and all(text(n) and n in scope for n in names),
             f"资料目录有未归类知识：{title}")
        covered.update(names)
    need(covered == set(scope), "知识地图含未对应资料目录的条目")
    required = {}
    for name, item in scope.items():
        need(text(name) and name == name.strip() and "\n" not in name, "知识点名称须明确")
        fields(item, ("出处", "依据", "范围"), name)
        need(type(item.get("必须实操", False)) is bool, "必须实操须为布尔值")
        traps = item.get("易错断言", [])
        need(isinstance(traps, list) and all(text(t) for t in traps), "易错断言须为文本列表")
        if item["范围"] == "本次":
            need(item.get("深度") in DEPTH, f"{name}须选择认识、理解、应用或深入")
            required[name] = item
        else:
            need(item["范围"] in ("拓展", "暂缓") and text(item.get("理由")), f"{name}须明确范围和理由")
    need(required, "本次学习范围不能为空")
    return required


def scope_lines(work):
    check_range(work)
    lines = ["", "## 本次范围与深度", ""]
    for k, v in work["知识地图"].items():
        detail = v["深度"] if v["范围"] == "本次" else v["范围"] + "，" + v["理由"]
        if v["范围"] == "本次" and v.get("必须实操"):
            detail += "，须实操"
        lines.append("- " + escape(k + "（" + detail + "）", quote=False))
    lines += ["", escape(work["范围复查"]["范围理由"], quote=False)]
    return lines


def units(plan):
    return [u for level in plan["层级"] for topic in level["主题"] for u in topic["单元"]]


def confirmed_scope(s):
    original = hand(s, "1")["知识地图"]
    excluded = {p for change in s.get("范围修订", []) for p in change.get("移出知识", [])}
    return {k:dict(v, 范围="暂缓", 理由="学习者确认缩小范围") if k in excluded else v for k,v in original.items()}


def check_plan(s, plan):
    scope = dict(hand(s, "1"), 知识地图=confirmed_scope(s))
    required = check_range(scope)
    fields(plan.get("独立复查"), ("方式", "遗漏检查", "前置检查", "深度检查"), "阶梯独立复查")
    seen = set()
    for u in units(plan):
        for point in u["知识点"]:
            need(point in required, f"知识点须对应已确认范围：{point}")
            seen.add(point)
        checks = u.get("逐点标准")
        need(isinstance(checks, dict) and set(checks) == set(u["知识点"]), f'{u["编号"]}须逐点关联完成标准')
        for point, criterion in checks.items():
            need(criterion in u["完成标准"], f"{point}未对应实际验收标准")
    missing = set(required) - seen
    need(not missing, "阶梯缺少已确认知识：" + "、".join(sorted(missing)))
    return required


def check_lesson(s, u, lesson):
    fields(lesson, ("问题", "通俗讲解", "演示", "反馈", "场景", "验证方式"), u["编号"]+"教学记录")
    mode = lesson["验证方式"]
    need(mode in ("实操", "模拟", "推演", "已有证据"), "验证方式须为实操、模拟、推演或已有证据")
    if "完整代码" in lesson:
        fields(lesson, ("完整代码", "实际结果"), "可运行示例")
    if mode == "实操":
        fields(lesson, ("实际结果", "成果位置", "实操作答"), "实操")
        ans = s["作答"].get(lesson["实操作答"], {})
        need(ans.get("单元") == u["编号"] and ans.get("表现") in ("独立完成", "提示后完成")
             and (lesson["成果位置"] in ans.get("附件", []) or lesson["成果位置"] == ans.get("编号")),
             "实操须引用本单元已验证的作答或附件")
    if mode == "已有证据":
        need(s["单元进度"][u["编号"]].get("复用已有证据") is True, "复用须经原单元验收")
    details = lesson.get("逐点讲解")
    need(isinstance(details, dict) and set(details) == set(u["知识点"]), "逐点讲解未覆盖当前单元知识点")
    for name, d in details.items():
        spec = hand(s, "1")["知识地图"][name]
        names = DEPTH[spec["深度"]]
        if spec.get("必须实操"):
            need(mode in ("实操","已有证据"), f"{name}已约定实操，模拟或推演不能替代")
            if mode == "已有证据":
                fields(lesson, ("实际结果", "成果位置"), "实操复用")
        fields(d, names, name)
        need(len({d[k].strip() for k in names}) == len(names), f"{name}的讲解维度不可照抄")
        if spec["深度"] in ("应用", "深入") and mode == "模拟":
            fields(lesson, ("未验证",), "模拟训练")
    return lesson


def transfer(s, topic, work):
    record = work.get("迁移核对")
    fields(record, ("作答", "场景", "条件变化", "异常判断", "独立依据"), "迁移核对")
    ref = work.get("综合题")
    need(record["作答"] == ref and s["作答"][ref].get("表现") == "独立完成", "综合题须独立作答，提示后须换情境")
    for u in topic["单元"]:
        lesson = s["单元进度"][u["编号"]]["教学记录"]
        need(lesson["场景"].strip() != record["场景"].strip(), "须改变任务条件，不能重复单元场景")


def check_conflicts(rounds, points):
    unresolved = set()
    for turn in rounds:
        for name, row in turn.get("对照", {}).items():
            if row["状态"] == "矛盾":
                unresolved.add(name)
            elif (turn["题型"] == "要点补述" and row["状态"] == "一致"
                  and turn["逐项核验"][name]["结论"] == "讲清"):
                unresolved.discard(name)
    need(not (unresolved & points), "先单独补述并核实矛盾：" + "、".join(sorted(unresolved & points)))


def review_retell(s, turn, rounds, review):
    # 文字命中仅提示风险。若原话在否定、引用或辨析该说法，必须留存上下文依据。
    original = s["作答"][turn["作答"]].get("原文", "")
    found = {phrase for spec in hand(s,"1")["知识地图"].values() if spec["范围"] == "本次"
             for phrase in spec.get("易错断言", []) if phrase in original}
    checks = review.pop("对照", None)
    results = review["逐项"]
    need(isinstance(checks, dict) and set(checks) == set(results), "须逐项对照本轮全文与历史作答")
    for point, row in checks.items():
        fields(row, ("状态", "说明"), "复述对照")
        status = row["状态"]
        need(status in ("一致", "矛盾", "证据不足"), "对照状态无效")
        need(status == "一致" or results[point]["结论"] != "讲清", "仍有矛盾或证据不足，不可判讲清")
        if status == "一致":
            need(not row.get("本轮原文"), "已标出冲突原文，须先澄清矛盾")
        if status == "矛盾":
            fields(row, ("本轮原文",), "矛盾")
            need(row["本轮原文"] in s["作答"][turn["作答"]].get("原文", ""), "矛盾须引用本轮原话")
        if results[point]["结论"] == "讲清" and turn["题型"] == "完整复述":
            for prior in reversed(rounds[:rounds.index(turn)]):
                old = prior.get("对照", {}).get(point)
                if old:
                    need(old["状态"] != "矛盾", f"{point}有矛盾，先单独补述并核实")
                    break
    for phrase in found:
        marked = any(row["状态"] == "矛盾" and phrase in row["本轮原文"] for row in checks.values())
        clarified = any(text(row.get("辨析原文")) and phrase in row["辨析原文"] and
                        row["辨析原文"] in original and row["辨析原文"] != phrase and text(row.get("辨析理由"))
                        for row in checks.values())
        need(marked or clarified, f"复述命中易错断言，须核实上下文：{phrase}")
    need(not turn.get("对照"), "已核验的复述不能覆盖，请另存补述")
    turn["对照"] = checks


def note_body(s):
    out = ["# 完整学习笔记", ""]
    scope = confirmed_scope(s)
    for u in units(hand(s, "3")["学习阶梯"]):
        key = u["编号"]
        progress = s["单元进度"].get(key, {})
        if progress.get("已放弃") or not progress.get("已达标"):
            continue
        lesson = check_lesson(s, u, progress.get("教学记录"))
        out.extend(["## " + u["小目标"], ""])
        for field in ("问题", "通俗讲解", "演示"):
            out.extend([lesson[field], ""])
        for name, detail in lesson["逐点讲解"].items():
            spec = scope[name]
            out.extend(["### " + name + "（" + spec["深度"] + "）", ""])
            for k in DEPTH[spec["深度"]]:
                out.extend(["**" + k + "**", "", detail[k], ""])
            out.extend(["依据  " + spec["依据"], "", "来源  " + spec["出处"], ""])
        for k in ("完整代码", "实际结果", "成果位置", "未验证"):
            if lesson.get(k):
                out.extend([f"**{k}**", "", lesson[k], ""])
        out.extend(["### 练习与反馈（" + lesson["验证方式"] + "）", ""])
        practice = next((v.get("交接", {}).get("当前练习", {}) for k, v in s["阶段记录"].items()
                         if json.loads(k)[0] == "4" and json.loads(k)[-1] == key), {})
        for ans in s["作答"].values():
            if ans.get("阶段") == 4 and ans.get("单元") == key and ans.get("对应问题"):
                out.extend([ans["对应问题"], "", "作答  " + escape(ans.get("原文") or "见原附件"), ""])
        if text(practice.get("参考做法")):
            out += ["**参考做法**", "", practice["参考做法"], ""]
        out += [lesson["反馈"], ""]
        for field in ("个人误解", "已核实资料"):
            for item in progress.get(field, []):
                if text(item):
                    out.extend([item, ""])
    return "\n".join(out)


def publish_notes(s, directory, write):
    path = directory / NOTE
    data = note_body(s).encode("utf8")
    need(not path.is_symlink() and path.resolve().parent == directory, "笔记路径异常")
    if path.exists():
        before = path.read_bytes()
        need(before == data or hashlib.sha256(before).hexdigest() == s.get("笔记摘要"),
             "笔记存在外部改动，先保留个人修改再重新生成")
    write(path, data)
    s["笔记摘要"] = hashlib.sha256(data).hexdigest()
    s["笔记位置"] = str(path)

def final_check(s, directory):
    plan = hand(s, "3")["学习阶梯"]
    check_plan(s, plan)
    # 整主题经用户确认放弃时，按原路由跳过该主题的 5–7。
    required = {1, 2, 3, 4}
    for stage in ("1", "3"):
        need(s["阶段记录"].get(json.dumps([stage]), {}).get("确认凭证"), f"阶段{stage}缺少用户确认凭证")
    for level in plan["层级"]:
        for topic in level["主题"]:
            if all(s["单元进度"].get(u["编号"], {}).get("已放弃") for u in topic["单元"]):
                continue
            required.update((5, 6, 7))
            for stage, field in (("5","综合题核验"),("6","速查表展示凭证"),("7","完整复述")):
                need(hand(s,stage,topic["编号"]).get(field), f"{topic['编号']}缺少{field}")
    need(required <= set(s.get("已验阶段", [])), "阶段凭证不完整")
    for u in units(plan):
        progress = s["单元进度"].get(u["编号"], {})
        if not progress.get("已放弃"):
            check_lesson(s, u, progress.get("教学记录"))
            need(progress.get("步进") == 6 or progress.get("复用已有证据") is True, "单元缺少完整六步或复用记录")
    active = [u for u in units(plan) if not s["单元进度"].get(u["编号"], {}).get("已放弃")]
    if active:
        path = directory / NOTE
        need(not path.is_symlink() and path.is_file()
             and hashlib.sha256(path.read_bytes()).hexdigest() == s.get("笔记摘要"), "学习笔记缺失或内容已改变")
    audit = hand(s, "8").get("终审")
    fields(audit, ("目标", "覆盖", "深度", "掌握", "流程", "局限"), "五项终审")
    need(audit.get("未解决") == [], "终审仍有未解决的必学问题，须补证或按原规则调整范围")


def report(s):
    out = ["", "## 学习范围与验证方式", ""]
    scope = confirmed_scope(s)
    for u in units(hand(s, "3")["学习阶梯"]):
        p = s["单元进度"].get(u["编号"], {})
        if p.get("已放弃"):
            continue
        lesson = p.get("教学记录", {})
        title = "、".join(n + "（" + scope[n]["深度"] + "）" for n in u["知识点"])
        out.append("- " + title + " · " + lesson.get("验证方式", "尚未验证"))
        if lesson.get("未验证"):
            out.append("  - 尚未验证 " + lesson["未验证"])
    for name, spec in scope.items():
        if spec["范围"] != "本次":
            out.append(f'- {name}（{spec["范围"]}）{spec["理由"]}')
    for label in ("独立完成", "提示后完成", "仍有困难"):
        names = [k for k, a in s["作答"].items() if a.get("表现") == label]
        if names:
            out.append("- " + ("曾有困难" if label == "仍有困难" else label) + "的作答：" + "、".join(names))
    for k, v in hand(s, "8").get("终审", {}).items():
        if k == "未解决":
            if v:
                out.append("- 尚待处理 " + "、".join(v))
            continue
        out.extend(["", f"**{k}**  {v}"])
    if s.get("笔记位置"):
        out.extend(["", f'[查看完整学习笔记](<{Path(s["笔记位置"]).as_posix()}>)'])
    return out
