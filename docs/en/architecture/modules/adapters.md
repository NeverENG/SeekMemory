# adapters: AstrBot Host Integration

## Responsibility

adapters translates AstrBot and DSH events, providers, and message sending into application ports. Host objects do not leak into core, recall, or app/runtime domain policies. `adapters/host_gateway/` owns transient `HostRequest` and the single Python inbound `RuntimeInput` projection, not authentication, scheduling or domain policy.

## Composition root

The standalone console has its own composition root in `adapters/console/runtime.py` and HTTP entry in `adapters/console/server.py`. It reuses management and recall services, existing stores, and PersonaPacks without loading the AstrBot SDK or starting chat, models, or maintenance workers. Its HTTP adapter owns authentication and loopback-origin checks; see [WebUI](webui.md).

On start, AstrBotPlugin builds Store, Cache, TreeService, Graph, HybridRetriever, Source-backed Buffer, CheckpointManager, application services, AgentRuntime, Jobs, WebRoutes, and background services. On stop, it stops background and management tasks, unregisters its own routes, saves the buffer, flushes checkpoints, and finally closes Store.

main.py defines the plugin entry point and delegates lifecycle; composition and wiring live in adapters/astrbot/plugin.py. AstrBotPlugin explicitly owns hooks and attention components instead of sharing host state through multiple inheritance. AstrBotHooks in adapters/astrbot/hooks.py maps host hooks to service calls: access decisions, input acceptance, memory injection, assistant-reply capture, post-send delivery recording, and runtime/tool observation. It does not implement extraction, capacity, or maintenance algorithms.

Start and stop share a lifecycle lock. Partial initialization releases resources already created. Shutdown waits for background and management tasks before saving buffers, flushing checkpoints, and closing storage, then clears services, workers, caches, and host references. Cancellation waits for cleanup before propagating, allowing a safe restart.

## Port adapters

- AstrBotRuntimeAdapter extracts facts through astrbot.events and projects through HostGateway, preserving existing scene, role, addressed, thread, and message-ID fields, and manages event-extra values for user/reply Source IDs, turn IDs, final recall IDs, and episode deduplication. Event time and process receipt time are recorded separately.
- AstrBotModelGateway provides ModelGateway for deferred replies.
- AstrBotActionPort provides both ActionPort and MessageSender: execute accepts ActionRequest and returns ActionResult; the existing send method delegates to execute and returns a boolean.
- ProviderChatModel wraps a host extraction/persona provider as ChatModel.
- SeekMemoryContextAdapter connects Runtime's MemoryContextPort to the existing RecallService.
- RelationshipReader returns one validated, content-free V2 snapshot per subject from Cache. AstrBot does not gate replies on relationship state. The configured Runtime gate remains independent.

Action request text is transient execution input, never an ActionRecord audit field. Unsupported actions return unsupported_action; empty text, missing sessions, unavailable hosts, rejected sends, and execution errors have fixed reason codes. Host exception messages are not returned; cancellation propagates so runtime can recover. The adapter reports execution results without owning retries, audit deduplication, or terminal-state decisions.

AstrBot centralizes time conversion in utc8_time_hook in astrbot/time.py. User messages, normal replies, deferred replies, and runtime audit pass through this adapter hook before calling the existing RunRecorder. New timestamps use ISO strings with an explicit +08:00 offset; kernel read views retain the existing naive format. Fields, kernel interfaces, and database structure are unchanged.

AstrBotBuffer reuses Buffer admission and topic algorithms, while AstrBotSourceView reuses SourceStore queries. Both use the same hook for pending projections and recovered processed parents. Historical Sources are not rewritten. Offset-aware legacy values are converted; missing, invalid, and offset-free values are preserved without guessing the old machine's timezone or deriving absolute event time or queue age from them. Whether those old values were wrong, or derived memories need revision, requires a separate audit against the original environment.

Runtime decisions still use epoch timestamps independently of the OS timezone. Time adaptation does not change core, Buffer, extraction contracts, or nightly-maintenance scheduling configuration.

AccessService uses full session UMO, sender ID, owner/trusted configuration, and observe_groups to decide whether a message can be observed/recalled. Host event details are normalized only at this boundary; plugin composition owns config and database path.

## Current boundaries

When `runtime_gate_enabled` is explicit, AstrBotRuntimeAdapter maps `REPLY` / `must_reply` to `should_call_llm(False)`: the host parameter **prohibits the default model request**. Other actions map to `True`. A disabled gate leaves the existing host flag untouched. Relationship observation never changes this gate. This mapping preserves the host's wake, already-sent and provider checks; it does not enable independent plugin model requests.

AstrBot checks the session and message IDs after input capture so that a reused event cannot link a different reply to the old input. Reply capture binds a text-free receipt to the event. Delivery requires matching session, message, turn, run and both Source identities. The read cursor is bounded by the snapshot taken at capture, so late acknowledgements preserve subsequent unread messages. Diagnostic write failures do not block capture or acknowledgement. This in-process correlation does not control host sends.

