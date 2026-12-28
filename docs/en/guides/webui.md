# WebUI Operations

## Open the console

Install the SeekMemory Release plugin and reload it in AstrBot. Open the management interface from the SeekMemory plugin card's plugin-view entry. Plugin configuration remains in the AstrBot configuration page. Opening a static HTML page or running pnpm dev:host does not connect to the production plugin; use dashboard Mock mode for local previews.

The AstrBot entry requires the host's authenticated administrator context; the standalone entry uses a separate administrator token. The interface can read the complete memory catalog and original evidence, so use it only in a trusted admin session.
The plugin and its Dashboard have separate host requirements. The AstrBot 4.24.1 Python package lacks `astrbot.api.web`, so SeekMemory skips management route registration. If the log reports “宿主不支持插件 Web API”, use a host with that API. The management API integration tests passed on 4.30.5.

The standalone home page uses the status returned when you connect. It offers initial persona selection only when the engine is ready and has no current persona. If the engine is starting, refresh from the sidebar later. If reading status fails, choose “重试连接”.

The console loads additional page scripts when you open those pages. If a page fails to load, select “重试” or switch pages from the sidebar without disconnecting.

The console loads the editor when you first open “编辑与审计”. If loading fails, retry in the drawer or press Esc to cancel. A late response will not reopen a cancelled editor.

The sidebar refresh button reads the console status again. Switching pages, opening an editor or entering text while waiting discards the late refresh. If the read fails, the current page stays open and you can select “重试刷新”. Expired sessions still disconnect.

## First-run guide

### AstrBot owner chat

Open “系统 → 运行与任务” and expand “AstrBot 接入向导”. The home page also links to setup before binding. Existing owners start with the guide collapsed.

1. Check the engine, ledger and journal. Resolve any errors first and keep a backup if ledger verification fails.
2. Configure a default chat model in AstrBot. After binding, the guide checks the owner chat's model configuration. It makes no model request. Send an ordinary chat message separately to test generation.
3. Enable the plugin and platform adapter. Send “记忆帮助” in a QQ Official Bot, Telegram or WeChat private chat to see the setup steps. Telegram also accepts `/sm`. Viewing help does not request a code. Send “绑定主人” in your own private chat with the bot and confirm the eight-digit binding code in the dashboard. If prompted, reload the plugin and reopen the dashboard.
4. Send `/sm_check` in the same owner chat. Within five minutes, reply with “确认收到”, a space and the six digits from the receipt. Select “刷新验收” in the guide. Each private chat has a 15-second retry interval. If no receipt arrives or three entries fail, wait until the interval ends and send `/sm_check` again. Reply with only the last line of the latest receipt.
5. Completion requires the first three steps and confirmation of the latest owner receipt. The five-minute platform totals include other chats. A normal SDK return does not prove delivery. Other users cannot confirm the owner receipt. Expired checks can be repeated without reinstalling or rebinding.

### Standalone gateway

Open “网关连接详情” from the header and follow “DSH 接入向导” to check the gateway, adapter and host model. This flow needs no AstrBot owner. Confirm that you configured a chat model in DeepSeek Harness. Leave the drawer open, send an ordinary message and wait for both capture and recall counters to increase in the current window. Confirm that you received the reply. Resolve HTTP or host errors before restarting the count. Update the gateway if host error counts are unavailable. Closing the drawer, losing the connection or restarting the count clears the confirmations. The guide verifies setup only. Use recall diagnostics to check memory matches.

The wizard shows capture and recall requests separately. If only capture appears, wait for the conversation to finish. Capture-only users can stop here. For recall, check the DSH adapter’s `injectRecall` setting. If only recall appears, send a plain text message and check the host logs if capture stays at zero. Neither signal alone completes verification.

## Build the local gateway bundle

