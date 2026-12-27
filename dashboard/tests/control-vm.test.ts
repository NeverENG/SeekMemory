import { versionChoice } from "../src/features/control/version-choice.ts"
import { useEditor } from "../src/features/control/use-editor.ts"
import assert from "node:assert/strict"
import { test } from "node:test"
import { Window } from "happy-dom"
import { act, createElement, useEffect, useState } from "react"
import { createRoot } from "react-dom/client"
import { DiagnosticUnavailable } from "../src/features/control/model.ts"
import { useDiagnostics } from "../src/features/control/use-diagnostics.ts"
import { useControl } from "../src/features/control/use-control.ts"
import { useRecentRuns } from "../src/features/home/use-recent-runs.ts"
import { demoTraces } from "../src/dev/mock-traces.ts"
import type {
  Diagnostic,
  ManagementClient,
  RuntimeStatus,
} from "../src/features/control/model.ts"
import type { MemoryRecord } from "../src/features/memory/model.ts"
import { mockMemories } from "../src/dev/mock-data.ts"

const base = mockMemories[0]
assert.ok(base)
const records: readonly MemoryRecord[] = [
  { ...base, id: "a", scope: "private", session: "session-a" },
  { ...base, id: "b", scope: "shared", session: "session-b" },
  { ...base, id: "c", scope: "shadow", session: "session-b" },
]
const idle: RuntimeStatus = {
  ready: true,
  activeTask: null,
  checks: [],
  pending: [],
  pendingTopics: [],
  extractionPolicy: {
    backlogThreshold: 30,
    topicTtlSeconds: 86400,
    maxTopicsPerBatch: 6,
  },
  capacity: {
    state: "normal",
    actions: ["schedule_extraction"],
    reasons: [],
    pressure: 0.08,
    snapshot: {
      sourceRows: 32,
      sourceBytes: 4096,
      pendingRows: 8,
      deferredRows: 0,
      deadRows: 0,
      databaseBytes: 1048576,
      artifactCount: 12,
      artifactBytes: 8192,
      contextChars: 120,
      traceRows: 3,
    },
    queue: { pending: 8, retrying: 0, deferred: 0, extracted: 24, dead: 0 },
  },
  persona: null,
  checkpointPending: null,
  schedulerCount: 3,
  config: {},
}

function clientWith(overrides: Partial<ManagementClient>): ManagementClient {
  return {
    async traces() {
      return {
        runs: [],
        events: [],
        capacity: 5000,
        retention_days: 7,
        persistence_error: false,
      }
    },
    async records() {
      return records
    },
    async status() {
      return idle
    },
    async events() {
      return []
    },
    async detail() {
      throw new Error("Not used in workspace tests")
    },
    async update() {
      throw new Error("Not used in workspace tests")
    },
    async diagnose() {
      throw new Error("Not used in workspace tests")
    },
    async task() {
      return "new-task"
    },
    async cancel() {},
    ...overrides,
  }
}

function deferred<T>() {
  let resolve: (value: T) => void = () => {
    throw new Error("Promise not initialized")
  }
  const promise = new Promise<T>((finish) => {
    resolve = finish
  })
  return { promise, resolve }
}

const mountControl = (client: ManagementClient) =>
  mountHook(client, (c) => useControl(c, "memory"))

async function mountHook<T>(
  client: ManagementClient,
  useModel: (client: ManagementClient) => T
) {
  const dom = new Window()
  const globals = {
    window: dom,
    document: dom.document,
    IS_REACT_ACT_ENVIRONMENT: true,
  }
  const previous = Object.getOwnPropertyDescriptors(globalThis)
  for (const [key, value] of Object.entries(globals))
    Object.defineProperty(globalThis, key, {
      configurable: true,
      writable: true,
      value,
    })
  let current: T | undefined
  function Probe({ source }: { source: ManagementClient }) {
    const vm = useModel(source)
    useEffect(() => {
      current = vm
    }, [vm])
    return null
  }
  const root = createRoot(document.createElement("div"))
  await act(async () => {
    root.render(createElement(Probe, { source: client }))
  })
  return {
    get vm() {
      assert.ok(current)
      return current
    },
    async replaceClient(next: ManagementClient) {
      await act(async () => {
        root.render(createElement(Probe, { source: next }))
      })
    },
    async close() {
      await act(async () => {
        root.unmount()
      })
      await dom.happyDOM.close()
      for (const key of Object.keys(globals)) {
        const descriptor = previous[key]
        if (descriptor) Object.defineProperty(globalThis, key, descriptor)
        else Reflect.deleteProperty(globalThis, key)
      }
    },
  }
}

