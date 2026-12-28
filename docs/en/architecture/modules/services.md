# services: Use-Case Orchestration

## Responsibility

services combines domain objects, app ports, and perceive, recall, and maintain into complete use cases. The layer has no general-purpose dependency-injection container and does not own SQL; ServiceCollection is a typed bundle of services.

## Capability boundaries

| Service | Owned work |
|---|---|
| AccessService | Decides whether a session may be remembered, observed, or recalled under owner/trusted/group configuration |
| RecallService | Applies budget and degradation inputs, calls the single recall pipeline, and offers a preview that does not write delivery state |
| IngestService | Selects pending topics, resolves providers, calls the model, builds Artifacts, and owns production writes, retries, and usage totals |
| CapacityService | Reads a capacity snapshot, evaluates CapacityGovernor, and applies backpressure, deferred release, batch/recall reduction, or maintenance actions |
| MaintenanceService | Queues attributable V1 observations, independently verifies pending relationship candidates, replays verified V2 events, then runs self-impression aggregation, decay, merge and persona consolidation/synthesis with recoverable writes |
| ManagementService | Queries catalog, detail, versions, and evidence; validates admin edits and rollback; reuses RecallService for diagnostics |
| trace_query | Validates run ID, status and time filters over the existing allowlisted snapshot; shared by both management entries without business-table access |
| StatusService | Supplies persona timeline and ledger-chain health to management UI |
| BackgroundService | Owns periodic, idle, and Dream cadence; delegates work to the services above |
| TreeService | Reads children and impressions; coordinates memory revisions, cache updates, and parent/child storage |

## Writes and failures

perceive/absorb.build_plan is a side-effect-free conversion: it validates evidence, subject boundary, deduplication, and family payload, then returns a write plan. IngestService is the production caller of ArtifactStore.commit. Each commit uses a CAS revision; Cache updates after the database succeeds, followed by best-effort graph linking and impression revision.

Provider/model failures do not mark pending Sources complete. ExtractionRepository owns backoff, attempt limits, and the dead state. A failure in one selected session does not automatically cancel all other selected sessions.

TreeService is implemented entirely in `services/tree_service.py`. It uses `TreeArtifactStore` and optional `TreeCache` from `app/ports.py`, without importing storage implementations. Parent and child tree reads filter for active current memory heads at both edge endpoints before ordering and limiting; missing or retired endpoints do not consume the read budget. Old edges are not removed, and raw edge reads remain available for offline inspection. Child reads prefer cache and fall back to storage without filling cache; impression reads fall back only when the cached level is empty.

`add_under` rejects self-parenting and derives a deterministic operation ID from the input and parent set. The repository checks current heads, the complete inbound-edge snapshot, Source evidence, identity/visibility and cycles, then commits the child revision, edges and content-free operation log in one transaction. Failed commits do not change cache; on success the service publishes the current database head and attempts a full cache reload after a cache error. Retrying the same input does not append another revision. Revising a child with existing dependent parents requires revisions for every old parent in the same operation; changing only the child is rejected. The return value remains the input. This use case neither writes the legacy single-parent field nor invents missing old edges. The host currently constructs the service; its writes are covered by smoke and contract checks rather than production ingestion.

### Private profile corrections

After capturing a private message and checking write permission, AstrBot calls `IngestService.correct_profile` for explicit corrections or undo requests involving a name, occupation or hometown. Only facts supported entirely by this speaker in this session enter the uniqueness check. A matching speaker ID in another conversation does not block a local correction. Ambiguous local matches are rejected. Corrections and undo require active private facts without aggregation tree links. A name, occupation or hometown correction can include up to eight active descendants across the entire dependency tree. Each child must inherit the exact statement and all evidence of its sole parent and add one independently supported preference or event. For example, “他叫林海” can lead to “他叫林海，喜欢摄影” and then “他叫林海，喜欢摄影，去过北京”. All evidence must come from the same speaker in the same private chat. Cycles, multiple parents, missing evidence, excess size or changes in membership or paths during undo block the entire write. The service checks the original message and expected revision before committing, then refreshes the cache. Undo appends a revision restoring the previous fact. Sources, history and ledger entries remain intact. Missing evidence, conflicts and failed writes yield an unconfirmed result. Recall never triggers a revision.

