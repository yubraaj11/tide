# CLAUDE.md

The project instructions for all agents live in AGENTS.md. Follow them:

@AGENTS.md

## Claude Code specifics

- Follow the **Karpathy guidelines** in AGENTS.md ("Working principles"): think before coding, simplicity first, surgical changes, goal-driven execution. If the `karpathy-guidelines` skill is available, it says the same thing.

- Before you report a change as done, run `uv run ruff check .`, `uv run pytest`, and, if you touched `docs/` or `mkdocs.yml`, `uv run --group docs mkdocs build --strict`. Report failures as they are.
- Put scratch files in the session scratchpad, not in the repo.
- A local Redis may belong to the user. Only the test database (`/15` by default) may be flushed, and only by the test fixtures.
- Git: branch from `main` and open PRs into `main`, as described in AGENTS.md. This replaces the `prod` / `dev` / `qa` sync-branch flow in the parent folder's CLAUDE.md, which doesn't apply to this repo.
- Ask before deleting files, rewriting a module wholesale, pushing, tagging, or publishing.
