"""只使用临时目录与模拟消息。Synthetic fixtures in temporary workspaces."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import 状态与阶段门禁 as gate
import 学习会话 as session
import 题包隔离 as pack


class Portability(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.thread = gate.conversation_token("demo:session")
        self.cli = [sys.executable, "-B", "-S", "-X", "utf8", str(SCRIPTS / "学习入口.py"),
                    "--thread", "demo:session", "--workspace", str(self.root)]

    def call(self, *args, request=None, error=False):
        env = dict(os.environ, PATH="")
        for key in ("CODEX_THREAD_ID", "PERSONAL_LEARNING_VISIBLE_TRANSCRIPT", "CODEX_HOME"):
            env.pop(key, None)
        proc = subprocess.run(self.cli + list(args), input=json.dumps(request), cwd=self.root,
                              env=env, encoding="utf8", capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, int(error), proc.stderr)
        return json.loads(proc.stderr if error else proc.stdout)

    def test_python_only(self):
        first = self.call()
        self.assertEqual(first["阶段"], 1)
        self.assertIn("阶段参考", first)
        self.assertNotIn("阶段说明", self.call("--已读阶段", "1"))
        self.assertEqual(first, self.call("--seen-stage", "0"))
        write = {"操作":"记录","数据":{"版本":0,"下一步":"模拟续学","待答":"目标是什么？"}}
        self.assertEqual(self.call("--请求", "-", request=write)["版本"], 1)
        self.assertIn("错误", self.call("--request", "-", request=write, error=True))
        self.assertEqual(self.call()["当前位置"]["待答"], "目标是什么？")
        req = self.root / "核对.json"
        req.write_text('{"操作":"读取","完整":true}', encoding="utf-8-sig")
        self.assertEqual(self.call("--request", str(req)), gate.dispatch(
            self.root, self.thread, {"操作":"读取"}))

    def test_sqlite_and_conflict(self):
        path = gate.state_path(self.root, self.thread)
        state = gate.new_state(self.thread)
        state["版本"] = 7
        state.pop("质量版本")
        with patch.object(gate, "FAST_SESSION", True), gate.state_lock(path):
            gate.save_state(path, state)
        self.assertEqual(self.call()["版本"], 7)
        self.assertNotIn("知识范围与教学验收", self.call()["阶段参考"])
        path.write_text("{}", encoding="utf8")
        self.assertIn("两份", self.call(error=True)["错误"])

    def test_host_export(self):
        path = self.root / "messages.json"
        data = {"对话标识":"demo:session","可见消息":[
            {"编号":"a","角色":"assistant","正文":"目标"},
            {"编号":"u","角色":"user","正文":"确认"}]}
        with patch.dict(os.environ, {"PERSONAL_LEARNING_VISIBLE_TRANSCRIPT":str(path)}, clear=True):
            def confirm():
                path.write_text(json.dumps(data), encoding="utf8")
                return pack.visible_confirmation(self.thread, "目标", "确认", gate)
            self.assertEqual(confirm(), ("a","u"))
            data["可见消息"].reverse()
            self.assertIsNone(confirm())
            data["对话标识"] = "demo:other"
            with self.assertRaises(ValueError):
                confirm()
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            list(pack.visible_messages(self.thread, gate))

    def test_codex_log(self):
        thread = "12345678-1234-4234-8234-123456789abc"
        folder = self.root / "sessions"
        folder.mkdir()
        log = folder / f"rollout-test-{thread}.jsonl"
        rows = [{"type":"session_meta","payload":{"id":thread}}]
        for phase in ("analysis", "final_answer"):
            rows.append({"type":"response_item","payload":{"type":"message","role":"assistant",
                         "status":"completed","phase":phase,"id":phase,
                         "content":[{"type":"output_text","text":"模拟展示"}]}})
        log.write_text("\n".join(map(json.dumps, rows)), encoding="utf8")
        with patch.dict(os.environ, {"CODEX_THREAD_ID":thread,"CODEX_HOME":str(self.root)}, clear=True):
            self.assertEqual(gate.conversation_token(None), thread)
            self.assertEqual(list(pack.visible_messages(thread, gate)),
                             [("final_answer","assistant","模拟展示")])

    def test_material_changes(self):
        result = {"阶段":4,"版本":1,"当前单元":"U","当前位置":{"待答":"继续？"},
                  "已确认目标":{"目标任务":"任务"*120},"当前单元详情":{"内容":"材料"*120}}
        req = {"操作":"读取","已读阶段":4,"已显示资料":True}
        import copy
        with patch.object(session, "execute", side_effect=lambda *args: copy.deepcopy(result)):
            _, cache = session.pipe_response(req,self.root,self.thread,None)
            repeat, cache = session.pipe_response(req,self.root,self.thread,cache)
            self.assertNotIn("当前单元详情", repeat["结果"])
            self.assertNotIn("已确认目标", repeat["结果"])
            self.assertEqual(repeat["结果"]["当前位置"], result["当前位置"])
            result["当前单元详情"]["内容"] += "更新"
            changed, _ = session.pipe_response(req,self.root,self.thread,cache)
            self.assertEqual(changed["结果"]["当前单元详情"],result["当前单元详情"])
            full, _ = session.pipe_response(dict(req, 已读阶段=0),self.root,self.thread,cache)
            self.assertEqual(full["结果"], result)