In the declared minimum AstrBot version v4.24.1, the standard non-streaming pipeline offers `on_decorating_result` in `ResultDecorateStage` before `RespondStage`. Further asynchronous decoration, segmented delays, and multiple `event.send` calls can follow this hook, so a check there is not atomic with each send; newer input can still arrive before a stale reply is sent. `STREAMING_RESULT` skips that hook and `RespondStage` calls `send_streaming` directly; plugin-initiated host `send_message` calls also bypass this pipeline. The plugin currently captures replies via `on_llm_response` and acknowledges delivery via post-send `after_message_sent`, neither a universal final-send guard; internal host errors may also call `event.send` directly. No unified pre-commit interception has been established for streaming, segmented, or direct sends. Before enabling same-lane supersession for ordinary replies, validate actual host send paths and user-run admission, receipt correlation, and lifecycle separately; do not generalize the non-streaming hook to all paths.

The current `attention_gate` runs at priority 9999 before default-priority `buffer_message` and can call `stop_event()` first. Optional Source-backed admission instead requires user Source capture before `accept_user()` owns attention evaluation; it rejects precomputed decisions. Host integration must resolve that ordering and receipt correlation as well as add any pre-send callback.

Hook registration must use the real plugin module path, so callbacks stay discoverable after reload. Runtime tool filtering runs before a model request; a tool observation hook after invocation is not enforcement. Host API limitations and plugin startup failures are handled at the outer boundary and must not leak AstrBot dependencies into business modules.

## Loopback memory adapter

`scripts/start_gateway.py` locks the single-user data directory and defaults to `~/.seekmemory/kernel/runtime.json` for discovery. Only an explicit `--connect-dsh PROFILE` invokes `adapters/dsh/tools/connect-local.mjs` to back up and link an existing stock profile. The fixed subject `loopback:default` is unsuitable for shared hosts.

The launcher uses a macOS LaunchAgent or Linux systemd user unit to run the foreground entry point. Discovery lists DSH profiles and requires a selection when ambiguous. `--status` and `--watch` reuse the DSH doctor to distinguish a source link from host traffic. `--uninstall` restores only a matching link and configuration reconstructed from backups, retaining the database.

In source checkouts, `--launch` and `--panel` check Dashboard entry assets and build input timestamps. Launchers serialize rebuilds in a staging directory and publish validated assets before replacing the entry page. Complete prebuilt distributions require no pnpm. `--launch` attempts to connect a single discovered DSH profile and opens management. `--panel` opens the same management UI without changing host configuration. The launcher serves ConsoleServer on a separate random loopback port. An internal queue shares the gateway worker, management service, database and cache. The gateway token cannot access management. An owner-only transient discovery file holds a launch key. The browser exchanges a single-use 45-second ticket on the same origin for an in-memory management token. Before exchange, the page replaces the ticket with a credential-free `?gateway=1` hint for recovery after a refresh. After disconnection or session expiry, use menu option 7 or `--panel` to reopen the Dashboard. The header drawer reads aggregate activity only. Standalone console and AstrBot entry points remain available.

Runtime `accept_user` preserves the speaker ID on new private messages only when the event has a stable ID, both privacy fields indicate a private chat, and the subject and speaker match the single gateway owner. Group chats and unverified senders retain the empty ID. Existing Sources are never backfilled or rewritten on replay. An extracted subject may differ from the speaker and disclosure rules still apply.

`adapters/loopback/runtime.py` composes the existing Store, Buffer, RecallService and StatusService; `adapters/loopback/server.py` owns localhost HTTP, token checks, request mapping and resource shutdown. `scripts/serve.py` only parses CLI arguments and preserves the existing `python scripts/serve.py --data-dir <dir>` command. This is an edge transport and composition root, not a core policy or a services use case, and it does not load the AstrBot SDK. The real service composes a process-local AgentRuntime in `adapters/loopback/runtime_ingress.py`: HostGateway projects user input, while the existing Buffer `/capture` path alone stores user and assistant Source evidence and reply links.

`/capture` stores Source and queues extraction, while `/recall` reads existing Artifacts. `/extract/plan` returns a runnable ChatRequest for a ready topic (204 when idle); `/extract/commit` accepts only a task issued by the current process and the matching Source IDs, using the existing validation and CAS write pipeline. Invalid model output remains queued for retry; unknown or consumed tasks return 409. An unfinished writeback keeps the task in memory and returns 503; GET plan never silently writes. Tasks are process-local: after a restart hosts must request a fresh plan. The contract test commits its own captured task without consuming other subjects; unextracted recall remains incomplete, not a passing end-to-end claim. Per-request `/recall` character and result limits can only narrow the service defaults without mutating shared configuration. HTTP errors do not echo underlying exception text; unauthenticated health checks do not disclose the local database path. Newly created data directories are owner-only, and token metadata is atomically replaced with owner-only permissions; callers must still protect any existing data directory they pass in. Stored formats, public configuration and endpoint paths are unchanged.

