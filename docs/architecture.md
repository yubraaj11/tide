---
description: "How tide-jobs is built: a ports-and-adapters design around streaQ and Redis, and how jobs flow from producers to workers."
---

# Architecture

```
               enqueue                         consume
  producer  ─────────────►  Redis (durable)  ◄────────────  worker process(es)
  (Tide)        JobQueuePort     queue / results              (streaQ + your tasks)
     ▲                              ▲                               │
     └──── monitoring / dashboard ──┴────── results, health ────────┘
```

## Job lifecycle

```
enqueue ──► DEFERRED ──(time passes)──► QUEUED ──► IN_PROGRESS ──► SUCCEEDED
              ▲                                        │
              └──────── retry with backoff ◄───────────┤
                                                       └──(last attempt)──► FAILED
```

1. `enqueue` writes the job (its pickled function name and arguments) to Redis, and adds its id to the queue: a Redis stream if it's due now, or a sorted set scored by run time if it's for later.
2. Workers move due jobs from the sorted set to the stream. A worker with a free slot claims a job through the stream's consumer group and runs it.
3. On success or final failure, the worker stores the result for `keep_result` seconds and removes the job from the queue.
4. On a retry, the job goes back to the sorted set with a later time and waits as `DEFERRED`.
5. Workers renew their claims while jobs run. If a worker dies, its claims go stale after 60 seconds and another worker picks the jobs up.

## Code layout (ports and adapters)

```
tide/
├── __init__.py                     public API
├── app.py                          Tide facade: registry, producer methods, worker settings
├── core/
│   ├── config.py                   Settings.from_env (used by Tide.from_env)
│   └── logging_config.py           optional coloured logging
├── domain/models/jobs.py           JobState, JobInfo, JobRecord (no dependencies)
├── ports/output/job_queue.py       JobQueuePort: the producer-side contract
├── adapters/
│   ├── queue/
│   │   ├── job_queue.py            StreaqJobQueue: implements JobQueuePort with streaQ/Redis
│   │   ├── worker.py               builds the streaQ worker, cron translation
│   │   ├── retries.py              Retry, with_retries, continue_with
│   │   ├── memory_guard.py         MemoryGuard (OOM resilience)
│   │   └── redis_settings.py       Settings -> Redis DSN
│   └── api/                        FastAPI integration (optional [api] extra)
│       ├── monitoring.py           JSON router
│       └── dashboard.py            HTML dashboard router
└── example/                        runnable demo (app.py = tasks + worker, api.py = FastAPI)
```

- `domain` has no dependencies on the other layers.
- The `ports` layer depends only on `domain`.
- The adapters are the only code that imports Redis or FastAPI.
- `Tide` (`app.py`) wires an adapter to the port and builds the streaQ worker.
- The core package never imports FastAPI, so pure producers and workers don't need it installed.
