# store: Persistence and Derived Read Models

## Responsibility

store is the only SQL boundary. [store/composition.py](../../../../store/composition.py) composes one SqliteDatabase connection with domain repositories; sharing the connection gives cross-table writes explicit transaction boundaries.

## Repository ownership

| Repository | Persisted data |
|---|---|
| ArtifactRepository | current nodes, content blobs, artifact_versions, revision-scoped artifact_evidence, edges, state_events, and commit ledger |
| SourceRepository | immutable Sources and read-only Source queries |
| ExtractionRepository | extraction_state projection, retries/backoff, deferred/extracted/dead transitions |
| LedgerRepository | append-only hash-chain entries and verification |
| RuntimeStateRepository | mutable per-session runtime state |
| RuntimeEpisodeRepository | append-only runtime outcome and content-free action metadata, with shared retention cleanup |
| DreamRepository | daily Dream status and summary |
| StoreMetricsRepository | read-only capacity counters |
| RelationshipEventRepository | content-free candidates, decisions, verifier version, and Source IDs in `relationship_events` |
| TraceStore | separate bounded JSONL Agent Run Trace, outside the Artifact version chain |

SqliteDatabase owns schema creation and migrations; repositories share its connection and do not open separate database files. Opening the database applies the schema and compatibility migrations.

## Transaction boundaries

- Artifact commit checks expected_revision and the next revision, then writes the blob, node head, version snapshot, revision-scoped evidence, state events, and ledger entry in one transaction. commit_many wraps a group of writes in one transaction; any failed write rolls back the group.
- Extraction admission writes the Source blob/row and queue state in the same transaction. Queue text is reconstructed by joining Sources; success and failure change queue state but never delete the original message.
- Source IDs use idempotent inserts, so retries do not create a second original-message row.
- Relationship candidates enter an idempotent queue keyed by event ID and verifier version. A pending event can become verified or abstained; only verified events can produce relationship Artifact revisions. Historical Sources and V1 versions are never overwritten.
- Model/provider failures retain pending rows with `retry_count` and UTC `next_attempt_at`; due selection is bounded and orders fresh candidates against deferred retries by actual time. Existing `relationship_events` tables gain both columns with defaults (0, empty) and a due index on open, without rewriting Source or V1 history. After V2 writes, back up before reverting to older code and set `relationship_mode=off`; older code does not honor the new retry schedule.
- Runtime action rows extend `runtime_episodes` with nullable action identity and status metadata. Startup preserves existing audit rows and replaces global run ID uniqueness with a unique index on session and nonempty run ID for ordinary episodes. Failed index replacement rolls back. Action rows may share a run ID. A partial unique index permits at most one terminal outcome per action, and a trigger ignores attempts arriving after that terminal. Action rows use the existing episode pruning limits.
- Back up the database before upgrading. Once sessions share a run ID, rebuilding the old globally unique index will fail. To restore that constraint, stop writes, retain a separate copy of the upgraded database and restore the pre-upgrade backup. That backup excludes later writes.
- `runtime_state` continues storing `SessionState` as a JSON payload; the follow-up window is stored per speaker in `followup_by_speaker`, and legacy quota fields are no longer interpreted as runtime state.

Tree transactions retain `edges` as the current query projection and incrementally add `tree_change_log` with operation ID, plan digest, affected IDs/revisions and before/after edge metadata only (never payload text). They neither assign invented provenance to old edges nor synthesize missing legacy `parent` links. Exact operation retries do not commit again; reuse with a different plan conflicts. Heads, complete inbound snapshots, current Source evidence and bounded acyclicity are rechecked inside the transaction before versions/evidence/ledger/edges/log commit or roll back together. The old `add_edge` remains for non-tree graph edges and test seeds, not production tree writes. Stop new writes before rollback; an old binary that writes tree edges separately must not run alongside new writes and requires a pre-deployment backup restore for downgrade.

