# WebUI: Management API and Dashboard

## Layers

- `webui/` keeps host-neutral jobs, journal, trace primitives, and management dispatch in `console_api.py`. The independent HTTP boundary lives in `adapters/console/`; AstrBot management routes remain in `adapters/astrbot/web.py`.
- services/management_service.py implements framework-independent catalog, detail, edit, persona bootstrap/rollback, and recall-diagnostic use cases.
- dashboard/ is the React/TypeScript management interface, organized around memory library, control/diagnostics/logs/run traces/persona evidence workspaces.
- The AstrBot page bridge sends authenticated host requests to the plugin API. The standalone page uses a configurable HTTP API and administrator token. Mock mode operates only in memory.

## Independent HTTP boundary

`scripts/console_http.py` starts `adapters/console/server.py`. Its `runtime.py` composes the existing Store, Cache, RecallService, ManagementService, StatusService, and PersonaPacks. Production operations use application services; HTTP dispatch accesses no database and imports no AstrBot modules. HTTP connections read and write concurrently; parsed requests run serially on one management worker, which also creates and closes SQLite. Idle connections and incomplete request bodies do not occupy the database worker. Shutdown drains connection handlers before closing the database.

`openapi.yaml` defines `/manage/<action>` paths with `/api` and `/astrbot_plugin_seekmemory` server prefixes. Existing AstrBot URLs, request bodies, and error envelopes remain compatible. Every standalone API read and write checks the Bearer token, Host, and origin. Binding is local, development origins require explicit permission, request sizes are bounded, and token-bearing requests disable caching and redirects. Static serving exposes only built entry files and assets, never the data directory.

The frontend `management-client.ts` shares Zod response validation; `http-client.ts` and `astrbot-client.ts` implement HTTP and host transport separately. Components receive only ManagementClient. Standalone tokens never enter URLs, logs, or browser storage. Disconnect cancels requests; a 401 returns to the connection page. Optional status field `capabilities.maintenanceTasks=false` disables background tasks that the standalone service does not start. Older hosts without the field retain existing behavior.

## Management writes

Management detail may display Artifact text, version snapshots, version-scoped evidence, Sources, and ledger data. An edit must include the read-time expectedRevision, confirmation, supported payload/scope/state, and a reason. The backend validates the family and commits through ArtifactStore; a revision race returns a conflict. The WebUI never writes SQL or Cache directly.

Persona rollback loads historical content and creates a new revision on the same stable ID; it never deletes history. A merged ordinary Artifact cannot be restored independently. While a maintenance task is running, edit and rollback are rejected to avoid concurrent changes.

## Diagnostics and observability

Recall diagnostics reuse RecallService with dry_run, skipping designated given-state writes. They do not call a model or alter memory. The status provider check verifies configuration only and does not send a model request.

Jobs limit manual and scheduled maintenance to one active task. Journal stores bounded business-stage events and error types/source locations. Agent Run Trace is stored separately by TraceStore with an allowlist; capacity Trace is another in-memory ring. These streams have distinct purposes and must not store message text, model responses, or tool arguments/results.

The root openapi.yaml is the management API source of truth. dashboard/src/contracts/generated.ts is maintained by code generation, while Zod continues to validate runtime inputs. See the [WebUI operations guide](../../guides/webui.md) and [dashboard development setup](../../guides/development.md).

## Run trace queries

Both authenticated entries share `services/trace_query.py` for `GET manage/traces`. It consumes the TraceStore allowlisted snapshot without business-table access or host objects. Requests without parameters preserve the original response. Optional filters combine:

| Parameter | Meaning |
|---|---|
| `run_id` | Exact generated 32-character lowercase hexadecimal run ID; never a user or session identifier |
| `status` | `all`, `running`, `completed`, `error`, or `interrupted` |
| `since` / `until` | Timezone-aware timestamps matched inclusively against the run's last event; the end cannot precede the start |
| `state` | Existing recall-flag filter, default `all`; flags may overlap |

Queries cover only retained events and return every available step of matching runs; time bounds do not truncate the start of a timeline. Capacity and retention metadata remain intact. Invalid filters return 400 without echoing input. The page queries through ManagementClient, clears old results when filters change, and discards late responses. Time inputs use the device timezone. Error events identify recorded failure steps; unfinished runs show only the last known step without inferring a cause. Missing or evicted steps remain marked partial.

There is currently no memory-import task API. Persona-pack import is separate from memory import. The console creates no fictional progress; task status awaits an actual service interface.