void test("workspace filters compose in the view model without importing UI components", async (t) => {
  const h = await mountControl(clientWith({}))
  t.after(() => h.close())
  await act(async () => {
    h.vm.setScope("shared")
    h.vm.setSession("session-b")
  })
  const source = h.vm.source
  assert.ok(source.status === "ready")
  assert.deepEqual(
    source.records.map((item) => item.id),
    ["b"]
  )
  assert.deepEqual(h.vm.sessions, ["session-a", "session-b"])
  assert.equal(records.length, 3)
})

void test("post-write refresh supersedes an in-flight read and ignores its late result", async (t) => {
  const old = deferred<readonly MemoryRecord[]>()
  let reads = 0
  const h = await mountControl(
    clientWith({
      records: () => (++reads === 1 ? old.promise : Promise.resolve([])),
    })
  )
  t.after(() => h.close())
  await act(async () => {
    await h.vm.refreshAfterWrite()
  })
  await act(async () => {
    old.resolve(records)
  })
  assert.deepEqual(h.vm.source, { status: "ready", records: [] })
  assert.equal(reads, 2)
})

void test("task confirmation keeps its original ID and prevents duplicate submissions", async (t) => {
  let runtime = { ...idle, activeTask: { id: "task-a", kind: "extract" } }
  const finished = deferred<void>()
  const cancelled: string[] = []
  const h = await mountControl(
    clientWith({
      async status() {
        return runtime
      },
      cancel(id) {
        cancelled.push(id)
        return finished.promise
      },
    })
  )
  t.after(() => h.close())
  await act(async () => {
    h.vm.requestAction("cancel")
  })
  await act(async () => {
    await h.vm.executeAction()
  })
  assert.deepEqual(cancelled, [])
  await act(async () => {
    h.vm.setConfirmed(true)
  })
  runtime = { ...idle, activeTask: { id: "task-b", kind: "weekly" } }
  await act(async () => {
    await h.vm.refresh()
  })
  const execute = h.vm.executeAction
  await act(async () => {
    const first = execute()
    await execute()
    finished.resolve()
    await first
  })
  assert.deepEqual(cancelled, ["task-a"])
  assert.equal(h.vm.action, null)
  assert.equal(h.vm.busy, false)
})

void test("replacing the injected client invalidates the previous client's reads", async (t) => {
  const old = deferred<readonly MemoryRecord[]>()
  const h = await mountControl(clientWith({ records: () => old.promise }))
  t.after(() => h.close())
  await h.replaceClient(
    clientWith({
      async records() {
        return []
      },
    })
  )
  await act(async () => {
    old.resolve(records)
  })
  assert.deepEqual(h.vm.source, { status: "ready", records: [] })
})

void test("diagnostic edits invalidate replies even after returning to the same speaker", async (t) => {
  const old = deferred<Diagnostic>()
  const latest = deferred<Diagnostic>()
  let calls = 0
  const h = await mountHook(
    clientWith({
      diagnose: () => (++calls === 1 ? old.promise : latest.promise),
    }),
    useDiagnostics
  )
  t.after(() => h.close())
  await act(async () => {
    h.vm.setUmo("room")
    h.vm.setSpeaker("a")
    h.vm.setQuery("sample")
  })
  await act(async () => {
    void h.vm.diagnose()
    void h.vm.diagnose()
  })
  assert.equal(calls, 1)
  await act(async () => h.vm.setSpeaker("b"))
  await act(async () => h.vm.setSpeaker("a"))
  assert.equal(h.vm.busy, false)
  assert.equal(calls, 1)
  await act(async () => {
    void h.vm.diagnose()
  })
  const preview = {
    block: "latest",
    info: { disclosure: { item: "hint" } },
    visible: [],
    excluded: [],
  }
  await act(async () => latest.resolve(preview))
  await act(async () => old.resolve({ ...preview, block: "stale" }))
  assert.equal(h.vm.result?.block, "latest")
  assert.equal(h.vm.disclosure.length, 1)
  await act(async () => h.vm.setQuery("changed"))
  assert.equal(h.vm.result, null)
  assert.deepEqual(h.vm.disclosure, [])
  await act(async () => h.vm.clear())
  assert.deepEqual([h.vm.query, h.vm.umo, h.vm.speaker], ["", "", ""])
  assert.equal(calls, 2)
})