Writes also check the current fact and its supporting messages. Former roles cannot replace a current occupation, and birthplace cannot stand in for ancestral origin. In Chinese, “我叫” can introduce a request to someone else. Calls with an ambiguous action or length leave the entire tree unchanged. An explicit name label such as “更正，我的姓名是张未来” avoids this ambiguity. Older revisions remain available for undo through the existing history. No historical data is rewritten automatically.

The short Chinese “我叫…” form accepts two or three characters starting with a common surname and excludes titles, services and actions. The “我不叫…，我叫…” form applies the same checks to the new name and also accepts selected compound surnames, as in “我不叫林海，我叫欧阳清风”. The “我是…人” shortcut requires a recognised place name. Use “更正，我的姓名是…” or “更正，我的籍贯是…” for other names or locations. Calling an ambulance, describing a duty or citing a former profession does not change the corresponding profile.

After restoration, the service checks revision codes, consecutive operations and unchanged fact content. Restored governance decisions also require individual approvals and matching ledger entries. Verified management steps stay in the evidence chain and are skipped when replaying factual statements. New corrections require two free slots within the 64-source limit, reserving one for undo. With multiple profiles of the same kind, only a unique latest correction that specified the previous value can identify the target for undo. Ties and incomplete evidence block the write.

Undo checks up to 64 recent committed root revisions for this subject and private session in ledger order. Failed attempts are ineligible. If the latest edit to this field was forgotten, restored, undone or invalidated, undo stops without modifying an older fact. After restoration, the user can still name the old value to start a new correction. Ambiguous titles, planned or former jobs, multiple alternatives and compound statements require clarification. For example, “我叫吴警官”, “我是未来的医生” and “我的籍贯是上海但我在北京长大” cannot replace the current name, occupation or ancestral origin.

For preferences, relationships and life events, `personal_statement.py` requires both old and new values with a matching action or named person. Examples include “我喜欢喝的不是咖啡，是红茶”, “小林不是我的同事，是我的同学” and `把“我搬到了南京”改成“我搬到了杭州”`. Supported actions include hobbies, food, moving, graduating, starting work and travel. Casual statements, speculation and changes across categories do not trigger a revision. Correcting a personal relationship does not affect the bot’s relationship scores. To undo, use “撤销上次偏好更正” or replace 偏好 with 关系 or 事件. Multiple facts in a category also require a unique latest correction.

### Private memory controls

AstrBot calls `ManagementService.private_message` only for a standard direct chat with an authorized reply, recall and write access, and a captured user command. Send “查看我的记忆” with an optional page number. Pages and code lookups, including forget and restore, cover all eligible current facts for this subject, conversation and state. Each result still requires evidence and disclosure checks. Quality reports and batch reviews keep the recent 120-candidate window. Each page shows five eligible facts of up to 100 characters with no derived parents, current validity, exclusively same-chat user evidence and full disclosure. Codes bind the conversation, speaker, record and revision. “查看记忆来源 CODE” returns evidence counts and recent dates. “查看记忆历史 CODE” returns up to five recent revision operations. Neither includes raw messages or historical payloads.

“确认遗忘 CODE” moves the fact to `forgotten`, excluding it from recall. The reply and “查看已遗忘记忆” provide a new code for “确认恢复 NEWCODE”. Only facts forgotten through this flow can be restored. Forgetting requires no active dependents and two free evidence slots within the 64-source limit. Both actions append a revision, command evidence and ledger entry while preserving original messages and history. No schema change is required. Restore needed facts before downgrading. A failed delivery does not undo a committed revision. Check the list again to confirm. Other records and chat history remain unaffected.

