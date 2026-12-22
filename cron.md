---
description: "Schedule recurring Python jobs with Tide's @tide.cron: cron fields, time zones, result retention and common pitfalls such as unset minutes."
---

# Recurring (cron) jobs

```python
@tide.cron(hour=2, minute=0)                    # every day at 02:00
async def nightly_cleanup(ctx) -> None:
    ...

@tide.cron(minute={0, 15, 30, 45})              # every 15 minutes
async def refresh_cache(ctx) -> None:
    ...

@tide.cron(weekday="mon", hour=9, minute=0)     # Mondays at 09:00
async def weekly_digest(ctx) -> None:
    ...
```

`@tide.cron` accepts the keyword arguments of arq's [`cron`](https://arq-docs.helpmanual.io/#cron-jobs):

| Argument | Meaning |
|---|---|
| `month`, `day`, `weekday`, `hour`, `minute`, `second` | An int, or a set of ints, to match. `weekday` also accepts `"mon"`…`"sun"`. Unset fields match **any** value, except `second`, which defaults to `0`. |
| `run_at_startup` | Also run once when the worker starts |
| `unique` | Default `True`. Fires once across all workers, not once per worker. |
| `timeout`, `keep_result`, `max_tries` | Per-job overrides. `max_tries` defaults to `1`, and `keep_result` to `0` (no stored result). |
| `name` | Tide option: the registered name (default: the function name) |

## Things to know

- **Always set `minute`.** `@tide.cron(hour=2)` alone matches every minute from 02:00 to 02:59, so it fires 60 times.
- **Cron runs don't show up in results.** `keep_result` defaults to `0` for cron jobs. Pass `keep_result=3600` to see them on the dashboard.
- **Times are in the worker's local timezone** (the `TZ` environment variable), which is usually UTC in containers.
- **No automatic retries.** A cron job runs once per tick. For retries, make the cron job enqueue a regular `@tide.task`:

    ```python
    @tide.cron(hour=2, minute=0)
    async def nightly_trigger(ctx) -> None:
        await continue_with(ctx, "nightly_cleanup_task")

    @tide.task(max_tries=5)
    async def nightly_cleanup_task(ctx) -> None:
        ...
    ```

- **Missed ticks are not caught up.** If no worker is running at 02:00, that run is skipped.
- Cron jobs are registered on the worker only. Producers don't need to know about them.
