# Changelog and compatibility

## Changelog

- For user-visible behavior or compatibility changes, add a separate [bilingual fragment](../../../../changelog.d/README.md) in `changelog.d/<topic>.md`. Skip fragments for internal-only changes.
- Preview using `python scripts/changelog.py --preview`. Only the Lead updates the root `CHANGELOG.md` during [release preparation](../../../../CONTRIBUTING.md#release-packaging). Preserve published history.
- Describe user-visible behavior and compatibility impact. Keep the two language sections aligned in meaning; literal translation is not required.

## Persisted data and public configuration

If a change can affect data or configuration already on disk, stop before implementation. Explain the current format, affected users and rollback consequences, then present viable strategies: preserve compatibility, migrate, or make an explicitly breaking/reset change. Breaking changes are allowed when chosen explicitly; there is no default compatibility strategy. Wait for the Lead to choose; do not silently select one.

If a change does not affect persisted data or public configuration, state that explicitly. Do not add Artifact fields without an issue and Lead decision; do not silently change schema or public config keys. State assumptions when other requirements are ambiguous, and record the chosen decision, migration/reset path and release notes when applicable.
