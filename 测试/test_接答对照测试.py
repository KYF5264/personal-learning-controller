"""用模拟单元比较真实 Node 管道。只在临时目录内创建进度。"""
import unittest.mock
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
PROJECT = Path(__file__).resolve().parents[1]
SCRIPTS = PROJECT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import 状态与阶段门禁 as gate

HERE = SCRIPTS
JS = r"""
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
const [file, mode, id, unit] = process.argv.slice(1)
const {创建会话} = await import(pathToFileURL(file))
const call = 创建会话(process.cwd(), id)
const start = performance.now()
let cur = await call()
assert.equal(cur.阶段,4,JSON.stringify(cur.错误))
const cold = performance.now()-start
const times = []
for(let i=1;i<=55;i++){
  const before = performance.now()
  const answer = {编号:'模拟'+i,原文:'模拟答复'+i,表现:'独立完成'}
  const update = {待答:'模拟追问'+i+'？',下一步:'等候下一条回答'}
  if(i===1){
    const task={题面:'模拟追问1？',材料:['模拟材料'],提交要求:'说明理由',参考做法:'给出模拟理由',检查项:['有理由'],通过条件:'能说明理由',出处:'本脚本模拟'}
    const v=cur.版本
    if(mode==='原版'){
      cur=await call()
      cur=await call('记录',{版本:v,作答:[answer],单元:{步进:6,理解作答:answer.编号},交接:{当前练习:task},
        待答:'模拟追问1？\n模拟材料\n说明理由',下一步:'核对本次练习并反馈'})
    }else{
      assert.ok((await call.发练习(v,unit,answer,{...task,出处:''})).错误)
      assert.ok((await call.发练习(v,unit,{...answer,表现:'仍有困难'},task)).错误)
      cur=await call.发练习(v,unit,answer,task)
    }
    assert.equal(cur.本单元进度.步进,6)
    assert.deepEqual(cur.当前位置.交接.当前练习,task)
    continue
  }
  if(mode==='原版'){
    cur = await call()
    cur = await call('记录',{版本:cur.版本,作答:[answer],...update})
  } else {
    cur = await call.接答(cur.版本,unit,answer,update)
  }
  assert.equal(cur.版本,1+i,JSON.stringify(cur.错误))
  if(i>5) times.push(performance.now()-before)
}
if(mode==='新版'){
  const a={编号:'错误测试',原文:'不得保存'}
  const update={待答:null}
  assert.ok((await call.接答(55,unit,a,update)).错误)
  assert.ok((await call.接答(56,'其他单元',a,update)).错误)
  assert.ok((await call('接答',{版本:56,当前单元:unit,原题:'错题',作答:[a],...update})).错误)
  await call()
  assert.ok((await call.接答(56,unit,{...a,编号:'模拟1'},update)).错误)
  await call()
  assert.ok((await call.接答(56,unit,a,{待答:'问题一？问题二？'})).错误)
  await call()
  const other=创建会话(process.cwd(),id)
  assert.equal((await other('记录',{版本:56,下一步:'其他进程更新'})).版本,57)
  assert.match((await call.接答(56,unit,a,update)).错误,/状态已更新/)
}
const final = await call('读取',null,{视图:'含作答'})
assert.equal(Object.keys(final.作答).length,55)
assert.equal(final.当前位置.待答,'模拟追问55？')
for(let i=1;i<=55;i++) assert.equal(final.作答['模拟'+i].对应问题,'模拟追问'+(i-1)+'？'+(i===2?'\n模拟材料\n说明理由':''))
console.log(JSON.stringify({cold,times,answers:final.作答}))
process.exit(0)
"""

def run(folder, mode):
    with TemporaryDirectory() as temp:
        root = Path(temp)
        thread = gate.conversation_token("接答提速模拟")
        state = gate.new_state(thread)
        state.pop("质量版本", None)  # 旧版断点兼容性样例
        topic = {"编号":"模拟主题","起点缺口":[],"单元":[{"编号":"模拟单元","前置单元":[],"完成标准":["能解释自己的选择"]}]}
        state.update(版本=1,阶段=4,当前主题="模拟主题",当前单元="模拟单元")
        state["单元进度"]["模拟单元"]={"步进":3,"理解提问版本":1}
        state["阶段记录"] = {
            '["1"]': {"交接":{"目标":{"目标类型":"理解型","学习对象":"模拟"}}},
            '["3"]': {"交接":{"学习阶梯":{"层级":[{"主题":[topic]}]}}}}
        state["阶段记录"][gate.checkpoint_key(state)]={"待答":"模拟追问0？","待答版本":1}
        path=gate.state_path(root,thread)
        gate.FAST_SESSION=True
        with gate.state_lock(path):
            gate.save_state(path,state)
        out=subprocess.check_output(["node","--input-type=module","-e",JS,str(folder/"学习入口.mjs"),mode,"接答提速模拟","模拟单元"],cwd=root,encoding="utf8",timeout=60)
        return json.loads(out)

class AnswerComparison(unittest.TestCase):
    def test_answers(self):
        with unittest.mock.patch.object(gate, "FAST_SESSION", gate.FAST_SESSION):
            self.assertEqual(run(HERE,"原版")["answers"], run(HERE,"新版")["answers"])


if __name__ == "__main__":
    unittest.main()
