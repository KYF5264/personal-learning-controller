"""可重复的模拟教学规则评测。No personal progress or model calls."""
import json

import 教学质量 as quality
from 证据核验 import proof


def lesson(shallow=False, practical=False):
    state = {"阶段记录":{'["1"]':{"交接":{"知识地图":{
        "分类":{"深度":"理解","必须实操":practical}}}}}}
    detail = {"定义":"按标签分组","示例":"将红球放在一起","原理":"相同的标签决定同组","边界":"缺标签时须先核对"}
    if shallow:
        del detail["边界"]
    quality.check_lesson(state, {"编号":"U","知识点":["分类"]},
                         {"问题":"如何分球","通俗讲解":"先看颜色","演示":"红球放左侧","反馈":"检查遗漏",
                          "场景":"球箱","验证方式":"模拟","逐点讲解":{"分类":detail}})


def transfer(scene, mark):
    quality.transfer({"作答":{"A":{"表现":mark}},"单元进度":{"U":{"教学记录":{"场景":"球箱"}}}},
                     {"单元":[{"编号":"U"}]},
                     {"综合题":"A","迁移核对":{"作答":"A","场景":scene,"条件变化":"按书籍类别",
                      "异常判断":"无标签的书先单列","独立依据":"独自说明并执行"}})


def conflict(resolved):
    turns = [{"题型":"完整复述","对照":{"分类":{"状态":"矛盾"}}}]
    if resolved:
        turns.append({"题型":"要点补述","对照":{"分类":{"状态":"一致"}},
                      "逐项核验":{"分类":{"结论":"讲清"}}})
    quality.check_conflicts(turns, {"分类"})


def evidence(business):
    refs = {"讲清":"A","变化":"B"}
    if business:
        refs["业务"] = "C"
    proof({"作答":{key:{"表现":"独立完成"} for key in "ABC"}}, refs, business=True, independent=True)


def evaluate():
    # 拒绝项必须因指定规则失败，避免把无关异常计为通过。
    cases = [
        ("理解深度 / Complete explanation",lesson,None),
        ("缺边界 / Missing boundary",lambda:lesson(shallow=True),"缺少边界"),
        ("模拟冒充实操 / Simulation as practice",lambda:lesson(practical=True),"已约定实操"),
        ("迁移 / Transfer",lambda:transfer("书架","独立完成"),None),
        ("原场景 / Same scenario",lambda:transfer("球箱","独立完成"),"改变任务条件"),
        ("提示后冒充独立 / Hinted answer",lambda:transfer("书架","提示后完成"),"独立作答"),
        ("复述矛盾 / Unresolved contradiction",lambda:conflict(False),"单独补述"),
        ("补述澄清 / Resolved contradiction",lambda:conflict(True),None),
        ("业务证据齐全 / Full task evidence",lambda:evidence(True),None),
        ("缺业务证据 / Missing task evidence",lambda:evidence(False),"证据须引用"),
    ]
    report = []
    for name, run, expected in cases:
        error = None
        try:
            run()
        except ValueError as exc:
            error = str(exc)
        ok = error is None if expected is None else bool(error and expected in error)
        report.append({"案例":name,"预期拒绝原因":expected,"实际拒绝原因":error,"符合预期":ok})
    return {"符合预期":sum(row["符合预期"] for row in report),"总数":len(report),"明细":report}


if __name__ == "__main__":
    result = evaluate()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(result["符合预期"] != result["总数"])