void test("a stale diagnostic failure cannot stop a newer request", async (t) => {
  const first = deferred<void>()
  const second = deferred<void>()
  let calls = 0
  const h = await mountHook(
    clientWith({
      async diagnose() {
        const n = ++calls
        await (n === 1 ? first : second).promise
        throw new Error("failure " + n)
      },
    }),
    useDiagnostics
  )
  t.after(() => h.close())
  await act(async () => {
    h.vm.setUmo("room")
    h.vm.setSpeaker("a")
    h.vm.setQuery("sample")
  })
  await act(async () => {
    void h.vm.diagnose()
  })
  await act(async () => h.vm.setUmo("elsewhere"))
  await act(async () => {
    void h.vm.diagnose()
  })
  await act(async () => first.resolve())
  assert.equal(h.vm.error, "")
  assert.equal(h.vm.busy, true)
  await act(async () => second.resolve())
  assert.equal(h.vm.error, "failure 2")
  await act(async () => h.vm.setQuery("retry"))
  assert.equal(h.vm.error, "")
})

void test("只读诊断失败保留输入，重试只发一次，编辑清除重试提示", async (t) => {
  const input = { query: "demo", umo: "room", speaker: "a" }
  let calls = 0
  const h = await mountHook(
    clientWith({
      async diagnose(request) {
        assert.deepEqual(request, input)
        if (++calls !== 2) throw new DiagnosticUnavailable("busy")
        return { block: "preview", info: {}, visible: [], excluded: [] }
      },
    }),
    useDiagnostics
  )
  t.after(() => h.close())
  await act(async () => {
    h.vm.setUmo(input.umo)
    h.vm.setSpeaker(input.speaker)
    h.vm.setQuery(input.query)
  })
  await act(async () => h.vm.diagnose())
  assert.equal(h.vm.retryable, true)
  assert.equal(calls, 1)
  await act(async () => {
    void h.vm.diagnose()
    void h.vm.diagnose()
  })
  assert.equal(calls, 2)
  assert.equal(h.vm.result?.block, "preview")
  assert.equal(h.vm.retryable, false)
  await act(async () => h.vm.diagnose())
  assert.equal(h.vm.result, null)
  assert.equal(h.vm.retryable, true)
  await act(async () => h.vm.setQuery("changed"))
  assert.equal(h.vm.retryable, false)
  assert.equal(h.vm.error, "")
})

void test("DSH defaults require an explicit action and never overwrite manual IDs", async (t) => {
  let calls = 0
  const h = await mountHook(
    clientWith({
      async diagnose(input) {
        calls++
        assert.deepEqual(input, {
          query: " sample ",
          umo: "loopback:default",
          speaker: "loopback:default",
        })
        return { block: "", info: {}, visible: [], excluded: [] }
      },
    }),
    useDiagnostics
  )
  t.after(() => h.close())
  await act(async () => h.vm.setSpeaker("custom"))
  await act(async () => h.vm.fillDsh())
  assert.equal(h.vm.speaker, "custom")
  assert.equal(h.vm.umo, "")
  await act(async () => h.vm.clear())
  await act(async () => h.vm.fillDsh())
  await act(async () => h.vm.setQuery("  "))
  await act(async () => h.vm.diagnose())
  assert.equal(calls, 0)
  await act(async () => h.vm.setQuery(" sample "))
  await act(async () => h.vm.diagnose())
  assert.equal(calls, 1)
})

void test("local trace snapshots do not poll, and a different client never inherits their rows", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] })
  let reads = 0
  const h = await mountHook(
    clientWith({
      traceSource: "snapshot",
      async traces() {
        reads++
        return demoTraces("memory")
      },
    }),
    useRecentRuns
  )
  t.after(() => h.close())
  assert.equal(h.vm.runs?.length, 4)
  await act(async () => t.mock.timers.tick(60000))
  assert.equal(reads, 1)
  await h.replaceClient(
    clientWith({
      traceSource: "gateway",
      async traces() {
        throw Error("unavailable")
      },
    })
  )
  assert.equal(h.vm.runs, null)
  assert.ok(h.vm.error)
  assert.equal(h.vm.updated, null)
})