## Scheduling and admin work

BackgroundService starts and stops nightly/idle/Dream/weekly/checkpoint/runtime-worker cadence. WebUI Jobs serializes manual and scheduled maintenance into one active task. On plugin shutdown, background and management tasks stop before the database closes. Services do not register host events; adapters route events into them.

Entry points: [service_collection.py](../../../../services/service_collection.py), [ingest_service.py](../../../../services/ingest_service.py), [recall_service.py](../../../../services/recall_service.py), [maintenance_service.py](../../../../services/maintenance_service.py).

## Interface and file ownership

`services/domain.py` explicitly re-exports the supported services. `services/ports.py` declares required buffer, provider, journal, logger, job and trace capabilities and reuses the existing app repository/cache protocols. These entry files contain no business implementation. Existing package and implementation imports keep the same objects. Composition owns construction and shutdown of every injected resource.

| Implementation | Responsibility and effects | Logical complexity / coupling |
|---|---|---|
| `tree_service.py` | Commit Artifacts and update cache, parent column, and tree edges; delegate bounded parent/ancestor reads to `core/domain/memory/tree.py` | Medium: separate writes are not one transaction; reads do not write back and use stored edges rather than the parent column |
| `ingest_service.py` | Resolve providers, invoke models and coordinate ordered extraction writes | High: owns the model → plan → commit → follow-up sequence; these stages share one receipt rather than independent state |
| `ingest_selection.py` | Group resolved topics and check usage budgets | Low: pure rules, no provider or repository calls |
| `ingest_state.py` | Prepared plans and per-memory stage progress | Low: process-local data; no resource ownership |
| `diagnostics.py` | Contain ordinary diagnostic failures while preserving business exceptions/cancellation | Low: diagnostic calls and spans only |
| `maintenance_service.py` | Evidence reads, model calls and ordered maintenance | High: coordinates several writers; no SQL |
| `persona_policy.py` | Evidence selection, configured weight normalization and revision construction | Low/medium: pure rules over supplied data |
| `management_service.py` | Compatible management entrypoints | Low: delegates explicit reads and commands |
| `management_queries.py` | Catalog, detail, packs and version projections | Medium: repository reads; no memory writes |
| `management_commands.py` | Validate confirmed edits, seed installation, rollback and pack actions | Medium: commit first, then cache; no resource ownership |
| `background_service.py` | Task lifecycle and cadence | Medium: owns its tasks; delegates business work |
| `access_service.py`, `recall_service.py`, `capacity_service.py`, `status_service.py`, `tree_service.py` | Existing access, recall, pressure, status and tree use cases | Separate owners; tree follow-up writes are not one transaction |

Interface identities and fresh top-level/plugin-namespace import orders are covered by `tests/test_services_interface_contract.py`. Existing extraction, persona, management HTTP and architecture scenarios exercise the delegated behavior. They do not establish real-model or real-host coverage.

## Extraction recovery

`IngestService` serializes model/plan creation and owns prepared plans in `ingest_state.py`. Each memory has separate durable-commit, cache and best-effort enrichment progress. The service records a successful commit before any fallible diagnostics or cache work. A failed commit retains that exact prepared memory; a cache retry reads the latest database head. Neither path replays the model or creates an already committed memory again. `extract()` reports newly committed memories per invocation; retries do not add usage for an earlier call.

Scheduled flushes explicitly request queue confirmation. Failed confirmation retains the receipt and only that confirmation is retried; fresh Source rows remain pending. A valid empty model result can also retain a queue-only receipt. Provider, parse and evidence failures retain the original bounded model retry path. Optional graph or impression failures are reported without negating persistence.

`IngestService.retry_writebacks()` performs prepared persistence without model calls and returns completed operations. `BackgroundService.retry_writebacks()` delegates extraction/runtime compensation before idle or scheduled extraction gates, at checkpoints, and once after its tasks stop. Recovery is process-local; no new database/schema or crash/multiprocess exactly-once guarantee is introduced.

