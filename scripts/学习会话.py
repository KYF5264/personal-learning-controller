"""一条管道绑定一个工作区和对话。每行一个请求，逐条提交，失败不重试。"""
import json
from pathlib import Path
import sys

import 状态与阶段门禁 as gate
import 题包隔离 as pack

def execute(request, root, thread):
    root = Path(root)
    op = request["操作"]
    gate.require(set(request) <= {"操作", "数据", "视图", "作答编号", "主题编号", "完整", "已读阶段"}, "未知请求字段")
    advance = op == "记录并推进"
    args = {"操作": "记录" if advance else op, "数据": request.get("数据")}
    if op == "接答":
        data = args["数据"]
        gate.require(isinstance(data, dict) and set(data) <=
                     {"版本", "当前单元", "原题", "作答", "待答", "下一步", "单元", "交接"},
                     "接答只支持单元普通答题")
        gate.require(isinstance(data.get("作答"), list) and len(data["作答"]) == 1
                     and "待答" in data and set(data.get("单元", {})) <= {"步进", "理解作答"}
                     and set(data.get("交接", {})) <= {"当前练习"}, "请用普通记录处理复杂操作")
        payload = data.copy()
        args = {"操作": "记录", "数据": payload,
                "接答核对": (payload.pop("当前单元", None), payload.pop("原题", None))}
    if view := request.get("视图"):
        gate.require(op == "读取" and view in gate.VIEWS, "读取视图无效")
        args[view] = True
    if op in pack.OPERATIONS:
        args.update(输入="-", 作答编号=request.get("作答编号"), 主题编号=request.get("主题编号"))
        return pack.dispatch(root, thread, args)
    gate.require(not {"作答编号", "主题编号"}.intersection(request), "仅题包或速查表支持此参数")
    gate.require(args["操作"] in gate.OPERATIONS, "操作无效")
    result = gate.dispatch(root, thread, args)
    if advance:
        # 与分开调用相同，记录先落盘。推进拒绝时保留记录和最新版本。
        if result["当前位置"].get("待答") or request["数据"].get("展示") or result.get("范围展示消息"):
            result["未推进"] = "已保存，先完成展示或等待答复"
        else:
            try:
                result = gate.dispatch(root, thread, {"操作":"推进", "数据":{"版本":result["版本"]}})
            except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
                result["未推进"] = str(error)
    if view or request.get("完整"):
        return result
    # 仅压缩普通响应。独立材料及原始作答不拼入其他内容。
    current = result.get("单元进度", {}).get(result.get("当前单元"))
    for key in ("阶段记录", "单元进度"):
        result.pop(key, None)
    if result.get("当前单元") is not None:
        # 当前位置之外，教学仍需当前单元的验收与练习记录。
        result["本单元进度"] = current
    if request.get("已读阶段") != result["阶段"]:
        try:
            from 阶段参考 import stage_references
            entry = Path(result["当前阶段"]["入口"])
            instructions = entry.read_text(encoding="utf8")
            result["阶段参考"] = stage_references(
                entry.parent.parent, result["阶段"], result.get("质量版本") == 1,
                common=not request.get("已读阶段"))
            result["阶段说明"] = instructions
        except (OSError, ValueError, ImportError) as error:
            result["阶段入口错误"] = str(error)
    return result


MATERIALS = (
    ("", "已确认知识地图"), ("", "已确认目标"), ("", "当前单元详情"),
    ("主题检验输入", "单元学习记录"), ("主题检验输入", "主题"),
    ("速查表输入", "单元学习记录"), ("速查表输入", "主题"),
    ("复述输入", "单元学习记录"), ("复述输入", "主题"),
)


def pipe_response(request, root, thread, previous):
    # 仅参与新协议的管道使用。先按原流程读写、验收，再比较实际返回内容。
    shown = request.get("已显示资料")
    if type(shown) is bool:
        request = request.copy()
        del request["已显示资料"]
    result = execute(request, root, thread)
    response = {"结果": result}
    if (type(shown) is not bool or request.get("完整") or request.get("视图")
            or request["操作"] not in ("读取", "记录", "接答", "推进", "记录并推进")
            or result.get("阶段入口错误") or result.get("未推进") or result.get("范围展示消息")):
        return response, None

    scope = tuple(result.get(k) for k in ("阶段", "当前主题", "当前单元", "质量版本"))
    version = result["版本"]
    # 写操作和上次显示的版本衔接时仍逐字段比对。外部推进或切换单元后重发。
    base_version = version if request["操作"] == "读取" else request["数据"]["版本"]
    reuse = (shown and previous and previous[:2] == (scope, base_version)
             and request.get("已读阶段") == result["阶段"])
    snapshot = {}
    # 只对已展示的教学材料做差量传输。待答、展示凭证与验收结果每次完整返回。
    for parent, key in MATERIALS:
        fields = result.get(parent) if parent else result
        if not fields or key not in fields:
            continue
        path = f"{parent}.{key}" if parent else key
        encoded = json.dumps(fields[key], ensure_ascii=False, separators=(",", ":"))
        if key not in ("已确认知识地图", "单元学习记录") and len(encoded) < 128:
            continue
        snapshot[path] = encoded
        if reuse and previous[2].get(path) == snapshot[path]:
            del fields[key]
    if snapshot:
        # 路径只来自上述固定字段。缺少值表示从同一管道上一份快照还原。
        response["资料路径"] = list(snapshot)
    return response, (scope, version, snapshot)


if __name__ == "__main__":
    gate.FAST_SESSION = True
    root = Path.cwd().resolve()
    thread = gate.conversation_token(sys.argv[1])
    previous = None
    for line in sys.stdin.buffer:
        try:
            response, previous = pipe_response(json.loads(line), root, thread, previous)
        except (Exception, SystemExit) as error:
            previous = None
            response = {"错误": str(error)}
        print(json.dumps(response, ensure_ascii=False, separators=(",", ":")), flush=True)
