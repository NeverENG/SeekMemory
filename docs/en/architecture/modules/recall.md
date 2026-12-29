# recall: Retrieval, Disclosure, and Prompt Assembly

## Responsibility

recall selects active Artifacts relevant to the current input, decides what can be said in the current context, and returns a character-bounded text block with decision metadata. It makes no model calls and does not issue SQL directly; graph edges, history, and Source lookup may read through injected repositories.

## Execution order

1. pipeline resolves the current speaker/owner and reads active Artifacts from Cache.
2. scope.visible excludes family=secret; designated records are limited to their owning conversation. Ordinary memory with private, shared, or shadow scope is not hard-filtered by origin session; scope influences later disclosure strength. Private does not guarantee that cross-session text will be quoted.
3. Validity and explicit time-window filters remove expired or out-of-window memory. Designated also requires a private chat, a matching trigger, and no previous delivery.
4. For memory intent, a Retriever returns candidates: GraphRetriever uses character-bigram seeds and graph activation; HybridRetriever adds local BM25 lexical evidence. BM25 indexes body and tags separately and computes statistics from the current visible pool. It adds no model, network, or SQL call.
5. Selection checks literal overlap, tags, graph activation, lexical matches and explicit project facts. Emotional alignment can strengthen existing evidence only. Weight, freshness and recent use affect ranking. An empty selection skips spontaneous recall on detected distress, requests for quiet or listening, conversational pauses and requests to avoid questions or advice. This affects only unsolicited topics on the current turn. Explicit lookups and stored memory remain unchanged.
6. Explicit profile/topic recall may use a recent-memory fallback; when no candidates were selected, eligible inputs may use one deterministic drift candidate. A standalone private greeting or request recognized as an unnamed return skips spontaneous recall so the continuity check can decide whether a follow-up is due. For direct private questions about the speaker’s name, a match on the pinned assistant persona alone still allows the name fallback. It uses the same subject, field and conflict filters. The persona remains pinned and the name still passes through disclosure and budget checks.
7. If ordinary selection returns fewer than min(2, recall_k) items and the query has memory intent, a bounded recent Source fallback may run. It uses Source IDs to query Artifacts with evidence on their current revision, then repeats visibility, validity, and disclosure checks. Source text is never assembled.
8. An internally enabled, read-only `tree_query.py` stage expands selected anchors after Source fallback. It checks current revision, active state, same subject/scope and existing Source IDs for every added memory; traversals and additions have independent caps. Anchors remain first, then scored additions from multiple parent paths, descendants and bounded collateral branches fill at most `recall_k` slots. Existing query relevance, path distance and shared Source support contribute separately; path-count gains are capped. Depth, parent/child fan-out, visited edges and final IDs are independently bounded. Tree errors and detected legacy parent-only links restore the original flat selection. The AstrBot composition root injects TreeService but leaves the internal rollout switch off by default; there is no public configuration or schema change.
9. After disclosure, assemble orders persona, impression, scene, detail, fact, and example content, applies the budget, and returns final_ids / dropped_ids.

Persona selection is independent of impression ranking. Only explicit requests for an overall assessment of the speaker can pin up to two impressions after visibility, validity, date and subject checks. Other questions may still retrieve relevant impressions through ordinary evidence. Self-profile requests match subject_id against a known speaker and applicable owner aliases. Authorship alone is insufficient. Name, occupation and origin questions also require attribute cues in the body. Retrieval, recent fallback, Source supplementation and tree expansion share these constraints before disclosure. The Chinese heuristics cannot verify arbitrary natural-language claims.

Occupation-only questions include colloquial first-person requests about earning a living. They default to current roles. Explicit Chinese references to a former role require a corresponding past marker. The last recognized affirmative job clause determines the time frame of a compound fact. A record timestamp does not establish employment dates.

Even when cross-session private quotations are enabled for the owner, the lower disclosure threshold requires both the exact owner private session and a matching speaker. Matching a user ID in a different conversation does not qualify.

For direct private questions about personal facts or past conversations, AstrBot can add a short instruction within the existing prompt budget. Polite introductions can precede an explicit recall question. When fully disclosed memories reach the prompt, the instruction asks the model to address the user in the second person. If evidence is missing, it asks the model to acknowledge uncertainty and avoid generic advice. Without a memory block, the instruction alone records no memory injection. It never looks up withheld facts and cannot guarantee model compliance.

Broad Chinese self-questions about current work can retrieve an explicitly stated ongoing project. A matching fact adds 0.65 evidence points without bypassing subject, validity, privacy or budget checks. Questions asking for an exact occupation, industry or position cannot use a project as a title. Explicit roles take precedence, even when their conflict remains unresolved.

For Chinese questions about names, forms of address, occupations and origins, `profile.py` requires affirmative body evidence. First-person preference questions check the subject and, where explicit, cues for the activity or object. Ordinary factual Source supplements need lexical overlap. Conversation recaps and profile requests can use recent evidence subject to their existing scope and attribute checks.

For explicit questions about document names, birthdays, recipients and schedules, `attributes.py` parses complete assertions. Schedules are separated by topic. An explicit next-week schedule must match a claim recorded this week. Only a supported rescheduling, recipient change or explicit correction can resolve conflicting values. Relative dates cover limited Chinese phrasing.

When active values disagree, `conflicts.py` reads up to 64 linked Sources in one batch and favors the speaker’s own evidence in the current conversation. Conflicting local claims require a strictly later explicit correction supporting the new value. Ties between values, missing evidence and unresolved conflicts withhold contested rows. This also covers additional rows discovered by Source fallback. Queries never rewrite history. The heuristics do not cover every alias, concurrent job or complex sentence.