The loopback HTTP ingress in `adapters/loopback/server.py` and `bounded_io.py` keeps localhost binding and bearer authentication; request/event IDs are correlation or deduplication keys, not credentials. Authenticated POSTs require one valid `Content-Length` and reject chunked transfer; encoded JSON request bodies are limited to 8 MiB for `/extract/commit` and 4 MiB for other POST routes. The total header receive deadline is 2 seconds and the body receive deadline is 5 seconds: missing length returns 411, invalid length/JSON or premature EOF returns 400, excess size returns 413, and receive timeout returns 408. Errors never echo message bodies or tokens; connections with unread bodies are closed. Unauthenticated requests still return 401 first. Stored data and public configuration are unchanged. Legitimate requests exceeding these trial limits are rejected; hosts must use their existing failure path rather than treating them as saved. Memory work remains serialized: deadlines prevent indefinite stalls but do not guarantee that another request is served immediately during a partial request.

Health and lifecycle: `/healthz` reports `app_version` read from `metadata.yaml`, the effective `runtime_gate_enabled` of the running process, and `pid`, `ready` and `started_at`; `version` stays the product version while protocol versions remain `host_contract` and `runtime_contract`. A normal shutdown (Ctrl+C, and SIGTERM on POSIX) removes the `runtime.json` this process published, and only when the file still carries this process's port and token; Windows does not deliver a SIGTERM handler, so the file survives until the next start replaces it.

The launcher’s `--doctor` reads local health and reports the running version, gate and protocol separately. An explicit runtime protocol mismatch stops checks before authenticated status requests. Offline `scripts/check_upgrade.py` checks the release archive, checksum and selected installed program definitions without reading discovery files, databases or runtime settings.

Offline replacement in `scripts/offline_upgrade.py` shares its program boundaries with both packagers through `scripts/release_layout.py`. It requires an explicit installation folder. After shutdown confirmation it stages verified ZIP contents, rechecks both programs and retains a backup and checksums while switching via sibling directory renames. Rollback validates the backup and current files before restoring the previous program. Database files, host settings and service control remain outside this operation.

Loopback contract and subject proof: `adapters/loopback/contract.py` is the runtime source of truth (version, capabilities, routes) and `contract.json` in the same folder mirrors it for clients and documentation, with a test keeping them identical. `/healthz` returns `contract` (`version`/`min`/`max`), `capabilities` and `subject_fingerprint` (the first 12 hex characters of `sha256(owner_umo)`, not reversible). Clients can negotiate a range and self-check with a deliberately wrong subject, which surfaces the "wrong field still returns 200" misalignment. The DSH client still falls back to strict `host_contract` equality; range negotiation and generated types remain follow-up work.

An authenticated `GET /platforms` is advertised by the `platforms` capability on `/healthz`. It reads process-local counters and queue depth without joining the work queue. The response includes `since` (startup time), `gateway.ready`, `gateway.queue`, and a `platforms` array, empty before any activity. A shared token cannot identify an individual. The `relationship` field always returns `{"available":false,"reason":"shared_subject"}`.

Business requests may declare `X-SeekMemory-Platform` using a known label such as `dsh`, `astrbot` or `qq` from [platforms.py](../../../../adapters/loopback/platforms.py). Missing, repeated and unknown labels map to `other`. Labels are for counting only. DSH reports `dsh` and an independent AstrBot process does not automatically feed these counters. Each row exposes `platform`, `requests`, HTTP `errors`, `last_status` and `last_seen_at`. Timestamps use Unix seconds. The latest business response determines `health` (`ok` or `error`), which cannot establish connectivity. Successful requests are counted as `captures` (including user and assistant input), `recalls`, `deliveries`, `host_errors` and `extractions` (commits). Only authenticated, known business routes count. Probes are excluded. Retries count separately and restarts reset totals. These are request counts only, with no proof of unique messages, delivery or billing.

Gateway execution model: HTTP handler threads only authenticate, enforce limits, parse and enqueue; one worker thread owns the memory service, so the SQLite connection and Cache keep single-thread ownership. `/healthz` and `/status` stay out of the business queue: healthz answers from in-memory startup facts and counters, and status returns the worker's latest refreshed snapshot (which may trail the last write slightly). The business queue is bounded (8 by default, adjustable with the `gateway_queue_size` startup setting); a full queue returns `429 queue_full` with `Retry-After`, and a wait beyond 30 seconds returns `503 job_timeout`. Every response carries `x-request-id` (echoed when the caller supplies a valid value, generated otherwise), healthz exposes request counts, status distribution, queue depth and slowest latency, and access logs contain only route, status, duration and request id, never bodies, tokens or session identifiers. This is not a multi-process or multi-instance guarantee and does not persist the queue across restarts.

