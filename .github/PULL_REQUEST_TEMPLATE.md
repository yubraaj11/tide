## What and why

<!-- What does this change, and what problem does it solve? Link the issue: "Closes #123". -->

## Checklist

- [ ] `uv run ruff check .` passes
- [ ] `uv run pytest` passes (with Redis available, so integration tests ran)
- [ ] Tests added or updated for the change
- [ ] Docs in `docs/` updated, and `uv run --group docs mkdocs build --strict` passes
- [ ] `CHANGELOG.md` entry added under the unreleased version
- [ ] Dependencies changed only via `uv add` / `uv remove`, with `uv.lock` committed
