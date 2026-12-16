# Releases and compatibility

## Versioning

AgentForge follows [Semantic Versioning](https://semver.org/). The backend, frontend and
Rust crate are released together under one version number;
`python scripts/check_version.py` checks that they agree, and a test enforces it.

| Change | Before 1.0 | From 1.0 |
| --- | --- | --- |
| Bug fix, no interface change | patch (0.3.**1**) | patch |
| New feature, backwards compatible | patch or minor | minor |
| Breaking change | minor (0.**4**.0) | major |

## Compatibility promise

What is covered, within a major version (and within a minor version before 1.0):

- **HTTP API under `/api/v1`.** Endpoints and response fields are not removed or renamed,
  and fields do not change type. New endpoints and new fields can appear, so clients must
  ignore fields they don't know.
- **Your data.** A newer version opens a database from any older release and migrates it,
  after making a backup. Opening a database with an *older* version is not supported:
  restore the backup instead (see the [installation guide](guides/installation.md#rolling-back)).
- **Configuration.** `AGENTFORGE_*` environment variables keep their names and meaning.
- **Agent packages.** A package in format `agentforge-package/v1` stays installable.

Not covered: the Python import API, the layout of the database tables, log output, the
exact wording of prompts and messages, and anything marked experimental.

Deprecations are announced in the changelog at least one minor release before removal.
Security fixes may break compatibility when there is no safe alternative; the changelog
says so.

## Changelog discipline

- Every pull request that a user would notice adds a line under `## [Unreleased]` in
  `CHANGELOG.md`, in the same pull request.
- Use the headings `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security`, and
  put anything that needs action from users under `Breaking`.
- Write for the person upgrading: what changed for them, then the issue number.

## Release checklist

1. `main` is green, including the Install paths workflow.
2. Run the **Benchmarks** workflow and compare with `docs/benchmarks/`.
3. No open critical or high findings in `docs/security/`.
4. Open a release pull request that:
   - sets the new version in `backend/pyproject.toml`, `backend/agentforge/__init__.py`,
     `frontend/package.json`, `rust/agentforge-core/Cargo.toml` and
     `rust/agentforge-core/pyproject.toml`, and refreshes the lockfiles;
   - renames `## [Unreleased]` to `## [X.Y.Z] - YYYY-MM-DD` and adds a new empty
     `## [Unreleased]`;
   - increases `SCHEMA_VERSION` in `backend/agentforge/db_upgrade.py` if the database
     changed in a way that is not just a new table or column.
5. Try an upgrade from the previous release with a copy of a real data folder, and a
   rollback with `agentforge restore`.
6. Merge, then tag the merge commit: `git tag vX.Y.Z && git push origin vX.Y.Z`.
7. Wait for the **Release** workflow. It publishes the images and creates a **draft**
   GitHub release with the wheels and `SHA256SUMS`.
8. Replace the generated notes with the changelog section, check the assets, publish.

## Verifying a release

Downloaded files:

```sh
sha256sum -c SHA256SUMS --ignore-missing
gh attestation verify agentforge_core-*.whl --repo erfan-alk82/AgentForge
```

Images:

```sh
gh attestation verify oci://ghcr.io/erfan-alk82/agentforge-backend:X.Y.Z --repo erfan-alk82/AgentForge
```

Desktop builds will join this process when the desktop app exists
([#5](https://github.com/erfan-alk82/AgentForge/issues/5)).