Runtime event boundary: `accept_user` ignores unknown fields and counts them in `/status` under `runtime_ingress.ignored_fields` instead of rejecting the capture; non-object JSON returns `400 invalid_body`; malformed `record_delivery` fields return `400 invalid_runtime_reply` rather than becoming a 500; `action_result` returns `501 not_implemented` because no action ledger is wired. Every error body is `{"error": "<code>"}` with no message body or token.

The ingress trust boundary is narrower than HostGateway: the loopback listener verifies possession of its startup bearer token, not a remote identity, while host adapters (in-process AstrBot and the separate DSH client) are responsible for mapping verified platform identity into host claims. `HostGateway.project()` only maps those claims into RuntimeInput; a session ID, `subject_key`, message ID or event ID cannot replace the bearer or establish caller identity. Input size and receive deadlines belong to the loopback HTTP adapter; prompt trust belongs to #165, disclosure to RecallService, and scheduling to AgentRuntime. A stalled authenticated local caller can still occupy the single worker until the bounded receive deadline; operation execution is not covered by that deadline.

The 4/8 MiB ceilings are trial transport limits, not measured production percentiles. Byte-size examples from the actual DSH `KernelClient` JSON serialization (synthetic content, **not production traffic**): a 25,000-character Chinese `/capture` sample is 75,077 bytes, a 1,400,000-character sample is 4,200,103 bytes and exceeds the 4 MiB limit, a 200,000-space `/extract/commit` sample is 200,050 bytes, and a 1,900-character Chinese `/persona` sample is 5,744 bytes. Real-host payload distributions and slow-client frequency must be measured using route-level byte counts and timing **without bodies, tokens or identifiers** before claiming these trial limits fit production. The real-listener DSH contract test confirms that a rejected capture is not reported as saved, does not enter the extraction queue, and a subsequent valid message still succeeds; an early close with unread request bytes can appear to the DSH client as either HTTP 413 or a connection reset (`kernel_down`), so hosts must not assume a guaranteed 413 response; it does not prove production compatibility or solve the separate verification server.

The loopback database is **one logical subject, multiple host clients**: `owner_umo` (default `loopback:default`) is the canonical subject key, not a platform-specific conversation/session ID. Configure every platform that shares this data directory to send the same stable `subject_key` (DSH: `subjectMode=fixed`, `subjectKey=<owner_umo>`); multiple clients may capture, plan, recall and read the same shared Persona. Missing keys retain the legacy owner default; an explicitly different key receives `403 subject_mismatch` before any capture, recall, Persona read or task issuance. This does not make separate AstrBot and loopback processes share a coherent live cache, and it is not multi-tenant isolation: a database previously populated by several subjects must be audited/separated before reuse; unknown-provenance old Artifacts are not silently reassigned. No stored data or config keys change. Reverting this guard reopens cross-subject reads. For checks against this real service, pass `--subject <owner_umo>` to the DSH contract/smoke scripts; their mock defaults stay unchanged. See #198.
## DSH runtime bridge

DSH RuntimeBridge reuses KernelClient's authenticated loopback connection. After healthz advertises runtime_contract: 1, POST /runtime/events carries inputs, replies, deliveries, errors, and action execution results; POST /runtime/context obtains MemoryContext. app/runtime/contracts/ owns the public fields, and Python and Node both validate shared nonempty examples. Known millisecond or offset-aware event times map to epoch seconds; unknown time is 0 without guessing a historical timezone.

subject_key identifies stable memory ownership, while session_id identifies the runtime conversation. Pre-step uses a Source receipt and event time only when the message ID matches. Only an explicit server runtime_gate_enabled enables mapping its RunDecision to host admission or rejection; the bridge has no separate attention policy.

DSH currently captures user and assistant messages asynchronously in `session/event` and changes pre-model decisions in `agent/pre-step`. Neither can stop an obsolete reply already prepared after model execution. Existing `runtime_contract=1` carries no cross-process run handle or pre-send validity check, and loopback health reports the configured gate (production composition still leaves it off); ordinary DSH replies therefore have no old-reply suppression guarantee. Cross-process control requires a separately reviewed final-send host boundary, lane identity, wire contract, and fallback semantics; successful capture is not evidence of cancelled delivery.