## Persona console read models (GitHub #82 / #83)

All routes below use the existing authenticated `WebRoutes` boundary. OpenAPI is
canonical; the production page adapter validates responses with Zod.

| Action | Bounded output / command |
|---|---|
| `GET manage/graph` | Up to 120 active artifacts ranked by weight by default, at most 240 real/derived associations; no Source body; secret/designated/shadow labels masked |
| `GET manage/impressions?offset=0` | 100 latest impression cards grouped by subject **and scope**; identities are not merged across privacy boundaries |
| `GET manage/dream` | Latest 100 runs, whitelisted metrics only; absent triage metrics remain null, never fabricated as zero |
| `GET manage/packs?collection=official&offset=0` | 24 canonical persona-file summaries; `mine` reads only the plugin data directory |
| `GET manage/pack?reference=official/big_fish` | Validated canonical persona file, up to 64 KiB |
| `POST manage/persona` | Explicitly confirmed `install`, `import` or recoverable `remove`; all reject while maintenance is active |

Pack detail includes a SHA-256 `digest` of the normalized complete bundle. Install requires
`expectedId`, `expectedRevision` and `expectedDigest`; changed preview content
returns 409 before any write. The already-verified seed delegates to the existing
bootstrap path. Import saves a blueprint only. Replacing an existing local pack
requires its `expectedVersion` and a different new version; a backup is retained.
The local pack file adapter publishes complete files atomically and never writes
Artifacts, Sources, ledger rows or model requests. Official packs are immutable.

The home event feed reuses `manage/traces`; it does not create a second speech or
message-body endpoint. Existing detail/update/diagnose/task contracts remain intact.


The persona console also consumes `POST manage/rollbackPersona` with
`{id, revision, reason, confirmed}`. It compares current and selected text before
confirmation and refreshes status after success. The existing management service
creates a new revision and records the reason in the ledger; history is preserved.
The route is now declared in OpenAPI and validated by the production client.
Dream renders `budget.stopped` and `dream_enabled` explicitly, rather than treating
a budget-limited run as full completion or disabled scheduling as active.


`GET manage/packArtwork?reference=…` returns bounded PNG base64 through administrator authentication. `GET manage/packExport?reference=…` exports a complete pack without exposing the data directory. Catalogue responses carry only an optional content-free artworkRef, not image bytes. `POST manage/persona` adds importPack, preserving confirmation, maintenance exclusion and expectedVersion checks. Its request limit is 3 MiB; other management writes remain limited to 64 KiB. Preview digests cover seed, license and artwork; installation passes the canonical seed and explicit application association to bootstrap. See the [persona seed guide](../../guides/persona-seed.md) for the envelope format.

## Graph snapshot and interaction

`manage/graph?sort=weight|recent` selects at most 120 nodes and 240 associations from all active Artifacts, defaulting to `weight`. Existing `strength.weight` denotes memory strength, not factual accuracy. Missing, nonnumeric, negative or nonfinite weights use 1.0 only for this query; stored data is unchanged. Ties use update time and ID descending; `recent` orders by update time and ID descending. SQL selects bounded headers before joining payloads, without decoding the full library. `total` still counts Artifacts in all states. No `limit` query parameter is accepted; invalid sort values return 400. No index, persisted field or public configuration is added; large libraries still incur a sorting scan.

The graph page offers sorting, display counts, kind highlighting and sphere interactions; detailed search and filtering belong to Library. Loading or refreshing reads one snapshot of at most 120 nodes. Display defaults to 80 nodes, with 40/80/120 options. The frontend preserves server order. Changing the display count is local and does not trigger another request or prefetch a larger snapshot. Changing sort reloads the snapshot and discards stale responses. For an explicit `#/memory?node=…` link, a target loaded beyond the display prefix replaces the last displayed node, retaining the other ranks and the count cap; changing sort/count or resetting restores normal ranking. The node browser supports arrow-key navigation, Home/End, Enter to expand details, Escape to clear, and Shift plus arrows to rotate. Accessible options use only masked graph labels, and protected nodes retain the explicit detail guard. Library `#/library` and graph `#/memory` are separate top-level entries; legacy `#/system` and `#/system?section=memory` still open the library. The System entry now opens runtime/tasks. The sphere mesh is decorative; selected associations and neighborhood isolation use real graph edges. Reduced motion skips the entrance and continuous animations; a pause control also stops motion.

