# Contributing

```bash
git clone https://github.com/nisheshshukla/figured
cd figured
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

CI runs ruff, mypy in strict mode, and pytest with a 95 percent coverage gate on Python 3.10 through 3.14, and the TypeScript tests in `js/` on Node 22 and 24.

`python benchmarks/bench.py` prints the time per check at several result-set sizes. A change that makes the typical case slower needs a reason in the pull request.

## Adding a case

Most behavior changes should start as a conformance vector in `tests/vectors/`. Each vector is a text, some rows, an optional policy, and what the report must say. Vectors are language-neutral so that ports in other languages can be held to the same behavior.

## Design rules

- No runtime dependencies. Optional integrations live behind extras.
- The check must stay deterministic: no model calls, no clock, no network inside `trace`.
- A false flag is worse than a miss. When in doubt, add a derivation or a tolerance knob rather than a stricter default.
- Every grounded figure must carry an explanation a person can verify by hand.

## Releasing

Both packages are published by the `release` workflow through trusted publishing, so no token is stored anywhere. Each has its own version number and its own tag:

| Package | Version lives in | Tag | Example |
|---|---|---|---|
| PyPI `figured` | `pyproject.toml` | `v<version>` | `v0.5.1` |
| npm `@nisheshshukla/figured` | `js/package.json` | `js-v<version>` | `js-v0.1.1` |

The workflow refuses to publish when the tag and the package version disagree. A `v*` tag runs only the PyPI jobs and a `js-v*` tag only the npm jobs. The npm job tests, packs and smoke-tests the tarball, then publishes that same tarball with provenance.

One-time setup, by the repository owner:

1. On pypi.org, under your account's Publishing settings, add a pending publisher: project `figured`, owner `nisheshshukla`, repository `figured`, workflow `release.yml`, environment `pypi`.
2. On npmjs.com, open the package's Settings, Trusted Publisher, and add GitHub Actions: organization or user `nisheshshukla`, repository `figured`, workflow filename `release.yml`, environment `npm`.
3. In the GitHub repository settings, create two environments, `pypi` and `npm`. Required reviewers on them make each publish wait for your approval.

Each Python release:

1. Bump `version` in `pyproject.toml` and `__version__` in `src/figured/__init__.py` (a test holds them equal), and add a section to `CHANGELOG.md`.
2. Commit, then tag and push: `git tag v0.5.1 && git push origin main v0.5.1`.

Each TypeScript release:

1. Bump `version` in `js/package.json` (`cd js && npm version --no-git-tag-version 0.1.1` also updates the lockfile) and `VERSION` in `js/src/index.ts` (a test holds them equal), and add a section to `CHANGELOG.md`.
2. Commit, then tag and push: `git tag js-v0.1.1 && git push origin main js-v0.1.1`.