Legacy or unsupported runtime services retain capture/recall. Once a runtime write is attempted, failure or timeout never triggers a legacy capture, preventing duplicate writes. An ordinary assistant/message maps only to record_reply; without confirmed delivery it does not call record_delivery. The bridge adds no model loop, scheduler, proactive sender, or tool execution. The real `scripts/serve.py` now serves runtime events and contexts with `runtime_gate_enabled=false`; decision state is process-local and not restart-durable. Context reuses RecallService disclosure and explicit DSH `budget_chars`/`k` limits; wrong-subject requests cannot read or write. `/runtime/context` and legacy `/recall` accept only a boolean when `private` is explicit, rejecting malformed types with 400 before disclosure. Omission still defaults to non-private and private respectively, preserving both routes.

Each DSH host context registers once. Unload removes hooks, aborts bridge requests, and clears context caches; late responses cannot inject. Node integration tests exercise the real `scripts/serve.py` memory service and its AgentRuntime ingress.

## Single-turn style requests in AstrBot private chat

The default `observe` and legacy `enforce` modes allow a one-turn tone suggestion for social exchanges in private chat. The `off` mode disables both maintenance and style suggestions. Relationship Artifacts stay outside Recall and the management catalog.

With recall permission, an AstrBot private message such as “早安”, “我回来啦”, “好久不见，最近怎么样？”, “谢谢你” or “明天见” can trigger a suggestion. [RelationshipExpressionService](../../../../services/relationship_expression.py) matches complete Chinese greetings, returns, chat invitations, thanks, farewells and explicit style requests such as “按我们的关系和我聊聊”. Mixed questions, quotes, refusals, corrections and distress retain their usual handling. The ordinary `inject_memory` hook can add one fixed warm, relaxed or reserved directive for the current turn only. Persona, facts, privacy and permissions retain priority.

On simple greetings and returns the cue discourages repeated introductions and scripted service offers. The suggestion can close a farewell, acknowledge thanks or offer a quiet welcome after arriving home or leaving work. Brief statements such as “我刚到家” or “终于下班了” cue a considerate statement. These turns do not invite more questions. Explicit invitations to chat remain open.

The final memory block must include a trusted active persona without a fixed-tone restriction. The service reads the speaker’s active V2 relationship, checks up to 128 sources for the same private session, replays verified events under the stored policy to match the snapshot, then recomputes decay at the current clock. Insufficient evidence, mixed sessions, read failures, degraded recall and tight budgets preserve the original request. The directive contains no scores, identifiers, messages or relationship evidence. It stays outside recall records, writes no state and has no effect on reply eligibility. Fake-host tests verify model inputs only, not how the generated reply sounds.

For short questions or calculation requests ending in an explicit instruction like “只回答数字”, a private turn with a memory block can use the existing expression budget to prioritize a numeric response over small talk. This path skips relationship replay. The format cue contains no input, answer or relationship evidence. It performs no calculation and preserves the original memory block, authorization and disclosure limits. The matcher excludes common quotes, reported speech and translation requests. Groups, disabled expression, degraded recall and insufficient budgets receive no format cue.

## Cross-day returns in AstrBot

After a first-person Chinese plan for an interview, exam, thesis defense, competition, move, job start or performance, a greeting or request to resume in the same standard private session can receive one optional progress question cue. [continuity.py](../../../../services/continuity.py) requires a day change in UTC+8, an elapsed interval of 8–72 hours and a plan date no later than today. An explicit request to revisit last week instead checks the previous Monday through Sunday with the same eight-hour minimum. No proactive delivery is scheduled. The cue asks the model to greet the speaker back and mention the plan in one short question without assuming an outcome. Explicit requests to resume go straight to the topic. A postponement suppresses the cue.

The tone and optional return cue share one verified relationship replay. For casual greetings, warm expression invites discussion without a question. Reserved expression avoids reopening a plan. Unknown or disabled expression leaves ordinary continuity intact. No relationship decision suppresses a reply or prevents the speaker from initiating a topic.

In private chat, a user can refer to a past plan before explicitly asking to resume it, as in “还记得我上个月跟你提过的那次面试吗？我想接着聊”. A question about remembering alone does not trigger this cue. The prompt frames recorded preparation as a past observation and leaves the current status open. An explicit request to listen still takes priority.

Naming a plan, as in “接着聊上周的面试” or “上周说的搬家，咱们接着聊吧”, can pass unrelated chatter, greetings and other plans. A named request such as “接着聊上个月的搬家” looks at the previous calendar month in UTC+8, including across a year boundary. Weekly requests use the previous calendar week. A named request needs one unambiguous starting plan. Competing starts, unexplained mentions and backwards stages suppress the cue. Ordinary greetings retain their shorter horizon. Closure, refusal, confidentiality and forgetting still take precedence. Naming a plan does not bring back the speaker’s former feeling. Without a named topic, multiple different plans in the window prevent guessing. A request to change the subject or close the discussion stops automatic continuation. A later greeting does not trigger another prompt if the assistant already asked about that topic or invited discussion on a later day or at least eight hours after the original plan.