Before opening the Dashboard, the launcher checks the scripts, styles, fonts and images for this build. In a source checkout it attempts a rebuild when files are missing or damaged. If the launcher reports incomplete Dashboard assets, verify the ZIP checksum and extract the complete bundle again. Keep your memory directory intact.

In a clean checkout run `pnpm --dir dashboard install --frozen-lockfile`, `pnpm --dir dashboard build` and `python3 scripts/package_gateway.py`. This builds `dist/seekmemory-gateway.zip` and its `.zip.sha256` checksum locally. You can also download both gateway files from the same [GitHub release](https://github.com/NeverENG/SeekMemory/releases). If a release offers only the AstrBot plugin, follow the build steps above.

Before extracting, put `seekmemory-gateway.zip` and a trusted builder’s `seekmemory-gateway.zip.sha256` in the same directory. Run the appropriate command there (use `cd dist` first after a local build).

- macOS: `shasum -a 256 -c seekmemory-gateway.zip.sha256`
- Linux: `sha256sum -c seekmemory-gateway.zip.sha256`
- Windows PowerShell: `Get-FileHash .\seekmemory-gateway.zip -Algorithm SHA256`. Compare the Hash value with the first field in the checksum file, ignoring case.

A checksum verifies file integrity only. If the source is unknown, the trusted checksum is missing or verification fails, stop and obtain a fresh copy from a trusted source. After verification, extract the entire bundle and enter `SeekMemory-Gateway`.

Optionally pass `--tag vX.Y.Z` to the packaging command to check `metadata.yaml`. A mismatch leaves previous artifacts untouched.

### Check packages and upgrades offline

Run the following commands with Python 3.10+ from a trusted source checkout or an existing trusted Gateway folder. Keep the original ZIP filename and place its trusted checksum alongside it. Use `SHA256SUMS` for the plugin or `seekmemory-gateway.zip.sha256` for Gateway. Do not run scripts from the candidate ZIP before verification.

```bash
python scripts/check_upgrade.py dist/astrbot_plugin_seekmemory.zip --astrbot-version 4.30.5
python scripts/check_upgrade.py dist/seekmemory-gateway.zip --installed /path/to/SeekMemory-Gateway
```

Substitute the actual paths and AstrBot version. Either package accepts `--installed` pointing to an existing program folder of the same kind. Omit it for first installation. Without `--astrbot-version`, the check only displays the minimum host requirement. It makes no network requests, never extracts or runs ZIP contents, leaves user settings and databases unopened and makes no installation changes.

- Exit 0 means the selected file checks passed. A checksum alone cannot establish provenance. Matching program files cannot guarantee compatibility with existing data.
- Exit 1 indicates an integrity or package failure, mismatched product, unsupported host version or downgrade. Stop and resolve the reported issue first.
- Exit 3 requires manual review. Examples include changed schema files, removed settings, changed setting types or defaults and known missing management APIs. Review migration and rollback notes, stop the host, retain the old package and back up the entire data directory before switching.

### Offline upgrade and rollback

Use trusted tools from 0.8.0-rc.3 or later. Earlier preflight tools can miss changes to `store/migrations.py`. A migration script difference triggers review even if the schema file is identical. For example, rc.2 introduced audit uniqueness by session and run ID. Once two sessions share a run ID, the original global unique index cannot be recreated directly. Program rollback leaves the database and its indexes unchanged.

After reviewing the migration and testing an independent backup, append `--confirm-stopped --confirm-migration` to the upgrade or rollback command below if only the migration script needs confirmation. Configuration, host and schema checks still apply. For data recovery, keep services stopped, preserve the entire upgraded data directory separately and use the previous program with an isolated copy of the full pre-upgrade backup. Verify a recent known memory and audit record before switching. Reconcile newer data separately. Never mix older databases with newer journals.

Stop AstrBot or Gateway, DSH and any automatic restart services. Back up the entire data directory and review the release notes. Keep a trusted source checkout or trusted Gateway copy containing the upgrade tool outside the target. Run the commands from that separate folder. Never run code from an unverified download.

1. Place the ZIP and trusted checksum together. Select one preview command below and substitute your paths. For the plugin, supply the actual AstrBot version. Point `--installed` at the installed program root. Keep source checkouts, user settings and databases separate.
2. After confirming shutdown, backup and compatibility, append `--confirm-stopped` to the selected command and run it again. The tool cannot tell whether another host is still writing. Failed checks or changes requiring review block replacement. The tool stages and verifies the new program alongside the original, moves the original into the hidden sibling folder `.<program-folder>.seekmemory-upgrades` and puts the new version at the original path.
3. Restart and verify manually. For Gateway, use `--doctor` to check the running version and connection. For the plugin, verify the owner chat in the dashboard. The tool leaves services, host settings and user data alone.

```bash
python scripts/offline_upgrade.py dist/seekmemory-gateway.zip --installed /path/to/SeekMemory-Gateway
python scripts/offline_upgrade.py dist/astrbot_plugin_seekmemory.zip --installed /path/to/astrbot_plugin_seekmemory --astrbot-version 4.30.5
```

The tool attempts to restore the original program if activation fails. After an interruption, a missing target or a decision to roll back, keep the hidden backup folder intact and services stopped. Preview the latest available backup below. For the plugin, substitute the original plugin folder. Append `--confirm-stopped` only after confirming that the old program can still use your current data. Unexpected changes to either program block the switch. Rollback restores program files only. If the previous version cannot use your data, follow the release’s recovery instructions before restarting.

If the current program folder is missing, the upgrade receipt alone cannot establish whether migration scripts match. Preview returns 3 even after an interrupted switch. Verify the backup and data compatibility before appending both `--confirm-stopped --confirm-migration` to restore the program.

```bash
python scripts/offline_upgrade.py --rollback --installed /path/to/SeekMemory-Gateway
```

### Check setup with one command

The doctor shows the local build separately from the running process version and runtime gate state. Check the launch folder and autostart service if versions differ. A disabled gate alone is valid. The doctor suggests recovery steps for full queues, historical host errors and missing DSH capture or recall activity. Cumulative counts cannot verify the current turn.

Capture-only DSH setups do not require repeated messages. For recall, check the adapter’s `injectRecall` setting. If only recall appears, send a plain text message and check the capture logs. The doctor distinguishes historical HTTP failures and host errors from the latest request. Historical errors alone do not change the exit code. For a fresh check, select “重新计数” in “网关连接详情”, send a message and confirm receipt in DSH.

From the extracted directory or checkout, run `/bin/sh start-gateway.command --doctor` or use `python scripts/start_gateway.py --doctor` on Windows. Menu option 8 runs the same check. Keep the original `--data-dir` for custom locations. The check does not start a server, write test messages, connect DSH or call a model.

- Check Python, Dashboard assets, optional Node.js and DSH links. If the first check finds no `runtime.json`, use `--panel` to start the gateway and retry from another terminal. Use `--launch` only when you intend to change DSH configuration.
- The check verifies the running gateway protocol, authentication, ledger, pending messages and platform activity. Exit code 0 permits idle gateways, missing optional tools and older versions without platform counters. Exit code 1 means a gateway check or a platform’s latest business request failed. Fix the issue, retry in the host and run the check again.
- Rows cover requests since startup grouped by client-declared labels. Captures cannot establish successful extraction, account binding or online status. For AstrBot, configure QQ Official Bot, Telegram or WeChat in AstrBot, enable SeekMemory and send `查看平台状态` in the configured owner's private chat. Standalone Gateway does not sign in to those platforms or automatically collect activity from a separate AstrBot process.

Before upgrading, run `/bin/sh start-gateway.command --version` (Windows: `python scripts/start_gateway.py --version`) to check the extracted folder. Gateway details show the version loaded at process startup, which may be unknown for older gateways. Opening the Dashboard from a new folder may reuse the old process. Compare ZIP checksums to distinguish builds sharing a version. After shutdown, keep the old package and back up the entire data directory. Check data compatibility before rollback. Avoid opening upgraded data directly with an older program.

Extract the entire folder and read the bundled `README.md`. With Python 3.10 or later, run `/bin/sh start-gateway.command --panel` on macOS or Linux, or `python scripts/start_gateway.py --panel` on Windows from the extracted folder. No Git or pnpm installation is needed. DSH integration also needs Node.js 22.16 or later. Both the adapter and autostart reference the extracted path. Uninstall the integration and disable autostart from the original location before moving it.

## Verify DSH on first launch

Open the gateway details when the top bar reads “网关在线 · 待验证”. Discovery reflects the gateway process environment and omits profile names and paths. If no profile appears, start DeepSeek Harness once, check `DSH_HOME` and select “重新检查”.

To connect a new profile, quit the host and select the gateway operating system under “如何接入 DSH 配置”. Copy the command and run it from the extracted folder or repository root. For multiple profiles, run the status command (`--status`) first. Find the active profile in the terminal’s DSH list. Only for an unconnected entry (未接入), enter its case-sensitive name in the page and copy the generated connection command. The page checks the format locally without sending the name to the gateway. Use the gateway’s `DSH_HOME` for both steps. For each command, include the original `--data-dir` option for a custom directory. The launcher backs up and modifies the selected profile. Check any existing custom installation first.

A source link alone cannot confirm activity. Restart the corresponding host, send a message and check that the capture count increases. Once a request arrives, gateway details show actual activity and stop scanning profiles.

Background requests also count as activity. The top bar keeps its pending label until the first capture. Open gateway details and wait for the capture counter to appear before sending a message. Manual checks keep the baseline. Closing the drawer, losing the connection or observing a counter rollback resets it. Captures may include other sessions, assistant replies and retries. They cannot confirm storage of a particular message. New DSH HTTP failures and host error reports appear separately even if another request succeeds before the next check. Missing host error counters on older gateways mean the count is unknown. Resetting the observation leaves gateway totals intact.

To test another turn, select “重新计数” and wait for the new counters before sending a message. This sets a new baseline in the current view and preserves gateway totals. Successful DSH recall and runtime context requests include misses, retries and other sessions. Open the read-only recall diagnostic to preview what a query would inject. This does not count as a DSH request.

### Check extraction progress

Gateway details show successful DSH extraction submissions during this observation separately from pending messages across the gateway. The arrow compares the starting count with the latest reading. An unknown value prevents comparison. Other hosts may process messages, and a successful submission can write zero memories.

Automatic extraction defaults to off in the DSH adapter. One-click setup leaves it off for new profiles. Check `extractEnabled`, `llmProvider` and `llmModel` in the host. Enabling extraction can incur model charges. The loop checks about once a minute when idle and backs off after failures. Rechecking Dashboard status never triggers extraction.

## Reopen the local gateway

If the top bar shows “状态读取失败”, keep the page open. Open gateway details to wait for an automatic retry or select “重新检查”. A temporary read failure does not require refreshing or disconnecting. If failures persist, expand “多次失败后如何重新打开”, select the gateway operating system and copy the command. A new page will not inherit unsaved input. Expired sessions require a new sign-in.

Omit `--data-dir` to use the default on first launch. If a script supplies the path, check that the variable is set. Empty or whitespace-only values stop startup without selecting the working directory. If home expansion fails, use the absolute path to the original data directory.

Pass the directory containing `memory.db` to `--data-dir`. For example, use `--data-dir data` for `data/memory.db`. If the launcher reports an unexpected file type for `memory.db` or `.gateway.lock`, check the original directory without deleting or replacing anything. Run `--doctor` with the same directory for a read-only check.

If the default browser fails to open or keeps waiting, leave the gateway terminal open. In another terminal in the same folder, run `/bin/sh start-gateway.command --status` or use `--watch` for live checks. If Node.js is missing, older than 22.16 or fails its version check, both commands use Python for read-only Gateway checks and skip DSH adapter diagnostics. Before connecting DSH, run `node --version` to confirm that a supported version can run. Once the local browser is available, reopen with `--panel`. On Windows, use `python scripts/start_gateway.py` with the same flags. Always include the original `--data-dir` for a custom directory.

If the gateway accepts the launch link but the status request times out or the queue is full, keep the page open and select **重试读取状态** (Retry status). This only reads status. It never reuses the launch link or repeats a write.

After refreshing, disconnecting or letting a launch link expire, choose option 7 in the launcher menu. Alternatively, expand the terminal instructions on the recovery page, select the gateway operating system, copy the command ending in `--panel` and run it from the extracted folder or repository root. Include your original `--data-dir` argument for a custom directory. This keeps the DSH configuration and requires no administrator token.

Manual connection is for another running local service. Enter its API URL and administrator token. If you entered by mistake or the connection fails, select “返回网关启动指引” to clear the form and return to the gateway instructions. Refreshing the manual form opens the regular standalone entry.

## Local standalone console

From a source checkout with Python 3.10 or newer, build the page and start the service:

```bash
pnpm --dir dashboard install --frozen-lockfile
pnpm --dir dashboard build
export SEEKMEMORY_CONSOLE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 scripts/console_http.py --data-dir ./data/console --port 8766
```

Open `http://127.0.0.1:8766`, keep the default API address, and connect using the administrator token in the environment variable. Tokens require at least 32 non-whitespace ASCII characters and live only in page memory. Refreshing, disconnecting, or replacing the service token requires entering it again. The service binds only to `127.0.0.1` and provides no remote deployment entry.

The data directory contains the existing `memory.db`, `persona_packs/`, and `run_traces.jsonl` formats. Start with a new directory. To inspect existing data, stop its host and back it up before copying the complete directory offline. Do not let AstrBot or another standalone process manage the same directory concurrently: each process owns an active cache that cannot track another process's edits. Existing AstrBot configuration and database formats are unchanged.

The standalone console supports the memory list, details, manual revisions, persona packs, and recall diagnostics. It starts no chat host, model, extraction queue, or maintenance scheduler; maintenance buttons are unavailable. Lifecycle logs are empty. Run traces load an allowlisted offline snapshot from the selected directory read-only at startup. The trace API filters its in-memory view to seven days and at most 5,000 events by default. Starting, reading, and closing never rewrite the original file; the producer owns persisted retention. Restart after replacing an offline snapshot. Import-task status still awaits a real memory-import API; persona-pack import does not provide that task status.

The home page shows up to 50 recent runs and the last successful read time. The standalone console and gateway use a read-only snapshot without polling. An empty snapshot gives no indication of host connectivity. In launcher sessions, check the gateway status at the top for DSH activity. AstrBot refreshes the feed 15 seconds after each read finishes. Automatic reads stop in background tabs and while manually paused. Returning to the tab preserves a manual pause. Failed reads keep the last successful result for the same connection and offer a retry.

For development, run `pnpm --dir dashboard dev:standalone` and add `--allow-origin http://127.0.0.1:5176` to the service command. Enter `http://127.0.0.1:8766/api/` on the connection page. Allowed origins must be explicit local HTTP origins; other page origins are rejected by default. Stop with Ctrl+C. Restart reads the token from the environment and creates no token file.

## Memory library

After binding an owner in AstrBot, open the unfiltered library and expand “记忆体检”. Each list fetch checks up to 120 facts from the owner’s private chat and shows up to 12 findings. Use “核对来源” to compare the current revision with the dated source before deciding whether a preference changed. Findings with insufficient evidence have no links. The check never edits, merges or forgets records. The library remains available on older hosts, standalone gateways and when the check fails.

Select the record to keep within a group, then choose “复制预览指令”. No item is preselected. The command contains only the action and revision codes. Refresh and select again if a revision changed or left the list. When unsure, leave the group unchanged.

Send the command in the bound owner's private chat. Check the retained record and each proposed removal, then verify every item. Send “取消治理” to cancel before confirmation. After confirmation, send “治理记录” to see the result and restore individual records by code. The dashboard never sends these commands or applies batch changes.

The unfiltered library shows “记忆变迁” when a timeline is available. The owner can also send `/sm_timeline` in the bound private chat. Statement dates use UTC+8 and may differ from event dates. Validity follows the host’s local calendar. Expired records expose dates only. Other entries link to the matching active revision. Order alone does not prove a correction, and similar descriptions can refer to different events. Timelines do not trigger changes.

- Filter records by category, state, scope, keyword, and source session. Details can show the Artifact, versions, version-scoped evidence, Sources, and ledger entries.
- When editing payload, scope, or state, enter a reason and confirm. The server validates the family and checks expectedRevision. If another task changed the record, refresh its detail before deciding whether to retry.
- With unsaved edits in “编辑与审计”, closing, reloading or switching pages prompts for confirmation. Choose “保留草稿” or press Escape at the prompt to keep editing. Reloading replaces the draft only after a successful read. Drafts live only in the open page. Save before disconnecting.
- During automatic refresh, details follow the same memory across pages. If it leaves the results, the drawer closes and asks you to select again.
- For a regular memory with a text field, select “编辑与审计” in the library to edit the text directly. The text cannot be blank. Other fields stay intact. “高级 JSON” uses the same draft. Loading history shows the full JSON. If other payload fields change, review and save in advanced mode or revert those fields before switching back.
- Enter a reason. In advanced mode, check that the draft is a JSON object. Review scope and state changes above the checkbox. Changing the content, scope, state or reason clears confirmation, even if you undo the change. The server still validates the content and revision on save.
- Under “版本与来源”, expand an older revision to preview its content before loading it. Loading replaces only the draft payload and clears the confirmation checkbox. The reason, selected scope and state stay in place. Review the sharing scope before confirming and saving. Missing or malformed snapshots remain available for inspection only.
- If the revision was saved but the detail read failed, use “重新加载” to review the latest version without resubmitting.
- Forgotten items can be restored to active by creating a revision. Merged records cannot be restored independently or edited into a fabricated merge relation.
- The persona timeline shows historical revisions and supports rollback. Rollback creates a new revision on the same Persona ID; history is not deleted.

## Recall diagnostics

If the local gateway is busy, times out or loses connection, the page keeps all three inputs. Check the connection and select “重试只读诊断” to retry. A timed-out request may still be running. The page never retries automatically.

Open read-only recall diagnostics from the gateway drawer. In fixed single-user DSH mode, use the actual `subjectKey` for both session and speaker. When both are empty, the DSH shortcut fills in `loopback:default` without submitting a request. This default previews a non-private session. The host’s private flag, recall count and character budget may change the result. Editing or clearing the form removes previous results and errors, including late responses.

Enter the query, full session UMO, and actual speaker ID to preview the assembled block, candidates, and disclosure decisions. Diagnostics use the real recall path but do not call a model, write memory, or consume designated one-time delivery state. They preview memory context, not the full model answer; random exploration may change candidates between runs.

In memory details, select “复制记忆 ID” on the content tab. If clipboard access fails, copy manually from the read-only field. Paste the full ID into the diagnostic lookup and press Enter. The case-sensitive lookup runs locally on this result. Eligibility includes visibility and designated delivery conditions. Exclusions have no per-item reason. An unlisted ID does not prove absence, and a missing disclosure record does not imply silence. Expand the raw data section to inspect decision metrics and full candidate lists.

## Status and maintenance tasks

The runtime page shows the configured recall count, the runtime character budget and the scope of recent source retrieval. It shows a differing configured budget separately. Requests, relevance and privacy rules can further limit what is used. After adjusting the character budget or source retrieval in AstrBot, reload the plugin and verify the reported values. The collapsed read-only configuration can contain session identifiers. The standalone console does not supply recall preferences. Its link opens the persona store or studio.

- The status page shows engine state, ledger verification, provider configuration, pending sessions/topics, capacity, Dream, and checkpoint data. The provider check sends no model request and does not guarantee network access, quota, or a successful generation.
- **Extract now** processes queued topics and may call the configured extraction model. Check written, skipped, warning, and remaining pending counts, not only task completion.
- **Weekly maintenance** runs self-impression aggregation, decay, merging, and persona handling. A bootstrapped persona may receive one bounded synthesis call when its interval is due; failures keep the current persona.
- Only one maintenance job runs at a time. Cancelling stops remaining work; completed commits are not rolled back.

## Logs and run traces

The lifecycle log helps locate business stages, durations, source locations, and error types. It is a bounded diagnostic record, not a permanent audit archive. Agent Run Trace shows correlated request, recall, tool, and send events without message text or model responses. “Memory injected” means content entered the request context; it does not prove the model used it.

Capacity Trace is a separate runtime sample. These streams have different purposes and are not interchangeable as business facts.

On the run trace page, query by full run ID, run result, and last-update time range. Times use the device timezone and include both boundaries. Combine or clear the conditions. The server returns every available step of matching runs inside its retention window; recall flags can further filter current results. Failure steps come directly from error events. “Previous run unfinished” means no end was recorded and does not identify a cause. The page marks timelines whose steps were not fully retained.

Both entries use the same `GET manage/traces` query contract. For example, `?status=error&since=2026-10-29T00:00:00Z` selects failed runs last updated at or after that instant; add `run_id=<32-character-run-id>` for an exact match. Neither the interface nor the page needs internal business tables. See [runtime design](../architecture/modules/runtime.md#run-trace-event-boundary) for the allowlist and retention limits.

See [development setup](development.md) for the dashboard mock and build workflow.

## Persona console and memory map

The sidebar groups home, persona studio, memories, impressions, persona packs and Dream. Run traces have a single entry under System.

If you have unsaved persona edits, the Dashboard asks for confirmation before closing the editor or switching pages, including with Back and Forward. Keep the draft or press Escape in the confirmation to return to editing. Add or clear a pending style name before saving. After a revision conflict, the draft and edit reason are replaced only after you confirm and the latest version loads successfully. Drafts live only in the open editor. Save before navigating away or disconnecting.

The studio compares historical revisions and requires a reason and confirmation before rollback. The store separates bundled seeds from local blueprints; installing creates a new active-persona revision without creating Sources or calling a model. Exporting the current persona retains only blueprint allowlisted fields, excluding raw dialogue, source evidence, ledger and revision history. Import and update only save files; installation requires a separate confirmation.

The pack editor opens one draft at a time. Once edited, closing it, navigating away within the Dashboard or replacing it after a conflict requires confirmation. Press Escape at the prompt to keep editing. Unsaved edits and cover images live only in the page and are lost when the session expires.

The memory map uses Canvas perspective projection. It filters first, then displays the 80 most recently updated memories, with 40/80/120 choices. The surface mesh is decorative geometry, not semantic evidence; dashed links on selection represent associations supplied by the API. Drag to rotate, zoom, hover to preview and select to expand. Motion respects reduced-motion preferences. Protected nodes stay masked until an explicit protected-detail action.

Only the memory library loads the full list of memories in the System section. Pausing logs or moving the tab to the background stops new log requests. A manual pause remains in effect when you return.

Lifecycle logs refresh every three seconds and support pause, follow-latest and expandable details. Attention log states allow-reply and skip-reply indicate whether policy allowed or blocked this turn, not whether a message was delivered. Both states are available under More filters.