A failed flush with completed commits raises the `RuntimeError`-compatible `app.contracts.ExtractionFailure` with completed memory/topic counts and a content-free error type. Dream includes these counts in its failure result and journal; completed writes are not reported as zero. Successful return shapes remain unchanged. Regression scenarios live in `tests/test_ingest_failure_recovery.py`. Reverting the recovery commit restores the previous execution path without a data migration.

Transparent diagnostic wrappers mark their frames with `__tracebackhide__`; Journal skips those frames when recording the business source location. File/line/function ownership and payload privacy remain tested independently of private function names.

Flush failures with no completed commit preserve the original exception type; completed-write failures carry explicit progress instead.

Memory context construction uses the pure `RecallService.query()`. Explicit inclusion recording is forwarded through the optional generic `MemoryContextRecorder`; ordinary host hooks call it after request attachment, background dispatch immediately before model invocation. The runtime contains no designated rules. Existing `RecallService.build()` remains a compatibility query-plus-recording entry.

Background compensation also delegates the context-inclusion writer, so pending designated commits/cache repairs can finish while extraction/speaking are disabled and before database shutdown.

MaintenanceService retains its maintenance writer for exact prepared commits and latest-head cache repairs. Background compensation delegates it even with extraction/speaking disabled and before database shutdown. Pending repairs block derivation of further maintenance plans from a stale view.

Committed-ID cache repair is shared through `app.CacheRepairs`; the composition root injects the same instance into checkpoint, extraction, context and maintenance writers. Business plans remain with each use case, and per-owner counts keep unrelated repairs out of checkpoint pending totals.

### Owner memory quality review

`ManagementService.memory_quality(access)` runs on demand when loading the memory catalog or receiving “记忆体检” or `/sm_quality` in the configured owner's private chat. An absent or invalid owner route or missing memory or recall permission makes the report unavailable. Review never calls a model or writes facts, versions, cache or ledger. The chat command follows ordinary management input capture and delivery.

`services/memory_quality.py` reads at most 120 recent active private fact candidates with current-revision evidence linked to this chat. It checks subject, speaker, validity, evidence and disclosure before counting facts. Derived, mixed-session, foreign, secret, shadow, forgotten and untraceable records are excluded. Only facts eligible for full disclosure enter the report. The service cannot infer ownership without a verifiable current link to this chat.

- Suspected duplicates share text after Unicode NFC normalization, whitespace cleanup and removal of a final Chinese period. Different wording can also be flagged when each fact has one original statement that independently confirms the same profile value or preference. Identical wording can describe distinct events, so review sources and dates.
- Possible conflicts require two facts each supported by a single explicit source. Comparisons cover different values for the same profile field or opposite statements about the same preference. Historical, hypothetical, uncertain, nickname and multi-source revision cases are deferred.
- Evidence warnings cover differences between lineage and revision links, missing sources or a direct disagreement with a sole explicit source. They supply guidance without actionable codes. A source establishes what was said at the time.

`checked` counts facts that passed screening. `duplicate` and `conflict` count groups, and `evidence` counts facts requiring evidence review. The report returns at most 12 issues with up to four current revision codes each. Chat shows the first three issues. `limited` is true when the candidate window reaches 120 or the displayed report is truncated. This flag does not imply further disclosable results.

In the owner chat, send “查看记忆来源 #编号” or “查看记忆历史 #编号” with the supplied code. A revision change invalidates its previous code. Confirmed duplicates can use the existing “确认遗忘 #编号” flow. Explicit personal corrections remain available. Defer decisions involving dependent memories or changed circumstances. Review never merges, rewrites or reconnects memories automatically.

### Owner-confirmed memory review

Send “记忆治理” in the bound owner's private chat for instructions. Select two to four facts from one current quality issue. Separate revision codes with spaces. The `#` prefix is optional. The first item stays active, the other selected items leave recall, and unselected items remain unchanged. Evidence warnings, derived facts, referenced facts and tree-linked entries are excluded from batch changes.

