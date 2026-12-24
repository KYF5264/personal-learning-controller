// CI 用隔离的 PATH 启动本脚本，防止系统自带的 python 掩盖回归。
import assert from "node:assert/strict"
import {spawnSync} from "node:child_process"
import {mkdtempSync, rmSync, writeFileSync} from "node:fs"
import {tmpdir} from "node:os"
import {join} from "node:path"
import {创建会话} from "../scripts/学习入口.mjs"

assert.equal(spawnSync("python", ["--version"]).error?.code, "ENOENT")
assert.equal(spawnSync("python3", ["--version"]).status, 0)
const root = mkdtempSync(join(tmpdir(), "learning-python3-"))
const thread = "linux:python3-only"
try {
  const call = 创建会话(root, thread)
  const first = await call()
  assert.equal(first.阶段, 1)
  assert.equal(first.版本, 0)
  const saved = await call("记录", {版本:0, 待答:"要学什么？"})
  assert.equal(saved.版本, 1)
  const resumed = await 创建会话(root, thread)()
  assert.equal(resumed.当前位置.待答, "要学什么？")
  assert.equal(resumed.版本, 1)
  console.log("仅有 python3 时读写与恢复成功 / python3-only read, write and resume passed")

  await assert.rejects(创建会话(root, thread, "missing-custom-python")(), /missing-custom-python/)
  // 已成功启动的解释器即使异常退出，也不能重新提交写请求。
  writeFileSync(join(root, "python"), "#!/bin/sh\nexit 1\n", {mode:0o755})
  process.env.PATH = root + ":" + process.env.PATH
  await assert.rejects(创建会话(root, thread)("记录", {版本:1, 待答:"不应写入？"}), /中断/)
  assert.equal((await call()).版本, 1)
  console.log("自定义解释器和异常退出检查通过 / no retry after launch")
} finally {
  rmSync(root, {recursive:true, force:true})
}
// 会话的常驻子进程在标准输入关闭后退出。
process.exit(0)
