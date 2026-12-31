# Contributing to tide-jobs

Thanks for helping. Bug reports, docs fixes, and pull requests are all welcome. By taking part, you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).

## Setup

The project uses [uv](https://docs.astral.sh/uv/) for everything: environments, dependencies, builds, and publishing.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh     # if you don't have uv
git clone https://github.com/yubraaj11/tide-jobs && cd tide-jobs
uv sync --all-groups --extra api                     # creates .venv from uv.lock
docker run -d -p 6379:6379 redis:7-alpine            # for integration tests, unless Redis is already running
```

To change dependencies, use uv rather than editing files by hand:

```bash
uv add <package>                  # runtime dependency
uv add --optional api <package>   # FastAPI extra
uv add --group dev <package>      # dev tooling
```

Commit `pyproject.toml` and `uv.lock` together.

## Making a change

1. Open an issue first for anything bigger than a small fix, so we can agree on the approach.
2. Create a branch from `main`.
3. Keep the diff focused. Match the existing style, and don't reformat code you aren't changing.
4. Add or update tests. A bug fix should come with a test that fails without it.
5. Update the docs page under `docs/` and add an entry under the unreleased section of `CHANGELOG.md`.
6. Run the checks below, then open a pull request against `main`.

## Checks (CI runs the same)

```bash
uv run ruff check .
uv run pytest
uv run --group docs mkdocs build --strict
```

- Unit tests don't need Redis.
- Integration tests (`tests/test_integration.py`) use `TIDE_TEST_REDIS_URL`, which defaults to `redis://localhost:6379/15`. They are **skipped** when Redis is unreachable, and also when that database already holds data, so they never flush keys they didn't create. Between tests they flush only that database.
- CI runs the suite on Python 3.11–3.14 against a Redis service container.

Preview the docs with `uv run --group docs mkdocs serve` (at <http://127.0.0.1:8000>).

## Code layout

See [docs/architecture.md](docs/architecture.md) and [AGENTS.md](AGENTS.md#layout-and-layering-rules). In short:

- `domain` has no dependencies.
- streaQ and Redis are imported only under `tide/adapters/`.
- The core package must not import FastAPI.

## Releasing (maintainers)

### One-time setup

1. **PyPI trusted publisher.** On <https://pypi.org/manage/account/publishing/>, add a *pending publisher* with these values:
    - PyPI project name: `tide-jobs`
    - Owner: `yubraaj11`, repository: `tide-jobs`
    - Workflow: `release.yml`, environment: `pypi`
2. **(Optional) TestPyPI.** Do the same on <https://test.pypi.org/manage/account/publishing/>, with environment `testpypi`.
3. **GitHub environments.** In the repo, go to *Settings → Environments* and create `pypi` (and `testpypi`). Adding yourself as a required reviewer on `pypi` makes every release wait for your approval.
4. **Docs site.** After the first run of the Docs workflow, go to *Settings → Pages* and set the source to the `gh-pages` branch.

No API token is stored anywhere. GitHub Actions proves its identity to PyPI over OIDC.

### Each release

```bash
uv version --bump minor        # or patch / major; updates pyproject.toml
# date the CHANGELOG entry, commit, merge to main
git tag "v$(uv version --short)"
git push origin "v$(uv version --short)"
```

The **Release** workflow then:

1. checks that the tag matches the version
2. runs `uv build`
3. runs `twine check --strict`
4. smoke-tests the wheel
5. runs `uv publish` to PyPI

To try a release on TestPyPI first, run the workflow by hand: *Actions → Release → Run workflow*.

### Manual fallback (from a laptop)

```bash
uv build
uv publish --token "$PYPI_TOKEN"     # a project-scoped token from pypi.org
```

PyPI never accepts the same version twice, so check the build (`uvx twine check --strict dist/*`) before you publish.