void test("a paused slow trace read is discarded, resume queues one read, and failed refresh keeps the last snapshot", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] })
  let reads = 0
  const slow = deferred<ReturnType<typeof demoTraces>>()
  const h = await mountHook(
    clientWith({
      async traces() {
        reads++
        if (reads === 1) return slow.promise
        if (reads === 3) throw new Error("unavailable")
        return demoTraces("memory")
      },
    }),
    useRecentRuns
  )
  t.after(() => h.close())
  await act(async () => t.mock.timers.tick(30000))
  assert.equal(reads, 1)
  await act(async () => h.vm.setPaused(true))
  await act(async () => h.vm.setPaused(false))
  assert.equal(reads, 1)
  await act(async () => slow.resolve({ ...demoTraces("memory"), runs: [] }))
  assert.equal(reads, 2)
  assert.equal(h.vm.runs?.length, 4)
  const last = h.vm.updated
  assert.ok(last)
  await act(async () => t.mock.timers.tick(15000))
  assert.ok(h.vm.error)
  assert.equal(h.vm.updated, last)
  assert.equal(h.vm.runs?.length, 4)
  await act(async () => h.vm.retry())
  assert.equal(h.vm.error, "")
  assert.equal(reads, 4)
  await act(async () => h.vm.setPaused(true))
  await act(async () => t.mock.timers.tick(30000))
  assert.equal(reads, 4)
})

void test("background tabs freeze recent runs without undoing manual pause", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] })
  let reads = 0
  const h = await mountHook(
    clientWith({
      async traces() {
        reads++
        return demoTraces("memory")
      },
    }),
    function useVisibleRuns(client) {
      const [visible, setVisible] = useState(true)
      return { ...useRecentRuns(client, visible), setVisible }
    }
  )
  t.after(() => h.close())
  const hide = (hidden: boolean) => act(async () => h.vm.setVisible(!hidden))
  await hide(true)
  await act(async () => t.mock.timers.tick(60000))
  assert.equal(reads, 1)
  await hide(false)
  assert.equal(reads, 2)
  await act(async () => h.vm.setPaused(true))
  await hide(true)
  await hide(false)
  assert.equal(reads, 2)
})

void test("修订冲突和重读失败保留原草稿，写入成功后回读失败不能再次提交", async (t) => {
  let readable = true
  let revision = 3
  let writes = 0
  const client = clientWith({
    async detail() {
      if (!readable) throw new Error("读取失败")
      return {
        artifact: {
          header: {
            id: "a",
            family: "memory",
            revision,
            state: "active",
            scope: "private",
          },
          payload: { text: "test" },
        },
        sources: [],
        ledger: [],
        versions: [],
      }
    },
    async update(command) {
      writes++
      assert.equal(command.expectedRevision, 3)
      if (writes === 1) throw new Error("版本冲突")
      revision++
    },
  })
  const h = await mountHook(client, (source) =>
    useEditor(source, "a", async () => {})
  )
  t.after(() => h.close())
  assert.equal(h.vm.dirty, false)
  const original = h.vm.payload
  await act(async () => {
    h.vm.setPayload("{")
  })
  assert.equal(h.vm.dirty, true)
  await act(async () => {
    h.vm.setPayload(original)
    h.vm.setReason("test")
    h.vm.setScope("shared")
  })
  await act(async () => {
    h.vm.setConfirmed(true)
  })
  await act(async () => h.vm.save())
  assert.match(h.vm.error, /版本冲突/)
  readable = false
  await act(async () => h.vm.reload())
  assert.equal(h.vm.detail?.artifact.header.revision, 3)
  assert.equal(h.vm.scope, "shared")
  assert.equal(h.vm.reason, "test")
  assert.equal(h.vm.confirmed, true)
  assert.equal(h.vm.dirty, true)
  await act(async () => {
    await Promise.all([h.vm.save(), h.vm.save()])
  })
  assert.equal(writes, 2)
  assert.match(h.vm.notice, /已保存/)
  assert.match(h.vm.error, /读取失败/)
  assert.equal(h.vm.dirty, false)
  assert.equal(h.vm.confirmed, false)
  await act(async () => h.vm.save())
  assert.equal(writes, 2)
  readable = true
  await act(async () => h.vm.reload())
  assert.equal(h.vm.detail?.artifact.header.revision, 4)
  assert.equal(h.vm.reason, "")
  assert.equal(h.vm.dirty, false)
})

