"""仅用模拟作答与临时档案。Synthetic evidence in temporary profiles."""
from datetime import date, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import 状态与阶段门禁 as gate
import 复习 as review
import 教学评测 as benchmark


def fixture(thread, mark):
    s = gate.new_state(gate.conversation_token(thread))
    point = "分组"
    standard = "按颜色分类"
    unit = {"编号":"U","小目标":"分类","知识点":[point],"完成标准":[standard],"逐点标准":{point:standard}}
    plan = {"层级":[{"主题":[{"编号":"T","单元":[unit]}]}]}
    spec = {"范围":"本次","深度":"理解","出处":"模拟题面"}
    s["阶段"] = 5
    s["阶段记录"] = {'["1"]':{"交接":{"目标":{"学习对象":"分类"},"知识地图":{point:spec}}},
                     '["3"]':{"交接":{"学习阶梯":plan}}}
    refs = []
    checks = []
    for key, text in [("A","按颜色分组"),("B","蓝球归蓝组")]:
        s["作答"][key] = {"编号":key,"阶段":4,"单元":"U","原文":text,"表现":mark}
        ref = {"作答":key,"原文片段":text}
        refs.append(ref)
        checks.append({"引用":ref,"判断":"支持","题面来源":"作答自含","题面依据":text,"说明":"核对分组"})
    part = {"标准片段":standard,"证据":refs,"核对":"颜色一致"}
    progress = {"已达标":True,"验收":{standard:{"讲清":"A","变化":"B","覆盖":[part]}}}
    digest = gate.unit_review_digest(unit,progress)
    progress["证据核验"] = {"摘要":digest,"逐项核对":{standard:{"结论":"通过","说明":"核对原答"}}}
    counter = {"标准片段":standard,"结论":"通过","反例检查":"检查混色","证据核对":checks}
    progress["反证核验"] = {"摘要":digest,"逐项核对":{standard:[counter]}}
    s["单元进度"]["U"] = progress
    return s