Casual greetings use a different example question for each type of plan. If the last private user message pairs a definite plan with a short feeling, such as “我明天要面试，有点紧张”, the cue names the plan in a statement and invites the speaker to discuss it on their own terms once its date arrives. Full statements like “我明天要参加比赛，心里有点紧张” also qualify. A standalone first-person feeling such as “我今天有点累” can invite listening, while “我今天很开心” can invite sharing. Only a small set of complete Chinese statements qualifies. The cue does not name the emotion or infer a current emotional state.

Cues about feelings require a cross-day greeting after 8–72 hours for plans or 8–36 hours for standalone feelings. Another user turn supersedes them. Explicit history requests do not extend this interval. No emotion profile or new state is stored. Proactive delivery and reply eligibility stay unchanged.

Named requests can follow a first-person progression through preparation, activity and waiting for news. Waiting applies to interviews, exams, defenses and competitions only. Piano practice, drawing, handwriting practice, driving lessons, English study, running, swimming and reading support explicit intent, start, continued effort, pauses and restarts. Every contributing statement must pass disclosure. Cues state only the former stage, without estimating duration or assuming outcomes. An explicit request just to listen suppresses the question and the stage recap.

When the user names a pending event, acknowledge that they were waiting for news and leave the outcome open. A pause requires a prior start or ongoing effort. The cue avoids asking why or pressing for a restart. Only an explicit restart can resume a paused goal. Goal cues must not infer a specific work, achievement or duration.

When revisiting a paused goal, the cue may mention the immediately preceding report of ongoing effort or a restart. It omits durations, counts and inferred reasons. A request to listen suppresses both stages.

When a short feeling accompanies a report of starting a goal, only the stage contributes to a named follow-up. The cue omits the old feeling. If the current request adds “我想分享一下” or “我有点紧张”, the cue invites listening without a progress question.

An explicit first-person report such as “我终于开始练琴了” establishes a start. “我终于要开始练琴了” remains a plan. Ask about the experience of starting without assuming novice status or progress.

After a documented start, an explicit first-person report of regular practice can establish ongoing effort. Putting a goal aside needs a temporary qualifier to count as a pause. Picking it back up requires a prior pause. The restart cue asks only about the experience at that time.

The cue requires permission to recall and remember, enabled Source recall, normal capacity and a newly captured matching user message. Ordinary greetings and unnamed returns stay within 48 records and `source_recall_max_candidates`. Named returns inspect up to 8192 records from the requested calendar period through the current turn, reading user text in pages of at most 48. A configured limit of 48 or less retains the narrower behavior and suppresses a cue when reached. Cancellation, refusal, completion or an unexplained later mention can suppress the cue. An earlier return also prevents repeated cues unless the speaker names the previous week’s plan. Historical links must all resolve to active first-revision memories fully disclosed this turn so that forgotten or revised evidence cannot be resurfaced. The cue uses fixed wording without quoting messages. Insufficient budget and read failures leave the request unchanged. No memory writes occur.

## Explicit interfaces and host bindings

`adapters/domain.py` exports SDK-free shared persona-file and relationship adapters; `adapters/ports.py` reuses application protocols. `adapters/astrbot/domain.py` exports AstrBot integration entries and intentionally requires its SDK. SDK-free event/runtime/time/action/context mappings remain available at their original individual paths. `adapters/astrbot/ports.py` declares the finite `HookHost`, `ProviderHost` and `MessageHost` views.

Hooks/attention no longer forward arbitrary unknown attributes. Their `_bindings` property exposes only the documented typed host capability view; detached test adapters can bind the same fields locally. The host remains the single owner of readiness, services, repositories and runtime-audit cleanup timestamp. Hook-local tool correlation remains separate from host resource ownership.

| Files | Responsibility and effects | Logical complexity and coupling |
|---|---|---|
| `astrbot/plugin.py` | Construct resources in dependency order and close them in lifecycle order | High: composition root; no memory algorithms |
| `astrbot/hooks.py`, `attention.py` | Map callbacks and apply the existing runtime/access/interaction decisions | Medium/high: finite typed host view, no arbitrary forwarding |
| `astrbot/registration.py` | Stable callback module/name/priority/order | Low: SDK registration only; old hooks imports remain aliases |
| `astrbot/events.py`, `runtime.py` | Event/receipt/extra correlation mapping | Medium: no SDK event imports or persistence policy |
| `astrbot/actions.py`, `model.py`, `context.py` | Host sends/provider calls and explicit context-record forwarding | Low: narrow injected host capabilities |
| `astrbot/time.py`, `topics.py` | Existing UTC+8 read/write views and Source-backed topic candidates | Medium: conversion and queue views; no new time policy |
| `persona_packs.py`, `relationship_policy.py` | Authored local files and validated relationship projections | Medium: format/access rules remain in their existing owners |