Saving a persona blueprint uses `crypto.getRandomValues` for random IDs on ordinary HTTP pages, without requiring secure-context `crypto.randomUUID`. Host login and API authentication remain required.

## Persona Studio and application baselines

The active-persona form edits name, text, expression style and boundaries; advanced JSON and audit tools remain available. Editing appends a revision on the same Persona ID, preserving other payload metadata and version evidence. When trusted evolved text is edited, the backend saves a new authored revision using existing seed origin/said_by semantics and removes stale base_text, behaviors, synthesis and change_reason; later growth starts from the edited text. Name/style/boundary-only edits keep growth provenance. Seed identity, pack association and evidence lineage remain; legacy trusted behavior personas without a seed identity use their own ID as the authored configuration identity without inferring a pack. Corpus count/hash without corpus content remain in the historical growth revision and are cleared on the new authored baseline. Historical revisions and Sources are unchanged, and existing disclosure trust requirements remain in force. Saving a pack only saves a blueprint; applying it is a separate confirmed action and does not merge growth automatically.

My Packs supports create, edit, save-as, import and saving the current persona. Official packs remain read-only and can be copied to a personal pack with a new ID. Authored examples, structured style, locale, rating, license and provenance are preserved; unsupported imported fields are rejected explicitly. `GET manage/packLookup?reference=mine/<id>` returns the complete pack and content digest, both null when absent, independently of the 24-item catalog page. Forms carry the read version and digest automatically; authors still edit the new version. The file adapter uses a shared `.write.lock` to serialize cooperating processes, compare and publish atomically, retaining old files in `.trash`. Version or content conflicts return 409. After a failed save, the form rereads the exact reference and requires reload/review only when its digest differs from the original baseline. Validation/network failures retain an editable draft and its original comparison token for correction/retry. Retrying an initial read preserves the draft; only explicit conflict review replaces it. Blank versions receive an inline error, and surrounding whitespace is trimmed consistently with the backend.

Authored text supports 20,000 characters; unchanged evolved text may retain its appended growth beyond that limit. For ordinary updates, the complete persona payload, including retained metadata and duplicated deterministic base text, is limited to 192 KiB of compact, non-ASCII-escaped JSON encoded as UTF-8. The form checks the same byte limit before sending and provides an actionable size error. Other families retain the default JSON serialization limit of 50,000 characters. Both HTTP adapters share transport limits: 1 MiB for update, 3 MiB for persona pack operations and 64 KiB for other writes, including JSON escapes and command fields. Rejected oversized edits leave cache, history and ledger unchanged.

New applications add optional `pack_application` metadata to the existing persona payload: reference, version, pack_digest, settings_digest and artwork_digest. References include `official/` or `mine/`. The complete digest covers the canonical seed, license text and artwork. The settings digest separately covers name, text, style and boundaries, excluding version, license, provenance, examples and artwork. JSON digests use UTF-8, sorted keys and compact separators; artwork digests hash the validated PNG's canonical base64 ASCII. Regular revisions, both growth policies and historical rollback retain this metadata; ordinary management edits cannot forge or remove the association.

Status exposes packApplication or null, including the current settings digest. Labels distinguish the applied pack, changed active settings and a different saved pack version. Same-version edits can also distinguish settings changes from assets/other metadata changes. Legacy seed ID/version cannot prove a collection or content association: older records remain unknown without inferred backfills from matching names or history.

Apply previews read the current persona detail and compare name, text, style and boundaries. Confirmation sends that detail's ID/revision and the reviewed pack digest. Cancel writes nothing; a conflict clears confirmation and requires reload. Applying appends a revision, replaces settings and retains history, without merging growth.

Home always uses the bundled blue-haired chibi character `dashboard/src/assets/ds-chibi-head.webp`, independently of the active persona or pack artwork. Studio resolves artwork through the explicit association and sends expectedDigest to `manage/packArtwork`; the service checks the image against the applied digest. License/text-only changes keep a still-matching image. Replaced artwork, removed packs, missing artwork and unknown associations use a neutral placeholder, never another same-ID pack. Only reapplication adopts new artwork.

The Lead selected an additive compatibility strategy: no SQLite schema change or legacy backfill, and no change to seed JSON or `seekmemory.persona-pack/v1`. Installation metadata stays in the persona payload and is excluded from blueprint exports. Code rollback retains files and all persona revisions; older code may ignore or lose the new association during growth, after which it is shown as unknown. Explicit reapplication establishes a new verified association without resetting data or deleting history.
