"""检查公开文档和模拟样例。Check public links and the worked example."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import 状态与阶段门禁 as gate


class Publication(unittest.TestCase):
    def test_links(self):
        for path in ROOT.rglob("*.md"):
            for url in re.findall(r"\]\(([^)]+)\)", path.read_text("utf8")):
                if "://" not in url and not url.startswith("#"):
                    self.assertTrue((path.parent / url.split("#")[0]).is_file(), (path, url))

    def test_sheet(self):
        gate.validate_sheet_markdown((ROOT / "示例/02_主题速查表_分组汇总.md").read_text("utf8"))

    def test_lesson(self):
        notes = (ROOT / "示例/04_完整学习笔记.md").read_text("utf8")
        code, expected = re.findall(r"```(?:python|text)\n(.*?)```", notes, re.S)
        checks = """
assert group_sales(rows, 0) == {'A':17, 'B':8}
assert group_sales(rows, 1) == {'X':20, 'Y':5}
assert group_sales([], 1) == {}
assert sum(group_sales(rows, 1).values()) == sum(row[2] for row in rows) == 25
"""
        self.assertEqual(subprocess.check_output(
            [sys.executable, "-I", "-S", "-c", code + checks],
            encoding="utf8", timeout=10), expected)