class Review(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.today = date(2026, 2, 27)

    def save(self, thread="a", mark="提示后完成", db=False):
        self.state = fixture(thread, mark)
        self.path = gate.state_path(self.root, self.state["对话标识"])
        with patch.object(gate, "FAST_SESSION", db), gate.state_lock(self.path):
            gate.save_state(self.path, self.state)

    def call(self, action, data=None, thread=None):
        return review.run(self.root,"测试",action,thread=thread,data=data,today=self.today)

    def ask(self, mode="薄弱", question="换成红球呢？"):
        key = self.call("status")["记录"][0]["编号"]
        return self.call("ask",{"模式":mode,"编号":key,"题面":question,"条件变化":"球的颜色","出处":"模拟题"})["待答"]

    def answer(self, task, mark="独立完成"):
        return self.call("grade",{"题号":task["题号"],"表现":mark,"原答":"按颜色分类，红球归红组",
                    "讲清片段":"按颜色分类","迁移片段":"红球归红组","核对依据":"模拟颜色","反馈":"核对同色"})

    def test_opt_in_and_no_schedule(self):
        self.assertFalse(self.call("status")["已开启"])
        self.assertFalse(list(self.root.iterdir()))
        self.save()
        before = self.path.read_bytes()
        self.assertEqual(self.call("enable",thread="a")["间隔"],[])
        self.today += timedelta(days=500)
        self.assertIsNone(self.call("due")["下一项"])
        self.assertEqual(self.call("weak")["下一项"]["知识点"],"分组")
        task = self.ask()
        self.assertEqual(self.call("status")["待答"],task)
        self.assertIsNone(self.answer(task)["本次"]["到期日"])
        self.assertIsNone(self.call("weak")["下一项"])
        history = self.call("history", {"编号":task["编号"]})["历史"]
        self.assertEqual(history[0]["表现"], "独立完成")
        self.assertNotIn("原答", history[0])
        self.assertEqual(self.path.read_bytes(),before)

    def test_profile_isolation_and_sources(self):
        self.save()
        self.call("开启",thread="a")
        self.save("b","独立完成",True)
        self.assertEqual(self.call("status")["知识点数"],1)
        for _ in range(2):
            self.assertEqual(self.call("join",thread="b")["知识点数"],2)
        self.assertFalse(review.run(self.root,"另一档案","status")["已开启"])
        self.assertFalse(self.call("disable")["已开启"])
        self.assertFalse(self.call("weak")["已开启"])
        self.assertEqual(self.call("resume")["薄弱数"],1)

    def test_explicit_dates_only(self):
        self.save()
        self.call("enable",thread="a")
        self.call("schedule",{"间隔":[2,5]})
        self.assertIsNone(self.call("due")["下一项"])
        self.today += timedelta(days=2)
        task = self.ask("到期")
        self.assertEqual(self.answer(task)["本次"]["到期日"],"2026-03-06")
        self.today += timedelta(days=5)
        self.assertIsNone(self.answer(self.ask("到期","黄色怎么分？"))["本次"]["到期日"])
        self.call("schedule",{"间隔":[2]})
        self.call("schedule",{"间隔":[]})
        self.assertIsNone(self.call("status")["记录"][0]["到期日"])
        for bad in ([False],[-1],[0],None,"2"):
            with self.assertRaises(ValueError):
                self.call("schedule",{"间隔":bad})

    def test_no_false_credit(self):
        self.save()
        self.call("enable",thread="a")
        task = self.ask()
        with self.assertRaises(ValueError):
            self.ask()
        with self.assertRaises(ValueError):
            self.call("grade",dict(题号=task["题号"],表现="独立完成",原答="正确",反馈="模拟反馈",核对依据="题面"))
        result = self.answer(task,"仍有困难")
        self.assertEqual(result["薄弱数"],1)
        self.assertIsNone(result["本次"]["到期日"])
        with self.assertRaises(ValueError):
            self.answer(task)
        with self.assertRaises(ValueError):
            self.ask()
        task = self.ask("自选","绿色怎么分？")
        self.assertIsNone(self.call("cancel",{"题号":task["题号"]})["待答"])

    def test_reject_empty_or_overlapping_evidence(self):
        self.save()
        self.call("enable", thread="a")
        task = self.ask()
        for answer, why, change in [
            ("我不知道", "我不", "知道"),
            ("我不清楚。", "我不", "清楚"),
            ("I don’t know.", "I don’t", "know"),
            ("不知道怎么分组", "不知道", "怎么分组"),
            ("按颜色分组", "按颜色", "颜色分组"),
            ("按颜色，按颜色。", "按颜色", "按颜色。"),
            ("好，好的。", "好", "好的"),
            ("按颜色分类，好的", "按颜色分类", "好的"),
            ("按颜色分类，我不会做", "按颜色分类", "我不会做"),
        ]:
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                self.call("grade", dict(题号=task["题号"], 表现="独立完成", 原答=answer,
                          讲清片段=why, 迁移片段=change, 核对依据="颜色", 反馈="核对颜色"))
        current = self.call("status")
        self.assertEqual(current["待答"], task)
        self.assertEqual(current["薄弱数"], 1)
        self.assertEqual(current["记录"][0]["复习次数"], 0)
        self.assertEqual(self.answer(task)["薄弱数"], 0)

    def test_quote_order_and_negation(self):
        review.check_quotes(dict(原答="结果为0，不会覆盖原数据。", 讲清片段="不会覆盖原数据", 迁移片段="0"))
        review.check_quotes(dict(原答="Keep both rows. The total is 8.", 讲清片段="Keep both rows", 迁移片段="8"))

    def test_invalidated_evidence(self):
        self.save()
        self.call("enable",thread="a")
        task = self.ask()
        self.state["单元进度"]["U"]["反证核验"]["摘要"] = "不符"
        gate.save_state(self.path,self.state)
        self.assertFalse(self.call("status")["待答有效"])
        with self.assertRaises(ValueError):
            self.answer(task)
        self.assertEqual(self.call("cancel",{"题号":task["题号"]})["知识点数"],0)

    def test_exclusions(self):
        for field in ("已放弃","降级","旧版","范围草案"):
            s = fixture("a","独立完成")
            if field == "已放弃":
                s["单元进度"]["U"]["已放弃"] = True
            elif field == "降级":
                s["掌握状态"]["分组"] = "待补学"
            elif field == "旧版":
                s.pop("质量版本")
            else:
                s["范围草案"] = {"修改":True}
            self.assertFalse(list(review.candidates(s,self.root)))

    def test_same_day_rotation(self):
        for thread in "abc":
            self.save(thread)
            self.call("enable" if thread == "a" else "join", thread=thread)
        order = []
        for n in range(6):
            point = self.call("weak")["下一项"]
            self.assertEqual(point, self.call("weak")["下一项"])
            order.append(point["编号"])
            task = self.call("ask", dict(模式="薄弱",编号=point["编号"],题面=f"模拟变化{n}？",
                                        条件变化="颜色",出处="模拟题"))["待答"]
            result = self.answer(task,"仍有困难")
            self.assertEqual(result["本次"]["建议补讲"], n >= 3)
            self.assertEqual(result["到期数"], 0)
        self.assertEqual(len(set(order[:3])), 3)
        self.assertEqual(order[:3], order[3:])
        task = self.call("ask",dict(模式="自选",编号=order[-1],题面="自主选择？",条件变化="颜色",出处="模拟题"))["待答"]
        self.assertFalse(self.answer(task)["本次"]["建议补讲"])

    def test_legacy_order_and_due(self):
        self.save()
        self.call("enable",thread="a")
        self.save("b")
        self.call("join",thread="b")
        profile = review.profile_path(self.root,"测试")
        import json
        old = json.loads(profile.read_text("utf8"))
        first, second = old["卡片"].values()
        for card, day in [(first,"2026-02-26"),(second,"2026-02-23")]:
            card["历史"] = [dict(日期=day,表现="仍有困难",题面="旧题",反馈="旧反馈")]
            card["表现"] = "仍有困难"
        gate.save_state(profile,old)
        self.assertEqual(self.call("weak")["下一项"]["编号"],second["编号"])
        self.call("schedule", {"间隔":[2]})
        self.assertIsNone(self.call("due")["下一项"])
        self.today += timedelta(days=2)
        self.assertIn(self.call("due")["下一项"]["编号"],old["卡片"])

    def test_conflict_while_pending_and_recovery(self):
        self.save()
        original = self.path.read_bytes()
        conflict = self.path.with_suffix(".sqlite3")
        self.call("enable",thread="a")
        task = self.ask()
        self.save("b",db=True)
        self.call("join",thread="b")
        conflict.write_bytes(b"simulated conflict")
        status = self.call("weak")
        self.assertEqual(status["知识点数"],1)
        self.assertEqual(status["暂存待答数"],1)
        self.assertIn("冲突", status["异常来源"][0]["原因"])
        self.assertIsNone(status["待答"])
        with self.assertRaises(ValueError):
            self.answer(task)
        other = self.ask()
        self.assertNotEqual(task["编号"],other["编号"])
        self.assertEqual(conflict.read_bytes(),b"simulated conflict")
        conflict.unlink()
        self.assertEqual(self.call("status")["待答"],other)
        self.assertEqual(self.answer(other)["待答"],task)
        self.assertEqual(self.answer(task)["薄弱数"],0)
        self.assertEqual(conflict.with_suffix(".json").read_bytes(),original)

    def test_bad_or_missing_source(self):
        self.save()
        path = self.path
        original = path.read_bytes()
        self.call("enable",thread="a")
        self.answer(self.ask(),"仍有困难")
        self.save("b")
        self.call("join",thread="b")
        for bad in (None,b"{bad",b"{}"):
            if bad is None:
                path.unlink()
            else:
                path.write_bytes(bad)
            result = self.call("status")
            self.assertEqual(len(result["异常来源"]),1)
            self.assertEqual(len(result["记录"]),1)
            self.assertEqual(result["记录"][0]["复习次数"],0)
        path.write_bytes(original)
        result = self.call("status")
        self.assertEqual(result["异常来源"],[])
        self.assertEqual(sum(row["复习次数"] for row in result["记录"]),1)

    def test_all_offline_is_not_mastery(self):
        self.save(db=True)
        self.call("enable",thread="a")
        db = self.path.with_suffix(".sqlite3")
        db.write_bytes(b"not a database")
        result = self.call("weak")
        self.assertEqual(result["可用对话数"],0)
        self.assertIsNone(result["下一项"])
        self.assertTrue(result["异常来源"])
        self.assertEqual(db.read_bytes(),b"not a database")

    def test_partial_source_and_permissions(self):
        self.save()
        self.call("enable",thread="a")
        self.save("b")
        self.call("join",thread="b")
        original = review.candidates

        def broken(state, root):
            yield from original(state, root)
            if state["对话标识"] == gate.conversation_token("a"):
                raise KeyError("模拟缺少后续知识点")

        with patch.object(review,"candidates",broken):
            result = self.call("status")
            self.assertEqual(result["知识点数"],1)
            self.assertEqual(result["异常来源"][0]["序号"],1)
        with patch.object(gate,"read_state",side_effect=PermissionError("private path")):
            result = self.call("status")
            self.assertEqual(result["可用对话数"],0)
            self.assertNotIn("private path",str(result))
        self.assertEqual(self.call("status")["知识点数"],2)

    def test_held_question_requires_current_evidence(self):
        self.save()
        self.call("enable",thread="a")
        task = self.ask()
        self.path.unlink()
        self.assertEqual(self.call("status")["暂存待答数"],1)
        self.assertEqual(self.call("disable"),{"已开启":False})
        self.state["单元进度"]["U"]["已放弃"] = True
        gate.save_state(self.path,self.state)
        res = self.call("resume")
        self.assertEqual(res["待答"],task)
        self.assertFalse(res["待答有效"])
        with self.assertRaises(ValueError):
            self.answer(task)
        self.assertIsNone(self.call("cancel",{"题号":task["题号"]})["待答"])

    def test_profile_error_is_not_a_source_error(self):
        self.save()
        self.call("enable",thread="a")
        profile = review.profile_path(self.root,"测试")
        before = profile.read_bytes()
        with patch.object(gate,"save_state",side_effect=OSError("write failure")):
            with self.assertRaises(OSError):
                self.call("status")
        self.assertEqual(profile.read_bytes(),before)
        profile.write_bytes(b"not JSON")
        with self.assertRaises(ValueError):
            self.call("status")
        self.assertEqual(profile.read_bytes(),b"not JSON")

    def test_quality_benchmark(self):
        result = benchmark.evaluate()
        self.assertEqual(result["总数"],10)
        self.assertEqual(result["符合预期"],10,result)
