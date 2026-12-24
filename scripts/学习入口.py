"""无需 Node.js 的单次入口。One request per process, using only Python."""
import argparse
import json
from pathlib import Path
import sys

from 学习会话 import execute
from 学习基础 import conversation_token, require


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--对话标识", "--thread", dest="thread", help="稳定的原始标识 / Stable thread ID")
    parser.add_argument("--工作区", "--workspace", dest="root", type=Path, default=Path.cwd())
    parser.add_argument("--请求", "--request", dest="source", help="UTF-8 JSON 文件或 - / File or - for stdin")
    parser.add_argument("--已读阶段", "--seen-stage", dest="seen", type=int, choices=range(9))
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    require(root.is_dir(), "工作区必须是目录 / Expected a workspace directory")
    request = {"操作": "读取"}
    if args.source is not None:
        raw = sys.stdin.buffer.read() if args.source == "-" else Path(args.source).read_bytes()
        request = json.loads(raw.decode("utf-8-sig"))
    require(isinstance(request, dict), "请求必须是 JSON 对象 / Expected a JSON object")
    if args.seen is not None:
        request["已读阶段"] = args.seen
    seen = request.get("已读阶段", 0)
    require(type(seen) is int and 0 <= seen <= 8, "已读阶段须为 0 至 8 / Expected stage 0–8")
    return execute(request, root, conversation_token(args.thread))


if __name__ == "__main__":
    try:
        result = main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(json.dumps({"错误": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
