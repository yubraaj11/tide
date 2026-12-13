# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

# Install dependencies first (cached) using only the lockfiles.
# --extra api adds FastAPI/uvicorn for the API role (the worker ignores them).
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev --extra api

# Then the application code (README/LICENSE are package metadata).
COPY README.md LICENSE ./
COPY tide ./tide
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra api

# Default command runs the API; the worker Deployment overrides it (see deploy/).
EXPOSE 8000
CMD ["uvicorn", "tide.example.api:app", "--host", "0.0.0.0", "--port", "8000"]
