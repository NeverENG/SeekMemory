# perceive: Dialogue Buffering and Extraction

## Responsibility

perceive turns pending dialogue into evidence-checked, family-validated Artifact candidates. Prompts, parsing, topic buffering, importance triage, and model adaptation live here; IngestService owns production database writes.

## Buffer and topics

Buffer is an in-memory view of the Source-backed extraction queue. With a repository, admission persists an immutable Source and extraction_state together; queue state does not duplicate text. Legacy pending.json is kept only for migration and no-repository compatibility.

In repository mode, admitting an already-known Source ID does not publish another in-memory pending row or reset the idle clock when no extraction_state row was inserted. An existing pending row keeps its original topic; replay cannot promote deferred work or revive extracted work. Legacy file-only behavior is unchanged, and different Source IDs are not assumed to represent the same host event.

Topics are built within one session. A user and actual reply are paired through reply_to, and the assistant reply inherits the parent topic. If the parent Source has already been processed, it can be read as pairing context without being queued again. Without a reply relation, a gap over 90 minutes or character-bigram Dice similarity below 0.12 starts a new topic. Topic TTL is an extraction trigger, not a Source-retention deadline.

## Extraction pipeline

1. IngestService selects pending topics, or Dream triage selects higher-value topics.
2. ProviderChatModel maps ChatRequest to the host provider. The extraction prompt requests a structured JSON array and checkable Source IDs.
3. parse_response_checked distinguishes a valid empty array from an empty response or invalid JSON. Invalid responses remain retryable; they are not treated as “nothing to remember.”
4. build_plan validates evidence IDs, resolves subject_id, scope, event time, and strength, deduplicates within a subject/scope boundary, and validates the Artifact family payload.
5. For same-session multi-topic batches, every item must cite evidence from its own single topic in that batch. A behavior memory also needs a valid pair consisting of an assistant Source and its actual user parent.
6. ExtractionPlan returns ordinary Artifacts separately from ten relationship candidate types. Candidates require exact user Source evidence within one speaker/topic boundary and never become ordinary memories. IngestService queues them idempotently with Source time and subject in `relationship_events`. Weekly independent ChatModel verification decides verified/abstain; model failures stay pending, and quoted, third-party, and unsupported repair cases are evaluated as false-positive risks. Ordinary Artifacts still follow CAS commit, Cache, and edge linking.

For a repair, verification offers at most three preceding verified negative events for the same subject, ordered by actual UTC instant (newest first). A model-selected event outside that evidence window is abstained, not linked by inference.

Extraction trust boundary: the application supplies actual message metadata (role, ID, time and `reply_to`) from the host/Source to `dialogue_of()`; metadata fields also have control characters escaped in the model-facing projection. Raw bodies are always **untrusted data**, rendered as a one-line JSON string after each message header. Newlines in metadata or bodies, and forged roles/IDs and instructions inside a body, cannot create another message row. Extraction rules live in the system prompt; model output still passes JSON, evidence-ID, same-session/topic and behavior-pair checks before it can become an Artifact. Encoding does not guarantee immunity to semantic injection and does not change original Sources, memory formats or replay deduplication; recall owns its own content trust boundary.

Subject normalization applies only to newly extracted candidates. An exact `user(id)` label with kind `owner`, `speaker`, `third_party`, or unspecified is unwrapped only when the candidate's own cited, same-session user Source verifies that speaker_id. Compatible facts without citations use only current input Sources, never unrelated context. Normalization precedes deduplication and construction so payload and header use the same subject. Unverified, nested and non-user labels, and self/world/relation semantics are not reassigned to the owner; source-less legacy input gains no verified identity. The prompt requests bare IDs.

The chosen compatibility strategy is **future extraction only; preserve existing data**. No existing Artifact, Source, version or ledger is migrated or rewritten, and schema, configuration keys, disclosure thresholds and recall reads are unchanged. Existing wrapped subjects may still receive reduced disclosure; revision or re-extraction needs a separate decision. After rollback, new bare IDs remain readable, but future extraction may again save wrapped labels.

## Dream triage and recovery

importance.py uses deterministic rules to rank identity, preference, relationship, plan, privacy boundary, significant event, and user-correction signals. Assistant behavior contributes only when the same topic also has user text; assistant-only topics do not independently trigger model work. This triage is used only by Dream and does not change ordinary nightly/idle FIFO topic selection.

