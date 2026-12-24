"""用临时学习进度对照原始管道、快速入口的返回对象与实际展示内容。"""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from copy import deepcopy

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import 状态与阶段门禁 as gate
import 学习会话 as session


JS = r"""
import {pathToFileURL} from "node:url"
import {inspect} from "node:util"
import assert from "node:assert/strict"
import fs from "node:fs"
const [file, state, field] = process.argv.slice(1)
const {创建会话} = await import(pathToFileURL(file))
const open = () => 创建会话(process.cwd(), "复用模拟")
const read = open()
const show = value => inspect(value,{depth:null, maxStringLength:null})
const plain = value => JSON.parse(JSON.stringify(value))
const first = await read()
assert.ok(!first.错误,first.错误)
const second = await read() // 上一次未展示，不应省略
const base = plain(second)
assert.ok(show(second).includes("地图原文") && show(second).includes("成果原文"))
second.已确认知识地图.知识.说明 = "调用者改动"
second[field].单元学习记录.U.成果 = "调用者改动"
const repeated = await read()
assert.deepEqual(repeated,base)
assert.deepEqual(plain(repeated),base)
assert.equal(repeated[field].单元学习记录.U.成果,"成果原文")
assert.ok(!show(repeated).includes("长目标示例") && !show(repeated).includes("长主题示例"))
assert.ok(repeated.已确认目标.用途.includes("长目标示例") && repeated[field].主题.名称.includes("长主题示例"))
assert.ok(!show(repeated).includes("地图原文") && !show(repeated).includes("成果原文"),"重复资料未精简")
assert.ok(show(repeated).includes("已读阶段") && show(repeated).includes("待答"))
const reset = await read("读取",null,{已读阶段:0})
assert.deepEqual(reset, first)
assert.ok(show(reset).includes("成果原文"))
for (const options of [{完整:true},{视图:"含作答"}]){
  const full = await read("读取",null,options)
  assert.ok(show(full).includes("地图原文") && show(full).includes("成果原文"))
  assert.ok(show(await read()).includes("成果原文"))
}
const other = open()
assert.ok(show(await other()).includes("成果原文"))
assert.ok((await read("记录",{版本:777,下一步:"无效写入"})).错误)
assert.ok(show(await read()).includes("成果原文"))
const data = JSON.parse(fs.readFileSync(state,"utf8"))
data.单元进度.U.成果 = "新成果"
fs.writeFileSync(state,JSON.stringify(data))
const changed = await read()
assert.equal(changed[field].单元学习记录.U.成果,"新成果")
assert.ok(show(changed).includes("新成果"))
data.阶段记录['["1"]'].交接.知识地图.知识.说明 = "新地图"
fs.writeFileSync(state,JSON.stringify(data))
const next = await read()
assert.ok(show(next).includes("新地图"))
assert.equal(next.已确认知识地图.知识.说明,"新地图")
assert.equal(next[field].单元学习记录.U.成果,"新成果")
const write = await read("记录",{版本:next.版本,下一步:"核对答复"})
assert.equal(write.版本,next.版本+1)
assert.equal(write[field].单元学习记录.U.成果,"新成果")
assert.ok(!show(write).includes("新成果"))
const external = await other("记录",{版本:write.版本,下一步:"外部已更新"})
assert.equal(external.版本,write.版本+1)
const restored = await read()
assert.equal(restored.版本,external.版本)
assert.ok(show(restored).includes("新成果") && show(restored).includes("新地图"))
process.exit(0)
"""


class Compare(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.thread = gate.conversation_token("复用模拟")
        self.path = gate.state_path(self.root, self.thread)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def seed(self, stage=5):
        s = gate.new_state(self.thread)
        s.update(阶段=stage, 当前主题="甲", 单元进度={"U": {"成果": "成果原文"}})
        topic = dict(编号="甲", 名称="长主题示例"*32, 起点缺口=[], 须掌握=["知识"], 单元=[dict(编号="U", 知识点=["知识"], 完成标准=["解释"])])
        s["阶段记录"] = {
            '["1"]': dict(交接=dict(目标={"学习对象":"模拟","用途":"长目标示例"*32,"目标类型":"理解型"},
                                   知识地图={"知识":{"范围":"本次","说明":"地图原文"}})),
            '["2"]': dict(交接={"起点选择":{"方式":"零基础"}}),
            '["3"]': dict(交接=dict(学习阶梯={"层级":[{"主题":[topic]}]})),
            gate.checkpoint_key(s): {"待答":"模拟问题？"},
        }
        gate.save_state(self.path, s)
        return s

    def test_node(self):
        for n, field in enumerate(("主题检验输入","速查表输入","复述输入"), 5):
            with self.subTest(stage=n):
                self.seed(n)
                subprocess.run(["node","--input-type=module","-e",JS,str(SCRIPTS/"学习入口.mjs"),
                                str(self.path),field],cwd=self.root,check=True,timeout=20)

    def test_wire(self):
        self.seed()
        def run(*requests):
            raw = subprocess.check_output(
                [sys.executable,"-B","-X","utf8",str(SCRIPTS/"学习会话.py"),"复用模拟"],
                input="".join(json.dumps(r)+"\n" for r in requests),encoding="utf8",cwd=self.root)
            return [json.loads(line) for line in raw.splitlines()]
        raw = dict(操作="读取", 已读阶段=5)
        start = dict(raw, 已显示资料=False)
        repeat = dict(raw, 已显示资料=True)
        old, first, second, refresh, full = run(raw,start,repeat,dict(repeat,已读阶段=0),raw)
        self.assertEqual(first["结果"],old["结果"])
        self.assertEqual(full,old)
        self.assertNotIn("已确认知识地图",second["结果"])
        self.assertNotIn("单元学习记录",second["结果"]["主题检验输入"])
        self.assertIn("已确认知识地图",refresh["结果"])
        self.assertEqual(run(repeat)[0]["结果"],old["结果"])

    def test_boundaries(self):
        state = self.seed()
        req = dict(操作="读取",已读阶段=5,已显示资料=True)
        first, previous = session.pipe_response(req,self.root,self.thread,None)
        original = first["结果"]
        for changes in (dict(当前主题="乙"),dict(阶段=6),dict(当前单元="新"),
                        dict(版本=8),dict(质量版本=None),dict(阶段入口错误="缺文件"),
                        dict(范围展示消息="确认调整"),dict(未推进="待补充")):
            result = dict(original, **changes)
            with patch.object(session,"execute",return_value=deepcopy(result)):
                actual, _ = session.pipe_response(req,self.root,self.thread,previous)
                self.assertEqual(actual["结果"], result)
        for options in [dict(完整=True), *(dict(视图=k) for k in gate.VIEWS)]:
            with patch.object(session,"execute",return_value=deepcopy(original)):
                actual, cache = session.pipe_response(dict(req,**options),self.root,self.thread,previous)
                self.assertEqual(actual, {"结果":original})
                self.assertIsNone(cache)
        state.pop("质量版本")
        gate.save_state(self.path,state)
        legacy, _ = session.pipe_response(req,self.root,self.thread,previous)
        self.assertNotIn("已确认知识地图",legacy["结果"])
        self.assertIn("单元学习记录",legacy["结果"]["主题检验输入"])


if __name__ == "__main__":
    unittest.main()