`tests/test_adapter_interface_contract.py` protects shared exports/protocols; runtime plugin tests protect finite dependencies and callback identity/order. Existing host lifecycle, cancellation, context, action and time-hook checks remain required. The UTC+8 implementation was compared as an AST with docstrings removed and is unchanged. Management routes and Node/frontend implementations are outside restructuring scope.

The host owns the observed bot identity used by background RunContext. Callback-only tool attempts belong to AstrBotHooks and are cleared after resource cleanup, so restart cannot complete an old tool receipt against a new executor. The host lifecycle regression covers identity capture, shutdown clearing and restart.

Committed-ID cache repair is shared through `app.CacheRepairs`; the composition root injects the same instance into checkpoint, extraction, context and maintenance writers. Business plans remain with each use case, and per-owner counts keep unrelated repairs out of checkpoint pending totals.

## Private companionship status and help

Send “查看陪伴状态” in your own private conversation to see both relationship status and recent usage. “查看我的好感度” and “查看我的使用情况” request each section separately. “记忆帮助” explains corrections, provenance, forgetting and recovery. The host checks routing, access and replay before delivery. [PrivateStatus](../../../../services/private_status.py) rechecks the captured command, speaker and session. It uses fixed wording and neither changes memories nor invokes a model.

The relationship view describes familiarity, trust, warmth, tension, stability and confidence. It replays verified V2 evidence from this session with time decay. Missing or mixed-session evidence, fewer than two observations or confidence below 0.5 withhold the judgment. The view does not control reply eligibility.

Usage covers the last seven calendar days including today in the host time zone. At most 200 recent session records are examined, with a truncation notice when applicable. Only timestamped inputs from the speaker count. The current query, assistant messages, other chats and model billing are excluded.

## Companion overview for administrators

AstrBot's authenticated `GET /manage/status` accepts no query parameters and cannot select another speaker. Its optional `companion` field requires a ready engine, a standard owner private session in `owner_umo`, and both recall and memory permissions. Older versions and the standalone console may omit the field. It carries no raw messages or session, user or memory identifiers. Reading the overview does not create chat messages, change relationships or invoke a model.

- `relationship` reuses the private chat verification path. An `available` result includes six descriptive dimensions and a verified observation count. Both are null for `disabled` and `insufficient` results.
- `usage` counts owner inputs and active days over seven calendar days in UTC+8. At most 200 records are considered. `truncated` indicates whether the cap was reached. Unavailable usage is null.
- `platforms` contains process-wide totals since startup. Each entry includes a display name, inputs received, management replies attempted, failures and last activity in Unix seconds. Activity does not establish online availability.

## First owner binding in AstrBot

The optional `ownerBindingAvailable` field on `GET /manage/status` is true only when the host supports binding, the engine is ready and no owner is configured. In System → Runtime and tasks, the administrator follows the setup panel. Send “绑定主人” from your own private chat and confirm the eight-digit code within five minutes. Older hosts retain manual setup instructions. The standalone console and gateway do not support binding.

An authenticated AstrBot administrator submits `POST /manage/bindOwner` with a JSON object containing only the string `code`, preserving leading zeros. The endpoint accepts at most 256 bytes and rejects query parameters, user IDs and session identifiers. Binding saves the existing `owner_umo` setting without replacing a configured owner. A successful response contains only `bound` and `reloadRequired`. Reload the plugin when indicated. The form clears the input on submission and errors never echo the code.

Each plugin instance holds up to 64 pending private chats in memory. Duplicate requests within 15 seconds are ignored. A new code replaces the previous one and becomes valid only when sending succeeds. Restarting or completing a binding clears all pending codes. A failed save restores the prior in-memory configuration and permissions. Rolling back the plugin preserves the saved `owner_umo`.

## QQ Official Bot, Telegram and WeChat private chats

Enable the corresponding adapter in AstrBot and send “记忆帮助” or `/sm` in a direct chat with your bot. WeChat accepts the Chinese phrases without a slash. Each slash command also accepts a space, for example `/sm status`. The aliases match whole commands only. Added arguments, quoted phrases and commands addressed to another bot do not trigger management actions.

| Private phrase | Slash command | Purpose |
| --- | --- | --- |
| 记忆帮助 | `/sm_help` | Show examples |
| 绑定主人 | `/sm_bind` | Request a short-lived code for administrator confirmation |
| 收发验收 | `/sm_check` | Check private receipt delivery after owner binding |
| 陪伴状态 | `/sm_status` | Show this platform and the companion overview for this chat |
| 好感度 | `/sm_affinity` | Show relationship status |
| 使用情况 | `/sm_usage` | Show usage over the last seven days |
| 我的记忆 | `/sm_list` | List disclosable facts from this chat |
| 记忆体检 | `/sm_quality` | Review possible duplicates, conflicts and evidence gaps in the owner chat |
| 记忆变迁 | `/sm_timeline` | Review expiry, changing preferences, differences across days and similar statements |
| 记忆治理、治理记录 | — | Owners can preview, verify and confirm a review or restore individual items in private chat |
| 平台状态 | `/sm_platforms` | Show activity since startup to the owner only |

