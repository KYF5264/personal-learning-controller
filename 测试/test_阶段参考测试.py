"""核对普通会话、命令行和参考原文。使用临时工作区，不读写个人进度。"""
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
REFS = SKILL / "references"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
import 学习会话 as session
import 阶段参考 as refs


class StageReferences(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def read(self, stage, quality=True, **options):
        info = session.gate.stage_info(stage)
        stored = {"阶段": stage, "当前阶段": info, "阶段记录": {}, "单元进度": {}}
        if quality:
            stored["质量版本"] = 1
        with patch.object(session.gate, "dispatch", return_value=stored.copy()):
            return session.execute(dict(操作="读取", **options), self.root, "模拟")

    def test_all_stages(self):
        source = (REFS / "知识范围与教学验收.md").read_text("utf8")
        blocks = re.split(r"(?m)(?=^## [1-8] )", source)
        state = (REFS / "状态与交接.md").read_text("utf8")
        labels = ["起点小测", "阶梯交接", "单元交接", "主题检验", "主题速查表", "费曼复述", "路线收尾"]
        for n in range(1, 9):
            with self.subTest(stage=n):
                obj = self.read(n)
                self.assertEqual(obj["阶段说明"], Path(obj["当前阶段"]["入口"]).read_text("utf8"))
                data = obj["阶段参考"]
                self.assertEqual(data["知识范围与教学验收"], (blocks[0] + blocks[n]).rstrip())
                text = data["状态与交接"]
                self.assertTrue(text.startswith(state.split("## 接入字段")[0].rstrip()))
                for i, label in enumerate(labels, 2):
                    self.assertEqual(bool(re.search(r"(?m)^#{3,4} " + label + "$", text)), i == n)
                self.assertEqual("#### 暂停与恢复复核" in text, n in (5, 7))
                for doc in data.values():
                    for link in re.findall(r"\]\(([^)#]+\.md)", doc):
                        self.assertTrue((Path(data["链接基准目录"]) / link).is_file())
                self.assertNotIn("知识范围与教学验收", self.read(n, False)["阶段参考"])
                self.assertNotIn("阶段参考", self.read(n, 已读阶段=n))
                self.assertEqual(data, self.read(n, 已读阶段=0)["阶段参考"])
                if n > 1:
                    changed = self.read(n, 已读阶段=n-1)["阶段参考"]
                    self.assertNotIn("## 调用方式", changed["状态与交接"])
                    self.assertEqual(changed["知识范围与教学验收"], data["知识范围与教学验收"])
                    self.assertTrue(text.endswith(changed["状态与交接"]))

    def test_isolation(self):
        for options in [{"完整": True}, *({"视图": v} for v in session.gate.VIEWS)]:
            with patch.object(refs, "stage_references", side_effect=AssertionError):
                result = self.read(4, **options)
            self.assertNotIn("阶段参考", result)
            self.assertNotIn("阶段说明", result)

    def test_cli(self):
        for n in range(1, 9):
            for new in (False, True):
                cmd = [sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "阶段参考.py"), str(n)]
                if new:
                    cmd.append("--新版")
                text = subprocess.check_output(cmd, cwd=self.root, encoding="utf8")
                self.assertEqual(text.rstrip(), "\n\n".join(self.read(n, new)["阶段参考"].values()))

    def test_invalid_reference(self):
        shutil.copytree(REFS, self.root / "references")
        folder = self.root / "references"
        file = folder / "知识范围与教学验收.md"
        original = file.read_text("utf8")
        for bad in [original.split("## 8 ")[0], original + "\n## 2 重复\n内容",
                    original + "\n```json", original.split("## 8 ")[0] + "## 8 空白\n"]:
            file.write_text(bad, "utf8")
            with self.assertRaises(ValueError):
                refs.stage_references(folder, 8, True)
        file.unlink()
        self.assertNotIn("知识范围与教学验收", refs.stage_references(folder, 4, False))
        with patch.object(refs, "stage_references", side_effect=OSError("缺少参考文件")):
            result = self.read(4)
            self.assertIn("阶段入口错误", result)
            self.assertNotIn("阶段说明", result)
        self.assertIn("阶段参考", self.read(4))

    def test_real_session(self):
        thread = session.gate.conversation_token("隔离的阶段参考测试")
        def call(**options):
            return session.execute(dict(操作="读取", **options), self.root, thread)
        first = call()
        other = call(已读阶段=1)
        self.assertIn("阶段参考", first)
        self.assertEqual({k: v for k, v in first.items() if k not in ("阶段参考", "阶段说明")}, other)
        self.assertEqual(first, call(已读阶段=0))


if __name__ == "__main__":
    unittest.main()
