# Development Setup and Checks

This page describes current local development entry points. Collaboration, branch, worktree, and delivery conventions live in [CONTRIBUTING.md](../../../CONTRIBUTING.md) and [.agents/skills/seekmemory-dev/SKILL.md](../../../.agents/skills/seekmemory-dev/SKILL.md).

## Requirements

- Backend: Python 3.10 or newer.
- Dashboard: Node.js 26 and pnpm 10.
- requirements-dev.txt is for development and contract verification, not a plugin runtime dependency.

Install backend contract-test dependencies from the repository root:

    python3 -m pip install -r requirements-dev.txt

## Documentation site

The documentation site uses Material for MkDocs with dependencies managed separately in requirements-docs.txt. Use Python 3.10 or newer locally; CI builds with Python 3.12.

Install the docs dependencies from the repository root:

    python3 -m pip install -r requirements-docs.txt

Start the local preview (default address: http://127.0.0.1:8000):

    mkdocs serve

Run a strict build:

    python3 scripts/check_docs_structure.py
    mkdocs build --strict

The structure check validates navigation, mirrored page sets and relative Markdown file links; the strict build checks whether the site can be generated with its current configuration. Neither automatically verifies that prose matches code. If the `material` theme is missing, install the docs dependencies above; missing dependencies do not constitute a successful build.

## Backend test layers

The runner uses tests/layers.py to classify flat unittest files; explicit `_unit.py`, `_integration.py` and other layer suffixes override legacy names. Each file runs through unittest discovery in an isolated process, including definitions after `__main__`, so host fakes do not leak between files. All files run and any failure makes the command fail. Legacy files can still span modules; layer names do not guarantee fully isolated dependencies. Choose the needed scope for a change:

    python3 scripts/run_tests.py --layer unit
    python3 scripts/run_tests.py --layer contract
    python3 scripts/run_tests.py --layer conformance
    python3 scripts/run_tests.py --layer integration
    python3 scripts/run_tests.py --layer host
    python3 scripts/run_tests.py --layer smoke
    python3 scripts/run_tests.py --layer all

All files can also be discovered in one process; host fakes may affect optional host tests in that process, so use the isolated runner above for host acceptance:

    python3 -m unittest discover -s tests -p 'test_*.py' -q

For capability-specific core checks, see [core verification entry points and evidence limits](../architecture/modules/core.md#core-verification): it lists current tests and focused commands, distinguishing pure rules from complete flows. Export checks do not establish complete behavioral coverage of all exported operations.

Tests cannot establish real-model extraction quality by themselves. Host behavior also needs an AstrBot environment. Benchmarks measure different things from tests: fixed memory regression uses one evaluator and a frozen baseline to reject per-query regressions with nonzero status; the historical composite is not a gate, and BM25 has separate frozen acceptance checks. Character counts are not tokens or cost. Definitions and limits are in [benchmarks/README.md](../../../benchmarks/README.md).

The large raw-dialogue replay can also use `--vector` to compare BM25 and local Qwen embeddings on the same timeline and visibility scope. NumPy is a development-only option; Ollama and model weights are not part of the plugin runtime. Reports show the share of invalid delivered pieces separately from the probe pass rate.

Run `python -m benchmarks.human_likeness timing --output-dir .tmp/human-likeness/timing-01` to replay conversational turn-taking decisions on frozen synthetic scenes. The separate blind review track compares externally captured replies under the same model, persona and sampling settings. Timing decisions, natural expression, social fit and continuity are reported separately; these are observations, not release gates. See the [benchmark instructions](../../../benchmarks/README.md#human-likeness) for capture and review commands and evidence limits.

A separate human reference comparison exports six private and six group scenes with `human-export`, pairs independent human and AI replies with `human-prepare`, and reports quality preferences separately from authorship guesses with `human-score`. The reference writer does not rate their own replies.

## Pre-release acceptance

Run these commands from a trusted checkout. By default the verifier builds both archives in a temporary folder and starts a local Gateway. It does not upload packages, publish releases or change existing services.

```bash
pnpm --dir dashboard install --frozen-lockfile
pnpm --dir dashboard build
python scripts/verify_distribution.py --json
python -m benchmarks.release_readiness
```

To reuse trusted packages from the same checkout, put both ZIPs, `SHA256SUMS` and `seekmemory-gateway.zip.sha256` in `dist` and run `python scripts/verify_distribution.py --dist dist --json`. The verifier executes the extracted launcher. Never use untrusted inputs. Omit `--json` for a readable checklist. Exit 0 means the checks passed and 1 indicates failure. The JSON `checks` object lists only the checks reached. Failed integrity checks prevent startup.

| Environment | Evidence |
|---|---|
| Ubuntu, macOS and Windows, each with Python 3.10 and 3.14 | Verify the same archive pair, checksums, versions, shared files, launchers and Dashboard. Exercise the native entry in a temporary directory with spaces and Chinese characters, start Gateway, check page contents, authentication, ledger and strict diagnostics. Run separate upgrade and rollback scenarios |
| AstrBot version policy | Expect rejection for 4.24.0, review of the management API for 4.24.1 and successful metadata preflight for 4.28.1 and 4.30.5. These are policy checks only |
| Ubuntu with Python 3.12 and AstrBot 4.30.5 | Install the host dependencies, require the packaged page and host APIs, then run `python scripts/run_tests.py --layer host`. Transport tests run locally without real platform accounts |

The separate `distribution-acceptance.yml` workflow runs on pull requests, pushes to main and manual dispatch. It retains the candidate archives for one day for reuse within the workflow. Only a passing job provides evidence for that environment. Forced Windows process termination does not test POSIX discovery cleanup.

On Windows, double-click the extracted `start-gateway.cmd` to open the Dashboard without changing DSH settings. In a second PowerShell window run `.\start-gateway.cmd --doctor --strict --json`. On macOS and Linux run `/bin/sh start-gateway.command --doctor --strict --json`. Supply the same `--data-dir` if customized. Strict mode additionally requires a verified asset index, matching versions, runtime protocol and gate reporting, platform monitoring and queue headroom. A disabled gate, idle system or missing optional Node.js is acceptable. The report’s `ok` field gives the decision. Unchecked fields may be absent. Run `python -m benchmarks.release_readiness --repo /path/to/old/checkout` to compare an older build. When strict mode is unavailable the benchmark scores default diagnostic exit codes. These scenarios evaluate release decisions, without establishing message delivery or model quality.

## Offline scripts and artifacts

Run `python -m benchmarks.offline_upgrade` for package preflight, upgrade and rollback scenarios across both distributions. Add `--repo /path/to/old/checkout` to compare old code. Missing upgrade support is reported separately. The temporary synthetic programs cannot establish compatibility with production data.

Run `python -m benchmarks.delivery` for fixed loopback HTTP diagnostics and offline ZIP checks. Add `--repo /path/to/old/checkout` to compare an earlier build. A missing preflight command is reported separately. Scores measure expected advice and exit codes, not real installation success rates.

From trusted source, run `python scripts/snapshot_db.py --source /path/to/memory.db --destination /new/backup/memory.db`. The snapshot includes committed WAL contents. Its standalone integrity is checked before publication. Use an exclusive directory on a filesystem supporting hard links and a fresh filename. An existing destination or leftover `-wal`, `-shm` or `-journal` blocks publication. Preserve all existing files and retry in an empty directory. Test recovery in isolation using the same program version and verify known records. A database snapshot omits other data files. Stop services and back up the full data directory before upgrading.

Persona bootstrap, pending migration and relationship rollback scripts close their own stores. The runtime-service creator closes its listener even if endpoint metadata cannot be saved.

Ordinary memory, scale and ablation reports use new ignored run directories without replacing history. Release packaging produces a local artifact and does not authorize release or deployment.

## Dashboard

    cd dashboard
    pnpm install --frozen-lockfile
    pnpm dev

The local preview defaults to 127.0.0.1:5176. Mock data lives only in browser memory, resets on refresh, and does not connect to a real database.

    pnpm check
    pnpm build

check includes generated-type freshness, TypeScript, lint, frontend tests, and formatting checks. build writes the production page to pages/memory/; that build output is not committed. For details, see [dashboard/README.md](../../../dashboard/README.md).

## Changing the management API

1. Update the root openapi.yaml first.
2. Run pnpm generate:api in dashboard and commit generated src/contracts/generated.ts; do not hand-edit generated output.
3. Update the backend routes/service, Zod runtime validation, and contract fixtures together.
4. Run the backend contract layer and dashboard contract validation. Exact commands are in the “Interface contract and type generation” section of dashboard/README.md.

## Changing architecture or documentation

- When data semantics change, update the relevant core, store, perceive, recall, or maintain module page.
- When event flow, service composition, or a host boundary changes, update the overview and related module page.
- Documentation should describe behavior confirmed by current code. Work plans and review history belong in GitHub Issues/PRs, not local RFC or per-work records in docs.
- Chinese and English pages are mirrored under docs/zh and docs/en; site navigation lives in mkdocs.yml, and scripts/check_docs_structure.py validates the page structure.

## Persona console preview and packs

The Mock console uses hash routes such as #/home, #/studio, #/memory,
#/store, #/dream and #/system?section=traces. The preview selector includes
loading, empty, error and a 1,000-node/2,000-edge stress fixture. Preview
install/import/edit actions affect memory-only fixtures. dev:host uses the
authenticated AstrBot page bridge; dev:standalone uses the real local HTTP API.
Production builds work with either the standalone server or AstrBot. See
[local console operations](webui.md#local-standalone-console) for startup and tokens.
Frontend tests start a temporary Python API; SEEKMEMORY_TEST_PYTHON selects a Python 3.10+ interpreter.

Bundled persona files live at persona_seeds/&lt;id&gt;/persona.json. Add the ID to
index.json, include a LICENSE and follow the [persona seed guide](persona-seed.md).
Local imports go under the plugin data directory's persona_packs/. Removal moves
a pack to .trash and leaves the active persona unchanged. Recover a removed
blueprint by importing its backup JSON after checking the ID and version.
To replace a same-ID file, supply its current version during import confirmation.
Updating a blueprint never installs it automatically.
