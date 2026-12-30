from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import 状态与阶段门禁 as gate


class Learning(unittest.TestCase):
    def test_baseline_requires_two_kinds_of_evidence(self):
        first = dict(原文="4", 阶段=2, 题型="首题", 考点="加法", 表现="独立完成", 记录版本=2)
        state = {"作答": {"答1": first}}
        evidence = dict(讲清=["答1"], 变化=["答1"])
        item = dict(首题=dict(作答=["答1"], 判断="答对"), 已掌握=["整数加法"], 具体缺口=[], 掌握证据=evidence)
        work = dict(能力清单=[dict(编号="加法", 能力="整数加法", 与目标的关系="基础运算")],
                    清单已展示=True, 题包编号="测试", 逐项={"加法": item})
        def step():
            return gate.baseline_position(state, work)["步骤"]
        self.assertNotEqual(step(), "展示或交接小测结论")
        state["作答"]["答2"] = dict(first, 题型="讲清", 原文="把两个数量合起来", 记录版本=3)
        state["作答"]["答3"] = dict(first, 题型="变化", 原文="三只加两只是五只", 记录版本=4)
        evidence.update(讲清=["答2"], 变化=["答3"])
        self.assertEqual(step(), "展示或交接小测结论")
        state["作答"]["答3"]["考点"] = "减法"
        self.assertNotEqual(step(), "展示或交接小测结论")

    def test_thread_identity(self):
        token = gate.conversation_token
        a = "1234567890123456-7890123456789012"
        b = "123456789012345-67890123456789012"
        self.assertNotEqual(token(a), token(b))
        canonical = "12345678-9012-3456-7890-123456789012"
        self.assertEqual(token(canonical), canonical)
        self.assertNotEqual(token(a), canonical)


if __name__ == "__main__":
    unittest.main()
