import {spawn} from "node:child_process"
import {createInterface} from "node:readline"
import {fileURLToPath} from "node:url"
import {inspect} from "node:util"

// 缓存序列化副本，避免调用方修改旧对象后污染下一次读取。
function 还原资料(result, paths, previous) {
  const snapshot = {shown:false, values:new Map()}
  const reused = []
  for (const path of paths) {
    const parts = path.split(".")
    const key = parts.pop()
    const fields = parts.length ? result[parts[0]] : result
    if (Object.hasOwn(fields,key)) {
      snapshot.values.set(path, JSON.stringify(fields[key]))
    } else {
      const saved = previous?.values.get(path)
      if (saved === undefined) throw Error("未找到上次资料，请先重新读取进度，不要重复提交")
      fields[key] = JSON.parse(saved)
      snapshot.values.set(path, saved)
      reused.push(path)
    }
  }
  // 仅精简交互显示。直接读字段、复制对象、导出 JSON 时仍有完整资料。
  Object.defineProperty(result,inspect.custom,{value(depth) {
    const display = {...this}
    if (depth != null && depth < 0) return display
    snapshot.shown = true
    for (const path of reused) {
      const [parent,key] = path.split(".")
      if (key) {
        display[parent] = {...display[parent]}
        delete display[parent][key]
      } else delete display[parent]
    }
    if (reused.length) display.沿用资料 = reused.join("、") + " 未变。缺少上下文时用 学习('读取',null,{已读阶段:0}) 重读。"
    return display
  }})
  return snapshot
}

export function 创建会话(工作区, 对话标识, Python="python") {
  if (!对话标识) throw Error("缺少固定对话标识")
  let worker, pending, timer, stage, materials
  const close = () => {
    clearTimeout(timer)
    worker?.stdin.end()
    worker = undefined
    materials = undefined
  }
  function start(command, line) {
    const script = fileURLToPath(new URL("./学习会话.py", import.meta.url))
    const proc = spawn(command, ["-B","-S","-X","utf8",script,对话标识],
      {cwd:工作区,windowsHide:true,stdio:["pipe","pipe","ignore"]})
    worker = proc
    const fail = error => {
      if (proc !== worker) return
      worker = undefined
      materials = undefined
      pending?.reject(error?.code === "ENOENT"
        ? Error(`无法启动 ${command}，请检查解释器和工作区路径`, {cause:error})
        : Error("学习进程中断，先重新读取状态核对版本，禁止直接重发写请求"))
      pending = undefined
    }
    // 只有 spawn 成功后才发送首条请求，避免启动失败时丢失或重复写入。
    let started = false
    proc.once("spawn", () => {
      started = true
      proc.stdin.write(line)
    })
    proc.once("error", error => {
      if (proc !== worker) return
      if (!started && command === "python" && error.code === "ENOENT") {
        start("python3", line)
        return
      }
      fail(error)
    })
    proc.stdin.on("error", fail)
    proc.on("close", fail)
    createInterface({input:proc.stdout}).on("line", line => {
      if (worker !== proc || !pending) return
      const task = pending
      pending = undefined
      try {
        const obj = JSON.parse(line)
        materials = obj.资料路径 ? 还原资料(obj.结果, obj.资料路径, materials) : undefined
        if (obj.结果?.阶段说明) stage = obj.结果.阶段
        task.resolve(obj.结果 ?? obj)
      } catch (e) { materials = undefined; task.reject(e) }
      timer = setTimeout(close, 300000)
      timer.unref?.()
    })
  }
  function 请求(操作="读取", 数据, 选项={}) {
    if (pending) throw Error("请等待上一条操作完成")
    const line = JSON.stringify({已读阶段:stage,...选项,操作,数据,已显示资料:materials?.shown ?? false})+"\n"
    clearTimeout(timer)
    const existing = worker
    if (!existing) start(Python, line)
    return new Promise((resolve,reject) => {
      pending = {resolve,reject}
      if (existing) existing.stdin.write(line)
    })
  }
  // 只复用当前管道上一次收到的题目凭证。进度仍由 Python 在写锁内从磁盘读取。
  let ticket
  async function 学习(操作="读取", 数据, 选项={}) {
    const result = await 请求(操作, 数据, 选项)
    ticket = result.阶段 === 4 && result.当前位置?.待答 && result.当前单元 &&
      !result.范围展示消息 && !result.阶段入口错误 ?
      {版本:result.版本,当前单元:result.当前单元,原题:result.当前位置.待答} : undefined
    return result
  }
  学习.接答 = async (版本, 当前单元, 答复, 更新) => {
    if (!ticket || ticket.版本 !== 版本 || ticket.当前单元 !== 当前单元)
      return {错误:"缺少匹配的上轮题目，请重新读取"}
    const original = ticket
    ticket = undefined
    return 学习("接答", {...更新,...original,作答:[答复]})
  }
  // 仅用于已判定理解通过、已备齐练习的场景。不代替教学判断。
  学习.发练习 = async (版本, 当前单元, 答复, 练习) => {
    for (const field of ["题面","材料","提交要求","参考做法","检查项","通过条件","出处"]) {
      const value = 练习?.[field]
      if (!(typeof value === "string" ? value.trim() : ["材料","检查项","出处"].includes(field) && Array.isArray(value) &&
            (field === "材料" || value.length) && value.every(x=>typeof x === "string" && x.trim())))
        return {错误:"请补齐练习字段："+field}
    }
    if (!["独立完成","提示后完成"].includes(答复?.表现))
      return {错误:"理解尚未通过，请按原规则补讲或追问"}
    return 学习.接答(版本, 当前单元, 答复, {
      单元:{步进:6,理解作答:答复.编号},交接:{当前练习:练习},
      待答:[练习.题面,...[练习.材料].flat(),练习.提交要求].join("\n"),
      下一步:"核对本次练习并反馈"
    })
  }
  return 学习
}