1. Send “预览去重 #keep #duplicate” for duplicates or “预览裁决 #keep #retire” for conflicts, replacing the labels with actual codes. The preview shows each disclosable fact, source count, latest date and proposed action. Inspect dates and revisions with “查看记忆来源 #code” and “查看记忆历史 #code”.
2. After the preview send succeeds, send “核实记忆 #code” separately for each item, including the one to keep. Repeating a code cannot approve a different item. Each verification checks the current issue, evidence, subject, disclosure and revision.
3. Once all items are verified, send “确认治理” followed by a space and the eight-digit review number. Send “取消治理” when events might differ or circumstances may have changed. A new preview, cancellation, restart or five elapsed minutes invalidates the plan. Confirmation rechecks permission, revisions and dependencies. Any failed check blocks the entire batch.
4. Send “治理记录” to review recent retirement and restoration statuses. The history checks up to 120 recent candidates in each of the active and forgotten states, with five entries per page. It omits forgotten text. Send “确认恢复 #code” with a recovery code to restore one item. Restoration creates a new revision and invalidates the old code. Check this history if the final reply fails to arrive.

Pending `PrivateGovernance` plans live only in the current plugin instance. Completed reviews reuse immutable command sources, existing versions and the ledger. After restoration the quality check excludes only consecutive administrative cycles independently verified against their approvals and ledger entries. It keeps the original evidence intact and defers ambiguous multi-source claims. See `tests/test_memory_governance_integration.py` and `python -m benchmarks.memory_governance`.

### Memory lifecycle and evidence timelines

`ManagementService.memory_lifecycle(access)` builds a read-only report on demand. It shares the authorization, current evidence and full disclosure checks in `services/owner_facts.py` with the quality report. It inspects at most 120 recent owner chat candidates. Incomplete sources, future statements and missing, naive or invalid timestamps are excluded. The service compares actual instants before rendering statement dates in UTC+8. These dates establish when a statement was made. They do not establish when an event occurred.

- **Expired** uses the earlier explicit `valid_to` or `expires` day. As in recall, the host's local calendar includes the cutoff day. The timeline shows only the latest statement date and cutoff, omitting text, internal IDs, revision codes and links. Age alone never implies expiry.
- **Preference changes** require explicit statements on different days. The owner may reverse a preference for the same object, change a favorite for the same activity, contrast past and present, or describe a switch. Liking two drinks can coexist. Reduced enthusiasm is not evidence of outright rejection or a new favorite. Renewed interest can be compared with earlier dislike of the same thing.
- **Differences across days** compare supported statements about fields such as name, birthday, birthplace, origin or occupation. Historical statements, nicknames, third parties, speculation and questions cannot establish a current contradiction. Recency alone cannot resolve the difference.
- **Similar wording** requires different expressions of the same recognized value or preference. The service skips unsupported comparisons.

Except for expiry, comparisons require a single source consistent with the extracted fact after removing verified administrative review and restoration commands. Restored entries retain the original statement dates. Counts represent groups. Reports show up to 12 groups with two to four points each. A full candidate window or truncated groups or points set `limited`. The report makes no model calls and changes no revisions, cache or ledger. The separate quality review still controls eligibility for owner-approved batch changes.

**Changes over several days.** The Dashboard and the owner's private timeline can highlight a return to an earlier statement, repeated alternation, or agreement across several recent days following a change. The report groups matching statements by day and avoids inferring a current trend from explicitly historical remarks. When a comparison spans multiple days, differing statements on the same day take priority for review. Record codes never determine which statement came later. A shortened timeline keeps evidence supporting the summary.

Multiple interests in the same activity can coexist. Explicit favorites are compared separately. Other switches require a single clear predecessor. These observations do not settle current facts, change memories or authorize governance. Run `python -m benchmarks.memory_evolution` to exercise multi-day patterns, same-day ambiguity and hidden evidence.