Named returns use `SourceRepository.session_user_pages` to check session timestamps and roles before sorting by instant. The coarse date filter permits 16384 metadata rows and the actual window at most 8192 messages including assistant turns. Only user bodies are paged. Each body and its flags must each fit in 8 KiB, with 512 KiB total user text. Missing or excessive evidence, ambiguous timestamps or an ambiguous latest turn suppress the entire cue. Other reads and the storage format are unchanged.

## Cache

Cache holds active Artifacts only and indexes them by family, level, and subject. Recall uses it to build the candidate pool. put/remove/load increment a monotonic version; HybridRetriever uses that version to decide when to rebuild its in-memory index. Cache cannot replace a database commit and must not update before a failed CAS.

Each Cache instance retains at most one ID-ordered snapshot of existing object references. Above 65,536 items it sorts on demand without retaining a snapshot. Inserts, removals, replacements and successful reloads invalidate the snapshot. Each read returns a separate list. Visibility, triggers, validity and disclosure are evaluated per request.

## Recovery and diagnostics

Artifact version snapshots and evidence are audit facts; the ledger hash chain checks ledger continuity. Runtime episodes, Dream state, and Run Trace have separate purposes. A diagnostic timeline is not a substitute for the Artifact change ledger. Legacy row parsing, schema evolution, and repository implementation stay inside store. TraceStore read-only mode validates and filters events in memory, rejects appends, and never creates, prunes, or rewrites files during initialization or snapshots. Producer write mode retains ownership of persistence and retention cleanup.

## Interface and file ownership

`store/domain.py` explicitly exports the repository bundle, repositories, cache, trace and supported ledger helpers. Existing package and implementation import paths remain compatible. `store/ports.py` declares only the cache reader and trace clock; SQLite and filesystem types remain concrete at this external edge. No store file depends on app, services or host adapters.

| File | Responsibility / resource ownership | Logical complexity and coupling |
|---|---|---|
| `composition.py` | Construct repository objects borrowing one owned SQLite connection; `close()` closes it | Low: composition, no SQL |
| `sqlite.py` | Open/close the connection, initialize the existing schema and delegate migrations; keep existing time helpers | Low/medium: SQLite and filesystem edge |
| `migrations.py` | Ordered compatible column, legacy-version, index and trigger steps | Medium: shared migration transaction, unchanged statement ordering |
| `serialization.py` | Existing JSON encoding/legacy decoding; no SQL or clocks | Low: pure conversion, stable persisted bytes |
| `artifact_codec.py` | Artifact row/header conversion; old SQL imports are compatibility aliases | Low/medium: pure conversion |
| `artifact_sql.py` | Existing Artifact SQL templates, without execution | Low: statements only |
| `artifacts.py`, `tree_transactions.py`, `tree_validation.py` | Revision reads and group commits; atomic tree revisions, inbound snapshots, projection and operation log | High: multi-table transaction owner; no cache writes |
| `sources.py`, `extraction.py` | Immutable evidence and queue admission/outcomes; admission shares one transaction | Medium: one queue/evidence owner, no model calls |
| `ledger.py` | Single chain encoding/hash and caller-owned transaction append helper | Medium: stable byte contract, no independent commit inside helper |
| `runtime_state.py`, `runtime_episodes.py`, `dreams.py` | Distinct scheduling state, audit and daily-run transactions | Medium: no memory-policy ownership |
| `metrics.py` | Capacity measurements through the borrowed connection | Low: read-only queries |
| `cache.py`, `run_trace.py` | Derived active-memory indices and independent diagnostic JSONL | Medium: process state/file lock, separate from business truth |

