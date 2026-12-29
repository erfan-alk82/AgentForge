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

## How a version is made

The commits on `main` since the last tag decide the next version
([Conventional Commits](https://www.conventionalcommits.org/)); the highest one counts:

| Commit | Raises | Example |
| --- | --- | --- |
| `fix:`, `perf:` | patch | 1.0.0 to 1.0.1 |
| `feat:` | minor | 1.0.1 to 1.1.0 |
| `feat!:`, or a `BREAKING CHANGE:` footer | major | 1.1.0 to 2.0.0 |
| `docs:`, `test:`, `chore:`, `ci:`, `build:`, `style:`, `refactor:` | nothing | |

The **Version** workflow (`.github/workflows/version.yml`) does the work:

1. After every push to `main` it rebuilds the branch `release/next`: the new version in every
   component and lockfile, the changelog section, and the saved API description. It opens or
   updates the pull request `chore(release): X.Y.Z`. Until **Settings > Actions > General >
   Allow GitHub Actions to create and approve pull requests** is on, it leaves a warning with a
   link to open that pull request by hand.
2. Merging that pull request is the decision to release. Ordinary merges only collect.
3. When CI is green on `main`, it tags `vX.Y.Z` and starts the **Release** workflow.

`python scripts/release.py next` prints the version the commits lead to.

If CI on `main` failed for a reason outside the code, for example a network error, re-run
the failed jobs. Running the Version workflow by hand on `main` tags without waiting for CI.

The macOS tests are a workflow of their own (**macOS**), because GitHub often has no free macOS
machine. They run on the same changes, but a version is tagged without waiting for them. The
Release workflow still builds the macOS wheels, and its draft release waits for them: if they were
cancelled, re-run the failed jobs.

## Release checklist

Before merging the release pull request:

1. `main` is green, including the macOS and Install paths workflows. Re-run cancelled macOS jobs;
   don't release over a macOS test that failed.
2. Run the **Benchmarks** workflow and compare with `docs/benchmarks/`.
3. No open critical or high findings in `docs/security/`.
4. `SCHEMA_VERSION` in `backend/agentforge/db_upgrade.py` was raised if the database changed.
5. Try an upgrade from the previous release with a copy of a real data folder, and a
   rollback with `agentforge restore`.

After merging:

6. Wait for the tag and the **Release** workflow. It publishes the images and creates a
   **draft** GitHub release with the wheels and `SHA256SUMS`.
7. Replace the generated notes with the changelog section, check the assets, publish.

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
