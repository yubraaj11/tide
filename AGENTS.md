# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Cursor, Copilot, ...) working in this repository. Humans should also read [CONTRIBUTING.md](CONTRIBUTING.md).

## What this is

tide-jobs is a library for durable, OOM-resilient background jobs for Python microservices, in the style of Hangfire. It is built on streaQ + Redis.

- Published on PyPI as `tide-jobs`, imported as `tide`.
- Supports Python ≥ 3.11 and Redis ≥ 7.0.
- Public API: `from tide import Tide, JobInfo, JobRecord, JobState, Retry, continue_with, with_retries`.
- FastAPI integration, which needs the `api` extra: `tide.adapters.api.monitoring`, `tide.adapters.api.dashboard`.

## Working principles (Karpathy guidelines)

These follow [Andrej Karpathy's observations](https://x.com/karpathy/status/2015883857489522876) on common LLM coding mistakes. They lean toward caution over speed. For trivial tasks, use judgment.

1. **Think before coding.** State your assumptions. If a request has more than one reading, name the readings instead of silently picking one. If something is unclear, stop and ask. Push back when a simpler approach exists.
2. **Simplicity first.** Write the minimum code that solves the problem. Don't add speculative features, single-use abstractions, unrequested configurability, or error handling for impossible cases. If 200 lines could be 50, rewrite it.
3. **Surgical changes.** Touch only what the task needs. Match the existing style. Don't refactor, reformat, or "improve" neighbouring code. Remove only the orphans your own change created. Mention unrelated dead code instead of deleting it. Every changed line should trace back to the request.
4. **Goal-driven execution.** Turn the task into checks you can verify ("fix the bug" becomes "write a failing test, then make it pass"). For multi-step work, state a short plan with a check for each step, and keep going until the checks pass. Report what you didn't do or couldn't verify.

## Commands (always via uv; never pip)

```bash
uv sync --all-groups --extra api           # set up / refresh the env
uv run ruff check .                        # lint (must pass)
uv run pytest                              # all tests
uv run pytest tests/test_app.py -q         # one file
uv run --group docs mkdocs build --strict  # docs (must pass)
uv build                                   # wheel + sdist
docker compose up --build                  # full local stack (TIDE_API_PORT to change port 8000)
```

Add dependencies with `uv add <pkg>`, or `uv add --group dev <pkg>`, or `uv add --optional api <pkg>`. Never edit `uv.lock` by hand. Commit it together with `pyproject.toml`.

## Layout and layering rules

```
tide/app.py                      Tide facade: registry, producer methods, worker_settings()
tide/domain/models/jobs.py       JobState, JobInfo, JobRecord: no imports from other tide layers
tide/ports/output/job_queue.py   JobQueuePort protocol
tide/adapters/queue/             streaQ/Redis implementation, retries, memory guard
tide/adapters/api/               FastAPI routers (optional extra)
tide/core/                       env Settings, logging config
tide/example/                    runnable demo used by Dockerfile/compose/deploy
tests/                           pytest (unit + Redis integration)
docs/                            MkDocs site (nav in mkdocs.yml)
docs_overrides/                  MkDocs theme template overrides
assets/                          logos and icons (README links to them by raw URL)
deploy/                          Kubernetes manifests
```

- `domain` has no dependencies on the other layers.
- streaq, coredis, and psutil are imported only under `tide/adapters/` and `tide/app.py`.
- **Nothing outside `tide/adapters/api/` and `tide/example/` may import FastAPI.** The core package must work without the `api` extra.
- When you add a producer method to `Tide`, add it to `JobQueuePort` and `StreaqJobQueue` too.

## Conventions

- Code must run on Python 3.11. Don't use 3.12+ features: PEP 695 `type` aliases, `class C[T]`, or `typing.override`.
- Use async everywhere. Tasks are `async def task(ctx, ...)`.
- Follow the existing style: type hints, small docstrings that explain *why*, and ruff with line length 110.
- Make minimal, surgical diffs. Don't reformat or rename code you aren't changing.
- Escape every dynamic value in dashboard HTML with `html.escape`, and URL-quote job ids in links.

## Tests

- Unit tests need no Redis. Integration tests (`tests/test_integration.py`) use `TIDE_TEST_REDIS_URL` (default `redis://localhost:6379/15`). They skip when Redis is unreachable **or when that database isn't empty**, and they flush that database between tests. streaQ also loads a function library into the server, which a flush doesn't remove. Never point them at a database that holds real data.
- Run end-to-end tests with an in-process worker: `run_worker_until_idle(tide)` in `tests/conftest.py`.
- Every behaviour change or bug fix needs a test. `pytest` uses `asyncio_mode = "auto"`, so you don't need `@pytest.mark.asyncio`.

## Docs and changelog

- Behaviour or API changes must update the matching page in `docs/` (and `docs/api-reference.md` for signatures), plus `CHANGELOG.md` under the unreleased section.
- `mkdocs build --strict` must pass. New pages go in the `nav` in `mkdocs.yml`.
- `README.md` is also the PyPI page, so links in it must be absolute URLs.

## Gotchas that have bitten us

- `tide.worker_settings()` snapshots the tasks registered so far. It must come after every `@tide.task` and `@tide.cron` in the module.
- streaQ enforces job timeouts outside the task. A timeout is a **final failure**, and `with_retries` never sees it.
- On SIGTERM, a worker with `shutdown_grace=0` cancels in-flight jobs at once (each cancel uses up an attempt). A worker with `shutdown_grace>0` maps to streaQ's `grace_period` and lets them finish first.
- streaQ keeps running jobs in the queue's stream until they finish, so `stats()` subtracts the running set.
- `StreaqJobQueue` and `worker.py` use private streaQ attributes (key names). That's why `streaq` is pinned to one major version. Its Redis keys contain the major version too, so an upgrade needs a drained queue.
- A coredis connection must be closed by the task that opened it. `StreaqJobQueue` holds it open in a task of its own.
- streaQ pickles results outside the task, so an unpicklable one would crash the worker. `_dumps` stores a failure instead.
- Blocking the event loop for over 60s makes other workers run the same job again.
- Cron fields that aren't set match **any** value: `hour=2` without `minute` fires 60 times.
- Arguments and results are pickled. Redis must be trusted.

## Branches and pull requests

- Branch from an up-to-date `main`: `<type>/<short-description>`, for example `feat/replace-arq-with-streaq`.
- Open pull requests against `main`. There are no `dev`, `qa` or `prod` branches in this workflow, and no sync branches.
- Use Conventional Commits, with `!` and a `BREAKING CHANGE:` footer for breaking changes.
- Push and open pull requests only when asked. Never merge them yourself.

## Naming

- In prose, titles and UI text the project is **tide-jobs**, its PyPI name. In code it stays `tide` (the import) and `Tide` (the class).

## Releasing

1. Bump `version` in `pyproject.toml` and date the `CHANGELOG.md` entry.
2. Tag `vX.Y.Z` and push the tag. `.github/workflows/release.yml` builds, checks, and publishes to PyPI with trusted publishing.

Agents must never push tags, publish packages, or run `uv publish` unless a human explicitly asks.