void test("历史快照只接受可读的旧版对象，相同内容忽略键顺序并保留数组顺序", () => {
  const draft = '{"a":{"x":1,"y":2},"b":[1,2]}'
  for (const content of [
    null,
    undefined,
    1,
    "",
    "{",
    "null",
    "42",
    "[]",
    '{"x":1e999}',
  ]) {
    assert.ok("reason" in versionChoice(3, draft)({ revision: 1, content }))
  }
  for (const revision of [0, -1, 1.5, "1", 3, 4]) {
    assert.ok("reason" in versionChoice(3, draft)({ revision, content: "{}" }))
  }
  assert.ok(
    "reason" in
      versionChoice(
        3,
        draft
      )({ revision: 1, content: '{ "b":[1,2],"a":{"y":2,"x":1}}' })
  )
  assert.ok(
    "payload" in
      versionChoice(
        3,
        draft
      )({ revision: 1, content: '{"a":{"y":2,"x":1},"b":[2,1]}' })
  )
})

void test("载入历史草稿不写入，保留修订基准、范围和原因，需重新确认", async (t) => {
  const version = { revision: 1, content: '{"text":"old"}' }
  let writes = 0
  const client = clientWith({
    async detail() {
      return {
        artifact: {
          header: {
            id: "a",
            family: "memory",
            revision: 3,
            state: "active",
            scope: "private",
          },
          payload: { text: "current" },
        },
        versions: [version],
        sources: [],
        ledger: [],
      }
    },
    async update(command) {
      writes++
      assert.equal(command.expectedRevision, 3)
      assert.equal(command.scope, "shared")
      assert.equal(command.state, "forgotten")
      assert.equal(command.reason, "review")
      assert.deepEqual(command.payload, { text: "old" })
    },
  })
  const h = await mountHook(client, (source) =>
    useEditor(source, "a", async () => {})
  )
  t.after(() => h.close())
  await act(async () => {
    h.vm.setScope("shared")
    h.vm.setState("forgotten")
    h.vm.setReason("review")
    h.vm.setPayload('{"text":"new draft"}')
  })
  await act(async () => {
    h.vm.setConfirmed(true)
  })
  assert.equal(h.vm.confirmed, true)
  await act(async () => {
    h.vm.loadVersion(0)
  })
  assert.equal(h.vm.confirmed, false)
  assert.equal(h.vm.dirty, true)
  assert.equal(h.vm.fromRevision, 1)
  await act(async () => h.vm.save())
  assert.equal(writes, 0)
  await act(async () => {
    h.vm.setConfirmed(true)
  })
  await act(async () => h.vm.save())
  assert.equal(writes, 1)
  assert.equal(h.vm.fromRevision, null)
})

void test("修订确认绑定当前内容、范围、状态和原因，字段改回也要重新确认", async (t) => {
  let writes = 0
  const client = clientWith({
    async detail() {
      return {
        artifact: {
          header: {
            id: "a",
            family: "memory",
            revision: 7,
            state: "active",
            scope: "private",
          },
          payload: { text: "test" },
        },
        versions: [],
        sources: [],
        ledger: [],
      }
    },
    async update(command) {
      writes++
      assert.equal(command.expectedRevision, 7)
      assert.equal(command.scope, "shared")
      assert.equal(command.confirmed, true)
    },
  })
  const h = await mountHook(client, (source) =>
    useEditor(source, "a", async () => {})
  )
  t.after(() => h.close())
  await act(async () => {
    h.vm.setReason("test")
  })
  const original = h.vm.payload
  for (const change of [
    () => h.vm.setScope("shared"),
    () => h.vm.setState("forgotten"),
    () => h.vm.setReason("other"),
    () => h.vm.setPayload('{"text":"different"}'),
    () => h.vm.setPayload(original),
  ]) {
    await act(async () => {
      h.vm.setConfirmed(true)
    })
    assert.equal(h.vm.confirmed, true)
    await act(async () => {
      change()
    })
    assert.equal(h.vm.confirmed, false)
    await act(async () => h.vm.save())
  }
  for (const text of [
    '{"hidden-sentinel":',
    "null",
    "[]",
    "42",
    '{"n":1e999}',
  ]) {
    await act(async () => {
      h.vm.setPayload(text)
    })
    assert.match(h.vm.payloadError, /JSON/)
    assert.doesNotMatch(h.vm.payloadError, /hidden-sentinel/)
    await act(async () => {
      h.vm.setConfirmed(true)
    })
    assert.equal(h.vm.confirmed, false)
    await act(async () => h.vm.save())
  }
  assert.equal(writes, 0)
  await act(async () => {
    h.vm.setPayload(original)
  })
  assert.equal(h.vm.payloadError, "")
  await act(async () => {
    h.vm.setConfirmed(true)
  })
  await act(async () => h.vm.save())
  assert.equal(writes, 1)
})