After success, queue rows become extracted. Model or commit failures keep them pending for backoff and retry; exhausted rows become dead for management review. The original Source remains available as evidence.

## Interface and file ownership

`perceive/domain.py` explicitly exports supported entries; `perceive/ports.py` reuses existing app cache, Source, extraction-queue and model protocols, and declares the legacy provider call shape. Old implementation paths and helper aliases remain available. These entry files have no business implementation.

| Files | Responsibility / effects | Logical complexity and coupling |
|---|---|---|
| `buffer.py` | Queue admission, pending projection and confirmation; legacy file coordination | Medium/high: owns the live projection, borrows repositories |
| `buffer_policy.py` | Topic continuity, existing thresholds and ISO parsing | Low: pure input rules, no I/O |
| `buffer_codec.py` | Legacy row conversion and Source-ID projection deduplication | Low: pure conversion |
| `pending_file.py` | Legacy JSON file and read/write error status | Low/medium: filesystem edge, no queue/model calls |
| `absorb.py` | Parse → validate evidence → deduplicate → construct `ExtractionPlan` | High: one pure plan owner, cache reads only; no memory writes/model calls |
| `extraction_rules.py` | Existing subject, event-time, strength and urgency calculations | Medium: pure rules, unchanged time/algorithm behavior |
| `dialogue_evidence.py` | Dialogue rendering and exact immutable parent reads | Medium: Source reads, never re-queue parents |
| `extract.py` | Existing prompt construction and parser/deduplication compatibility aliases | Low: no model invocation |
| `response_parser.py`, `duplicate_policy.py` | JSON recovery and literal identity-scoped duplicate rules | Medium: pure conversion |
| `behavior.py`, `relationship.py` | Evidence/category and relationship observation validation | Medium: no score mutation or persistence |
| `importance.py` | Deterministic Dream topic scoring/ranking | Medium: existing thresholds and categories, no writes |
| `model.py` | Compatible `ProviderChatModel` provider adapter | Low: external call, timeout and cancellation; caller owns provider |
| `compress.py`, `calls.py` | Legacy pure compression helpers and bounded content-free call logging | Separate compatibility roles; compression has no production extraction caller |

The provider adapter stays at its original path to avoid an engine → adapter → engine import cycle. The prompt specifies bare subject IDs; evidence pairing, scope semantics, scoring values and time conversion remain unchanged. `tests/test_perceive_interface_contract.py` and fresh top-level/plugin import-order checks protect interfaces; extraction, privacy, queue, topic and HTTP scenarios exercise behavior without live paid model calls.

## Pending publication and file recovery

Buffer prepares all queue rows and their existing timestamps before replacing the live projection. Repository-read or row-conversion failure preserves the prior rows and idle marker. Legacy JSON is serialized into a same-directory temporary file, closed, and atomically replaced; failure preserves the old file and removes temporary output when possible. The JSON layout and migration identity remain unchanged.

Legacy add/take/topic-take/restore/confirmation save their proposed view before publishing it. A failed save raises `OSError("pending_save_failed")`, exposes `save_error`, and retains the old in-memory rows; `save()` still returns its explicit boolean result. Queue confirmation failure retains the projection, and retry consumes only the original supplied rows, preserving new input and immutable Source. Source-less confirmation uses original row identity so a newer equal row survives. These guarantees apply within the current process, not a new durable task system.

`tests/test_perceive_failure_recovery.py` covers file replacement failures across five operations, failed/partial projection reloads, source-less duplicate input and queue-confirmation retries. Reverting the recovery commit requires no data migration.

## AstrBot backlog and write retries

AstrBot checks capacity for both user and assistant messages. Deferred messages retain Source evidence and stay outside the pending view until release. The repository-backed view holds up to 512 rows, a count limit with no byte guarantee. Other queued messages remain in SQLite. Reload starts with the oldest page. Confirmation refills a view below half capacity, and a flush with no eligible topics can advance to the next page. Parent topic lookup outside this window requires an exact Source ID, matching session and user role. Gateway subject-specific pulls and legacy file-only buffers keep their existing behavior.

Pending input, reply and audit writes each have a separate 256-entry limit. During an outage the process retains accepted entries until writes succeed. A full queue rejects new identities with an explicit write error while allowing existing identities to retry. Host callbacks log failures without message content. Queued writes that have yet to reach durable storage may be lost on process exit. Restore storage and extraction first, allow pending retries to finish, then handle explicitly rejected inputs. Older code can read the same queue but may load the entire backlog again.
