import assert from "node:assert/strict"
import { spawn, spawnSync } from "node:child_process"
import { mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { resolve } from "node:path"
import { test } from "node:test"
import {
  GatewayStatusUnavailable,
  consoleBaseUrl,
  httpClient,
} from "../src/infrastructure/http-client.ts"

void test("only transient integrated status failures allow a launch retry", async (t) => {
  const controller = new AbortController()
  const client = (integrated: boolean) =>
    httpClient("http://127.0.0.1/api/", "fixture", {
      integrated,
      signal: controller.signal,
      onUnauthorized: () => assert.fail("unexpected expiration"),
    })
  const gateway = client(true)
  let response: Response | null = null
  t.mock.method(globalThis, "fetch", async () => {
    if (!response) throw new TypeError("offline")
    return response
  })
  await assert.rejects(gateway.status(), GatewayStatusUnavailable)
  const terminal = (error: unknown) =>
    error instanceof Error && !(error instanceof GatewayStatusUnavailable)
  await assert.rejects(client(false).status(), terminal)
  await assert.rejects(gateway.detail("fixture"), terminal)
  response = new Response(
    new ReadableStream({
      start(stream) {
        stream.error(new DOMException("timeout", "TimeoutError"))
      },
    })
  )
  await assert.rejects(gateway.status(), GatewayStatusUnavailable)
  response = new Response("invalid")
  await assert.rejects(gateway.status(), terminal)
  response = Response.json({})
  await assert.rejects(gateway.status(), terminal)
  controller.abort()
  response = null
  await assert.rejects(gateway.status(), /连接已结束/)
})

void test("HTTP client uses the selected base URL, encoded queries and memory-only bearer headers", async () => {
  assert.equal(
    consoleBaseUrl("http://127.0.0.1:8766/api").href,
    "http://127.0.0.1:8766/api/"
  )
  for (const url of [
    "https://example.com/api",
    "http://user:password@localhost/api",
    "http://localhost/api?token=x",
    "http://localhost/api#x",
  ]) {
    assert.throws(() => consoleBaseUrl(url))
  }
  const originalFetch = globalThis.fetch
  const controller = new AbortController()
  const token = "test-only-token"
  try {
    globalThis.fetch = async (input, options) => {
      assert.ok(input instanceof URL)
      assert.equal(
        String(input),
        "http://127.0.0.1:9876/custom/manage/detail?id=a%2Fb+%3F%26%23"
      )
      assert.equal(
        new Headers(options?.headers).get("Authorization"),
        `Bearer ${token}`
      )
      assert.equal(options?.credentials, "omit")
      assert.equal(options?.redirect, "error")
      assert.equal(options?.cache, "no-store")
      assert.ok(!String(input).includes(token))
      return Response.json(
        { status: "error", message: "PRIVATE_SENTINEL", data: null },
        { status: 404 }
      )
    }
    const client = httpClient("http://127.0.0.1:9876/custom/", token, {
      signal: controller.signal,
      onUnauthorized() {
        assert.fail("not a login error")
      },
    })
    await assert.rejects(
      client.detail("a/b ?&#"),
      (error: unknown) =>
        error instanceof Error &&
        /不存在/.test(error.message) &&
        !error.message.includes("PRIVATE_SENTINEL")
    )
    controller.abort()
    await assert.rejects(client.detail("a/b ?&#"), /连接已结束/)
  } finally {
    globalThis.fetch = originalFetch
  }
})

void test("HTTP client reads and edits through the real standalone API without an AstrBot bridge", async () => {
  const root = resolve(import.meta.dirname, "../..")
  const data = mkdtempSync(resolve(tmpdir(), "seekmemory-http-client-"))
  const python = process.env["SEEKMEMORY_TEST_PYTHON"] ?? "python3"
  const token = "test-console-admin-token-1234567890"
  const seeded = spawnSync(
    python,
    [
      "scripts/bootstrap_persona.py",
      "--db",
      resolve(data, "memory.db"),
      "--file",
      "persona_seeds/big_fish/persona.json",
    ],
    { cwd: root, encoding: "utf8" }
  )
  assert.equal(seeded.status, 0, seeded.stderr)
  const traced = spawnSync(
    python,
    [
      "-c",
      `
from pathlib import Path
from types import SimpleNamespace
from store.run_trace import TraceStore
from app.runtime.tracing import RunTracer
import sys
extras = {}
event = SimpleNamespace(get_extra=extras.get, set_extra=extras.__setitem__)
tracer = RunTracer(TraceStore(Path(sys.argv[1]) / "run_traces.jsonl"))
tracer.begin(event)
tracer.request(event, {"query": "PRIVATE_TRACE_SENTINEL", "final_ids": ["n_1"]})
tracer.response(event, "error")
tracer.done(event, "error")
`,
      data,
    ],
    { cwd: root, encoding: "utf8" }
  )
  assert.equal(traced.status, 0, traced.stderr)
  const server = spawn(
    python,
    ["scripts/console_http.py", "--data-dir", data, "--port", "0"],
    {
      cwd: root,
      env: { ...process.env, SEEKMEMORY_CONSOLE_TOKEN: token },
      stdio: ["ignore", "pipe", "pipe"],
    }
  )
  let stderr = ""
  server.stderr.on("data", (data: Buffer) => {
    stderr += data.toString()
  })
  try {
    const url = await new Promise<string>((resolveUrl, reject) => {
      const timeout = setTimeout(
        () => reject(new Error("console startup timed out")),
        10000
      )
      server.once("error", (error) => {
        clearTimeout(timeout)
        reject(error)
      })
      server.once("exit", () => {
        clearTimeout(timeout)
        reject(new Error(stderr))
      })
      server.stdout.once("data", (data: Buffer) => {
        clearTimeout(timeout)
        const match = /http:\/\/127\.0\.0\.1:\d+/.exec(data.toString())
        if (match) resolveUrl(`${match[0]}/api/`)
        else reject(new Error("unexpected startup output"))
      })
    })
    let expired = false
    const controller = new AbortController()
    const client = httpClient(url, token, {
      signal: controller.signal,
      onUnauthorized() {
        expired = true
      },
    })
    const status = await client.status()
    assert.equal(status.ready, true)
    assert.equal(status.capabilities?.maintenanceTasks, false)
    const records = await client.records()
    assert.equal(records.length, 1)
    const id = records[0]?.id
    assert.ok(id)
    const detail = await client.detail(id)
    const command = {
      id,
      expectedRevision: detail.artifact.header.revision,
      payload: { ...detail.artifact.payload, text: "Edited through HTTP" },
      scope: detail.artifact.header.scope,
      state: detail.artifact.header.state,
      reason: "Test correction",
      confirmed: true as const,
    }
    await client.update(command)
    assert.equal(
      (await client.detail(id)).artifact.payload["text"],
      "Edited through HTTP"
    )
    await assert.rejects(client.update(command), /重新加载/)
    assert.ok(client.console)
    await client.console.graph()
    await client.console.pack("official/big_fish")
    // The complete persona workflow runs through the actual HTTP client, files and SQLite.
    const packs = client.console
    const blueprint = (await packs.pack("official/big_fish")).seed
    const bundle = {
      format: "seekmemory.persona-pack/v1" as const,
      seed: {
        ...blueprint,
        id: "studio-workflow",
        name: "Studio fixture",
        persona: "Initial authored settings",
        style: { tone: "warm", custom: { retain: [1, true] } },
        boundaries: ["Respect privacy"],
      },
      licenseText: "CC0 original fixture",
      artwork: {
        mediaType: "image/png" as const,
        dataBase64:
          "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR4nGNwLXgARAwQCgAp7gZVQOqY/QAAAABJRU5ErkJggg==",
      },
    }
    for (let index = 0; index < 25; index++)
      await packs.persona({
        operation: "import",
        seed: { ...blueprint, id: `page-${String(index).padStart(2, "0")}` },
        confirmed: true,
      })
    await packs.persona({
      operation: "importPack",
      pack: bundle,
      confirmed: true,
    })
    assert.ok(
      !(await packs.packs("mine")).items.some(
        (item) => item.id === "studio-workflow"
      )
    )
    const reference = "mine/studio-workflow"
    const authored = await packs.packLookup(reference)
    assert.ok(authored.pack)
    assert.equal(authored.pack.seed.name, bundle.seed.name)
    const edited = {
      ...authored.pack,
      seed: {
        ...authored.pack.seed,
        version: "2",
        persona: "Edited authored settings",
      },
    }
    await packs.persona({
      operation: "importPack",
      pack: edited,
      expectedVersion: authored.pack.seed.version,
      expectedDigest: authored.digest,
      confirmed: true,
    })
    assert.equal(
      (await client.detail(id)).artifact.payload["text"],
      "Edited through HTTP"
    )
    await assert.rejects(
      packs.persona({
        operation: "importPack",
        pack: edited,
        expectedVersion: authored.pack.seed.version,
        expectedDigest: authored.digest,
        confirmed: true,
      }),
      /重新加载/
    )
    const reviewed = await packs.pack(reference),
      beforeApply = await client.detail(id)
    const apply = {
      operation: "install" as const,
      reference,
      expectedId: id,
      expectedRevision: beforeApply.artifact.header.revision,
      expectedDigest: reviewed.digest,
      confirmed: true as const,
    }
    await packs.persona(apply)
    let persona = (await client.status()).persona
    assert.ok(persona?.packApplication?.artworkDigest)
    assert.equal(persona.id, id)
    assert.equal(persona.packApplication.reference, reference)
    assert.equal(
      persona.packApplication.settingsDigest,
      persona.packApplication.currentSettingsDigest
    )
    assert.deepEqual(
      await packs.packArtwork(reference, persona.packApplication.artworkDigest),
      bundle.artwork
    )
    const active = await client.detail(id)
    await client.update({
      id,
      expectedRevision: active.artifact.header.revision,
      payload: {
        ...active.artifact.payload,
        text: "Current persona has grown",
      },
      state: "active",
      scope: active.artifact.header.scope,
      reason: "Manual evolution",
      confirmed: true,
    })
    persona = (await client.status()).persona
    assert.ok(persona?.packApplication)
    assert.notEqual(
      persona.packApplication.settingsDigest,
      persona.packApplication.currentSettingsDigest
    )
    await assert.rejects(packs.persona(apply), /重新加载/)
    const savedPack = await packs.packLookup(reference)
    assert.ok(savedPack.pack)
    await packs.persona({
      operation: "importPack",
      pack: {
        ...savedPack.pack,
        seed: {
          ...savedPack.pack.seed,
          version: "3",
          persona: "Updated blueprint",
        },
      },
      expectedVersion: savedPack.pack.seed.version,
      expectedDigest: savedPack.digest,
      confirmed: true,
    })
    assert.equal(
      (await client.detail(id)).artifact.payload["text"],
      "Current persona has grown"
    )
    const finalPreview = await packs.pack(reference),
      currentPersona = await client.detail(id)
    await packs.persona({
      operation: "install",
      reference,
      expectedId: id,
      expectedRevision: currentPersona.artifact.header.revision,
      expectedDigest: finalPreview.digest,
      confirmed: true,
    })
    assert.equal(
      (await client.detail(id)).artifact.payload["text"],
      "Updated blueprint"
    )
    assert.deepEqual(
      (await packs.packExport(reference)).seed.style,
      bundle.seed.style
    )
    await packs.persona({ operation: "remove", reference, confirmed: true })
    assert.equal(
      (await client.detail(id)).artifact.payload["text"],
      "Updated blueprint"
    )
    assert.equal((await packs.packLookup(reference)).pack, null)
    assert.ok(
      !JSON.stringify(await packs.packExport("official/big_fish")).includes(
        "pack_application"
      )
    )
    const traces = await client.traces()
    const run = traces.runs[0]
    assert.ok(run)
    const filtered = await client.traces({
      run_id: run.id,
      status: "error",
      state: "recalled_and_injected",
      since: run.updated_at,
      until: run.updated_at,
    })
    assert.deepEqual(filtered, traces)
    assert.deepEqual(
      filtered.events.map((step) => step.event),
      ["agent_begin", "llm_request", "llm_response", "agent_done"]
    )
    assert.ok(!JSON.stringify(filtered).includes("PRIVATE_TRACE_SENTINEL"))
    assert.equal((await client.traces({ status: "completed" })).runs.length, 0)
    await assert.rejects(
      client.traces({ since: "PRIVATE_TRACE_SENTINEL" }),
      /参数无效/
    )
    await assert.rejects(client.task("weekly"), /未启用/)
    await assert.rejects(
      httpClient(url, "invalid", {
        signal: controller.signal,
        onUnauthorized() {
          expired = true
        },
      }).records(),
      /令牌无效/
    )
    assert.equal(expired, true)
    controller.abort()
    await assert.rejects(client.records(), /连接已结束/)
  } finally {
    const exited = new Promise<void>((resolveExit) =>
      server.once("exit", () => resolveExit())
    )
    if (server.exitCode === null && server.signalCode === null) {
      server.kill()
      await exited
    }
    rmSync(data, { recursive: true, force: true })
  }
  assert.ok(!stderr.includes(token))
})

void test("网关只读诊断区分繁忙、超时和终止，不自动重放或改变维护请求", async (t) => {
  let calls = 0
  let unauthorized = 0
  const controller = new AbortController()
  const client = (integrated: boolean) =>
    httpClient("http://127.0.0.1/api/", "fixture", {
      integrated,
      signal: controller.signal,
      onUnauthorized: () => {
        unauthorized++
      },
    })
  const gateway = client(true)
  const input = { query: "fixture", umo: "test", speaker: "test" }
  let status = 503
  t.mock.method(globalThis, "fetch", async () => {
    calls++
    if (!status) throw new DOMException("PRIVATE_SENTINEL", "TimeoutError")
    if (status === -1) throw new TypeError("PRIVATE_SENTINEL")
    if (status === -2)
      return new Response(
        new ReadableStream({
          start(stream) {
            stream.error(new DOMException("PRIVATE_SENTINEL", "TimeoutError"))
          },
        })
      )
    return new Response("PRIVATE_SENTINEL", { status })
  })
  await assert.rejects(gateway.diagnose(input), /网关繁忙/)
  assert.equal(calls, 1)
  await assert.rejects(gateway.task("extract"), /未启用/)
  await assert.rejects(client(false).diagnose(input), /未启用/)
  status = 504
  await assert.rejects(gateway.diagnose(input), /诊断超时/)
  status = 0
  await assert.rejects(gateway.diagnose(input), /诊断超时/)
  status = -1
  await assert.rejects(gateway.diagnose(input), /检查网关连接/)
  status = -2
  await assert.rejects(gateway.diagnose(input), /诊断超时/)
  status = 200
  await assert.rejects(gateway.diagnose(input), /无效 JSON/)
  status = 400
  await assert.rejects(gateway.diagnose(input), /参数无效/)
  status = 401
  await assert.rejects(gateway.diagnose(input), /令牌/)
  assert.equal(unauthorized, 1)
  controller.abort()
  await assert.rejects(gateway.diagnose(input), /连接已结束/)
  assert.equal(calls, 11)
})