void test("普通记忆正文和高级模式共用草稿，不隐藏其他字段的变化", async (t) => {
  const payload = {
    text: "original",
    level: "fact",
    extra: { a: [1, 2], b: false },
  }
  let writes = 0
  const text = '新正文\n"引用" 🌙'
  const client = clientWith({
    async detail() {
      return {
        artifact: {
          header: {
            id: "a",
            family: "memory",
            revision: 7,
            state: "active",
            scope: "private",
          },
          payload,
        },
        versions: [
          {
            revision: 2,
            content: JSON.stringify({ ...payload, text: "earlier" }),
          },
        ],
        sources: [],
        ledger: [],
      }
    },
    async update(command) {
      writes++
      assert.equal(command.expectedRevision, 7)
      assert.deepEqual(command.payload, { ...payload, text })
    },
  })
  const h = await mountHook(client, (source) =>
    useEditor(source, "a", async () => {})
  )
  t.after(() => h.close())
  assert.equal(h.vm.body, "original")
  await act(async () => h.vm.toggleMode())
  assert.equal(h.vm.body, null)
  assert.equal(h.vm.dirty, false)
  await act(async () => h.vm.toggleMode())
  await act(async () => {
    h.vm.setReason("reason")
    h.vm.setBody("  \n")
  })
  assert.equal(h.vm.canConfirm, false)
  assert.match(h.vm.payloadError, /正文/)
  await act(async () => h.vm.setBody(text))
  await act(async () => h.vm.setConfirmed(true))
  await act(async () => h.vm.toggleMode())
  assert.equal(h.vm.confirmed, true)
  assert.deepEqual(JSON.parse(h.vm.payload), { ...payload, text })
  for (const draft of [
    "{",
    '{"text":1}',
    '{"text":"only"}',
    JSON.stringify({ ...payload, extra: { a: [2, 1], b: false } }),
  ]) {
    await act(async () => h.vm.setPayload(draft))
    assert.equal(h.vm.confirmed, false)
    assert.equal(h.vm.canToggle, false)
    await act(async () => h.vm.toggleMode())
    assert.equal(h.vm.body, null)
    assert.equal(h.vm.payload, draft)
  }
  await act(async () =>
    h.vm.setPayload(
      JSON.stringify({ ...payload, extra: { b: false, a: [1, 2] } })
    )
  )
  await act(async () => h.vm.toggleMode())
  assert.equal(h.vm.body, "original")
  await act(async () => h.vm.loadVersion(0))
  assert.equal(h.vm.body, null)
  assert.equal(h.vm.canToggle, true)
  await act(async () => h.vm.toggleMode())
  assert.equal(h.vm.body, "earlier")
  await act(async () => h.vm.setBody(text))
  await act(async () => h.vm.setConfirmed(true))
  await act(async () => h.vm.save())
  assert.equal(writes, 1)
  assert.equal(h.vm.body, "original")
})

void test("各管理分区只读取当前所需数据，任务轮询结束后停读", async (t) => {
  t.mock.timers.enable({ apis: ["setInterval"] })
  for (const section of [
    "memory",
    "runtime",
    "logs",
    "traces",
    "diagnose",
  ] as const) {
    const calls = { records: 0, status: 0, events: 0 }
    const client = clientWith({
      async records() {
        calls.records++
        return records
      },
      async status() {
        calls.status++
        return calls.status === 1
          ? { ...idle, activeTask: { id: "task", kind: "weekly" } }
          : idle
      },
      async events() {
        calls.events++
        throw Error("unrelated")
      },
    })
    const h = await mountHook(client, (c) => useControl(c, section))
    try {
      const expected = (count: number) => ({
        records: section === "memory" ? count : 0,
        status: section === "memory" || section === "runtime" ? count : 0,
        events: 0,
      })
      assert.deepEqual(calls, expected(1), section)
      assert.equal(h.vm.error, "")
      await act(async () => t.mock.timers.tick(2000))
      assert.deepEqual(calls, expected(2), section)
      await act(async () => t.mock.timers.tick(6000))
      assert.deepEqual(calls, expected(2), section)
      await act(async () => h.vm.refreshAfterWrite())
      assert.deepEqual(calls, expected(3), section)
    } finally {
      await h.close()
    }
  }
})