Source fallback recency compares absolute instants for offset-aware timestamps; naive timestamps retain local wall-time comparison in the runtime's timezone. Original Sources are not rewritten.

## Disclosure and delivery

core.disclosure combines context affinity, subject fit, scope prior, sensitivity, and relevance into full, paraphrase, hint, or silence. Lower than full uses fixed generic sentences, not the original text or tags. Being selected does not mean an item made the final block; injection does not prove that the model used it. `RecallService` may inject one `PrivacyPolicy` for candidate graph/BM25 scope priors and disclosure/safe wording of selected, pinned, and fallback memories; the default preserves existing rules. A policy failure withholds the affected memory. Persona trust and designated one-time delivery remain separate existing rules.

family=secret never enters the ordinary candidate pool. A memory with scope=shadow can only use a masked expression. family=designated has a separate private-chat + trigger + unused-delivery check; given is committed only if the text actually appears in the final block. Admin diagnostics use dry_run and do not consume one-time delivery state.

## Observability

The returned info includes mode, candidate count, gate outcome, disclosure levels, fallback mode, final_ids, dropped_ids, Source-fallback counters, and, when enabled, content-free tree counts/rejections/fallback status. Normal logs should contain only counts and IDs, never Source text or private assembled content.

## Explicit interfaces and side effects

`recall/domain.py` explicitly exports supported queries, retrieval/assembly entries and the context-injection writer; `recall/ports.py` reuses existing app repository/cache/retriever protocols. Legacy imports remain valid. `query_block()` and `RecallService.query()` are pure memory queries: cache/Source/version reads and derived in-memory indexing are allowed, but no memory commit or given-state update occurs. Preview uses the pure query.

`record_context()` / `RecallService.record_context_injection()` are explicit writes. They mark designated memories only when their body occurs in the final block and their IDs survived assembly. The meaning remains **body included in model context**, independent of later model or send success. AstrBot calls recording after attaching the block to the request. Deferred/proactive runtime calls the optional generic `MemoryContextRecorder` immediately before model invocation; Runtime has no designated-domain rules.

Legacy `build_block()` and `RecallService.build()` retain their parameters, return shapes and default query-plus-recording behavior; `dry_run=True` stays read-only. This compatibility side effect must be considered when adding new callers. Runtime context construction uses the pure service query.

| Files | Responsibility / effects | Logical complexity and coupling |
|---|---|---|
| `pipeline.py` | Candidate → scoring/filtering → disclosure → assembly; compatible write wrapper | Medium/high: coordinates existing rules, no duplicated query implementation |
| `selection.py` | Config interpretation, speaker identity and recent-memory fallback | Low: pure rules, subject affinity is a ranking signal |
| `tree_query.py` | Bounded, read-only, same-identity tree additions with current evidence and version checks | Medium: uses injected tree/store readers; never renders content |
| `source_fallback.py` | Bounded evidence reads → current Artifact discovery | Medium: reads only, no raw Source body injected |
| `disclosure.py` | Apply shared privacy decisions and safe wording overrides | Medium: one disclosure stage before rendering |
| `context_recording.py`, `designated.py` | Explicit context inclusion records and existing private/trigger guards | Medium: versioned writes separate from queries |
| `retriever.py`, `bm25.py`, `seed.py`, `tokenizer.py`, `spread.py` | Derived lexical/graph signals, index invalidation and bounded expansion | Medium: no model/network calls or business writes |
| `score.py`, `gate.py`, `intent.py`, `temporal.py` | Existing scoring, evidence, intent and date rules | Medium: formulas, thresholds and time behavior unchanged |
| `assemble.py`, `history.py`, `drift.py`, `scope.py` | Narrative budget, optional impression history, spontaneous recall and explicit candidate access | Medium: caller supplies candidates/resources |

`tests/test_recall_context_integration.py` covers pure reads, compatible default writes, explicit repeated recording, budget-dropped bodies and model/send failure timing. `tests/test_recall_interface_contract.py` covers the approved export set and optional generic runtime capability; fresh import-order tests cover top-level and plugin namespaces. Existing privacy, scope and frozen BM25 acceptance remain required; these tests are not live-model quality evidence.

## Context-record recovery

`RecallService` owns one `ContextRecorder` for process-local pending inclusion commits and cache-only repairs. Query metadata includes the designated IDs and observed revisions that survived assembly; recording retains that revision and original timestamp. A failed database commit stays pending. A changed revision or CAS conflict is discarded rather than rebased onto new text. Database success consumes the pending commit before any cache operation and counts as one committed marker even if cache refresh fails.

Pure queries read current designated database heads without filling cache. A failed designated read withholds that item; stale cache cannot re-inject an already committed given body. Cache-only retries read the newest database version and never issue another delivery commit. `retry_writebacks()` completes prepared persistence without recalling, generating or sending again; existing background cadence and shutdown delegate it independently of extraction/speaking switches.

Legacy `mark_given()` and `record_context()` attempt through the same implementation once. Callers needing later compensation retain a `ContextRecorder`, as RecallService does. Recovery is process-local, with no new schema/jobs or crash/multiprocess guarantees. `tests/test_recall_failure_recovery.py` covers failed commits/reads, continuous cache failures, newer heads, stale/conflicting receipts, legacy counts and shutdown compensation. Reverting this recovery commit needs no data migration.

Committed-ID cache repair is shared through `app.CacheRepairs`; the composition root injects the same instance into checkpoint, extraction, context and maintenance writers. Business plans remain with each use case, and per-owner counts keep unrelated repairs out of checkpoint pending totals.

`designated_policy.py` owns pure trigger, given-state and private-chat predicates. `designated.py` retains legacy aliases and the one-shot recording entry; the recorder depends directly on policy, removing the internal implementation cycle.