Repositories borrow the connection and never close it. Public writes own their transaction; `_commit_conn`, `write_source_conn` and `append_ledger_conn` join their callers transaction and must not commit independently. Offline reverse-dependency reads return bounded IDs from current active memory `lineage.derived_from`, skipping non-array or malformed legacy JSON and can also read bounded current-revision evidence IDs, without adding an index or writing data. Active tree parent/child reads filter both current memory endpoints in SQL before applying the limit; raw `tree_parents` / `tree_children` still expose untouched stored edges for offline inspection. Neither read mutates edges or migrates legacy data. `set_parent` is an existing separate compatibility column write, not an Artifact revision/edge transaction.

`tests/test_store_interface_contract.py` covers explicit identities, helper compatibility and connection sharing. Existing migration, kernel, extraction, runtime action and import-order scenarios cover behavior; these checks do not execute a live host or model.

## Failure publication and cleanup

Cache rebuilds a complete temporary set of indices before replacing the live view and advancing `version`. A failed repository read or row preparation leaves all old indices and the change marker available. `put()` prepares payload/index keys before removing the prior value. Cache uses the existing single-execution-thread ownership; it does not add a cross-thread transaction guarantee.

SQLite/schema initialization and repository construction close their newly opened connection if any stage fails, including cancellation. Both `commit()` and nonempty `commit_many()` validate the same accepted operation vocabulary before writes; group conflicts still roll back the entire transaction. Schema, migration order, persisted values and time conversion remain unchanged.

`TraceStore.append()` sets `persistence_error` and raises on a failed validation/file write, leaving the last saved in-memory snapshot intact. Host-facing `RunTracer` contains ordinary diagnostic exceptions, so a failed trace cannot acknowledge success or interrupt chat. In producer write mode, diagnostic snapshot reads may compact retained rows; a failed compaction reports its persistence status and keeps the last saved state. These traces are not business commit receipts.

`tests/test_store_failure_recovery.py` covers failed cache reads, partial rebuild/replacement preparation, connection cleanup, invalid group operations and trace replacement failures. Reverting the recovery commit requires no data migration.

### Atomic private review commits

Private controls stream current identities through `private_fact_heads`. A code lookup loads only matching facts. Pages skip ineligible entries and stop at the first eligible result on the next page. Governance and reporting retain the 120-candidate limit in `private_facts`. Corrections, undo, private forget and restore check active dependents and tree edges in a `BEGIN IMMEDIATE` transaction. Downgrading retains older facts but may make them inaccessible through private commands.

`ArtifactRepository.commit_profile_group` rechecks the root, all active descendants, revisions, evidence, speaker and aggregation edges in one write transaction. Parents must precede children on unique paths, and each active child set must match. All members share a digest of membership and command in the existing ledger reason. Nested groups also bind the parent edges. Direct groups retain the original digest so previous corrections can still be undone after an upgrade. Undo verifies the latest non-reinforcement operation for each member and rejects missing members even when only the root remains. The initial write reserves an evidence slot for undo. No migration is required. Older releases read the revisions but cannot undo the group, so undo before downgrading if needed.

`ArtifactRepository.commit_reviewed_forget` opens its own `BEGIN IMMEDIATE` transaction and checks current heads, evidence links, immutable sources, dependencies and tree edges for the retained and retiring items together. The retained head stays untouched. The remaining one to three entries use the existing `forget` operation and `forgotten` state. Versions, evidence links and ledger entries commit together. Failure rolls back the batch and cache updates follow a successful commit. The existing limit of 64 source IDs per item must cover the preview, all verifications, final confirmation and a future restoration.

`verified_private_forget` checks current evidence and revision-specific review ledger entries before restoration and history display. Restoration uses `revise` to append an `active` revision. No schema, configuration or data migration is needed. Older versions keep forgotten items out of recall but cannot recognize the batch confirmation commands. Restore any desired items individually on a supporting version before downgrading.

### Read-only timeline inputs

The timeline reuses `private_facts`, `current_evidence_ids` and `sources_by_ids` to inspect current evidence links and existing dates. It never writes an expired state, a timeline table or another history copy. Cutoffs affect validity at read time. Forgotten entries remain excluded. Rollback requires no data migration.