Following [AstrBot's session definition](https://github.com/AstrBotDevs/AstrBot/blob/16734c67a0ce2eab622fe8ec8c12a0f3a460c443/astrbot/core/platform/message_session.py), the plugin distinguishes the configured instance ID from the adapter type. QQ Official (`qq_official`, `qq_official_webhook`), Telegram (`telegram`) and WeChat (`weixin_oc`, `weixin_official_account`) keep their existing sessions. Private routes are checked against the instance, session, sender and available native fields. Conflicts block observation and recall. Switching instances or accounts does not merge identities. Source keeps the original text of memory management commands. Forget and restore still require explicit confirmation and a revision code.

Management replies prefer the original event, preserving QQ reply references and WeChat passive delivery context. A failed send never retries on a second route. The [WeChat Official Account adapter](https://github.com/AstrBotDevs/AstrBot/blob/16734c67a0ce2eab622fe8ec8c12a0f3a460c443/astrbot/core/platform/sources/weixin_official_account/weixin_offacc_adapter.py) rejects session-based proactive sends, so the plugin skips follow-ups there. Other platforms remain subject to host permissions, delivery windows and quotas.

### Checking a private round trip

After owner binding, send “收发验收” or `/sm_check` in a private chat with both memory and recall permissions. Within five minutes, reply in the same chat with “确认收到” or `/sm_ack`, a space and the six digits on the receipt. Keep any leading zeros. Owner verification requires the configured owner chat. Use this six-digit receipt only in chat. The administrator uses a separate eight-digit code for binding.

Authenticated AstrBot administrators can read optional `platformChecks` and `ownerCheck` fields on `GET /manage/status`. The former aggregates attempts by platform over five minutes. The latter shows just the current owner's latest attempt and disappears after expiry. Each entry contains the display `name`, Unix timestamp `lastAttempt` in seconds and three counts.

- `attempted` counts receipt sends started on the original event. There is no fallback when native replies are unavailable.
- `accepted` counts SDK calls returning normally without explicit `False`. A return of `None` or a cached reply may count even when the recipient has seen nothing.
- `confirmed` counts valid codes returned by the same user. This confirms only that private receipt. It cannot establish ongoing availability or proactive delivery. The final acknowledgment does not increment the counters again.

Copy just the final line of the receipt. Pasting the full current or previous receipt, a quoted command or a command wrapped in backticks neither confirms delivery nor creates a memory. Numeric replies with full-width digits, colons, nonstandard spaces or grouped digits are excluded from memory and do not confirm delivery. Retry within the same five-minute window using a regular space followed by six ASCII digits. Messages containing other prose remain ordinary conversation.

Wait 15 seconds before requesting another check in the same chat. A new attempt replaces the previous code. Three wrong guesses require a new check. Each instance keeps up to 256 attempts, pruning expired entries on access and clearing them on restart. SeekMemory compares session, event and receipt digests in memory only. These messages bypass memory storage, action records and model requests. Hosts and chat platforms apply their own retention policies.

### Local transport checks

Run `python -m benchmarks.platform_transport` in an isolated environment with the development dependencies and AstrBot 4.30.5. Use `--repo <checkout>` to run the same checks against another complete checkout. Tests use temporary configuration, a temporary database, synthetic events and a loopback HTTP server. Both QQ transports require plain text and the original message ID, avoiding an extra Markdown permission. Telegram and personal WeChat use local test endpoints. WeChat Official Accounts use their passive reply buffer. Each path exercises code issuance, administrator binding, receipt delivery and confirmation. Real account delivery still needs an in-chat confirmation after setup.

For a comparison, run `benchmarks.platform_transport` twice from the same checkout, selecting one target per run with `--repo`. The target supplies the host fixture and the current checkout supplies the test driver. Compare only matching `evaluator_sha256` values and case IDs. All five successful delivery paths test simulated replies with a full-width colon and with quotation marks before a valid confirmation and check that memory and receipt state stay unchanged.

Status checks look up the default provider before binding and the effective owner chat provider afterwards. Refresh if binding changes during a lookup. No model prompt is sent.

### Reviewing the owner's memory timeline

Send “记忆变迁”, `/sm_timeline` or `/sm timeline` in the configured owner's private chat with both recall and memory permissions. The reply on the original event includes category counts and the three most recent groups. Statement dates use UTC+8. Validity bounds follow the host calendar. Use “查看记忆来源 #code” to inspect a current item. Expired items show dates only.

The dashboard reads the optional `lifecycle` field on authenticated `GET /manage/records`. The catalog and independent quality report remain available if timeline construction fails. A timeline grants no authority to retire, adjudicate or merge facts.
