"""用临时进度和模拟宿主消息检查确认流程。"""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import 学习会话 as session
import 状态与阶段门禁 as gate
import 题包隔离 as pack
from 目标与阶梯 import confirmation_decision


class Confirmation(unittest.TestCase):
    def test_decisions(self):
        for stage in (1, 3):
            for reply in ("好的，我再考虑一下", "好，先让我想想", "可以，这个还需要考虑",
                          "OK, I disagree", "OK, I'm not sure", "Yes, maybe later",
                          "好，今天先不学", "好的，我再看看", "确认，等我决定", "我只同意第一条",
                          "确认。我撤回刚才的确认", "好，我还没同意", "确认。先改一下第三项",
                          "确认，我要再想想", "OK, not now", "Yes, I need more time"):
                with self.subTest(stage=stage, reply=reply):
                    self.assertFalse(gate.explicit_confirmation(reply, stage))
            for reply in ("确认", "确认，开始讲吧。", "我同意这份计划", "I agree with this plan.",
                          "确认。这正是我要学的。", "I confirm. This is for my current project.",
                          "Yes, that works.", "Yes, let's follow it.", "同意，就按这份学。"):
                with self.subTest(stage=stage, reply=reply):
                    self.assertTrue(gate.explicit_confirmation(reply, stage))

    def test_three_way(self):
        for reply, expected in [("好，先让我想想","需要澄清"), ("OK, I disagree","明确拒绝"),
                                ("不同意","明确拒绝"), ("No","明确拒绝"), ("确认","明确同意")]:
            self.assertEqual(confirmation_decision(reply, 1), expected)

    def test_gate(self):
        goal = dict(学习对象="模拟分类", 用途="整理玩具", 目标类型="理解型",
                    要解决的问题="如何分组", 目标任务="解释颜色分类", 验收依据=["解释同色归组的原因"])
        work = dict(目标=goal, 范围复查=dict(对照基准="模拟规则", 资料目录={"第一课":["分组"]},
                    查漏结果="覆盖颜色", 范围理由="先学按颜色分"),
                    知识地图={"分组":dict(范围="本次", 深度="理解", 出处="模拟题", 依据="按颜色分组")})
        with TemporaryDirectory() as root:
            def call(op, **data):
                return session.execute({"操作":op,"数据":data}, Path(root), "demo")

            shown = call("记录", 版本=0, 交接=work, 展示=True, 待答="确认学习目标吗？")
            for reply in ("好的，我再考虑一下", "OK, I disagree", "我同意这份计划"):
                messages = [("1","assistant",shown["展示消息"]), ("2","user",reply)]
                with patch.object(pack, "visible_messages", return_value=messages):
                    def confirm():
                        return call("记录并推进", 版本=1, 作答=[dict(编号="a",原文=reply)], 确认="a", 待答=None)
                    if reply == "我同意这份计划":
                        self.assertEqual(confirm()["阶段"], 2)
                    else:
                        with self.assertRaises(ValueError):
                            confirm()
                        current = call("读取")
                        self.assertEqual(current["阶段"], 1)
                        self.assertEqual(current["版本"], 1)
                        self.assertEqual(current["当前位置"]["待答"], "确认学习目标吗？")
