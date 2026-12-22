---
description: "How Tide is built: a ports-and-adapters design around arq and Redis, and how jobs flow from producers to workers."
---

# Architecture

```
               enqueue                         consume
  producer  ─────────────►  Redis (durable)  ◄────────────  worker process(es)
  (Tide)        JobQueuePort     queue / results              (arq + your tasks)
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

1. `enqueue` writes the job (its pickled function name and arguments) to Redis, and adds its id to the queue's sorted set, scored by the time it should run.
2. A worker polls the sorted set, takes a lock on each due job (`arq:in-progress:<id>`), and runs it.
3. On success or final failure, the worker stores the result for `keep_result` seconds and removes the job from the queue.
4. On a retry, the job's score is pushed into the future and it waits as `DEFERRED`.
5. If a worker dies, the lock expires and another worker picks the job up again.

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
│   │   ├── job_queue.py            ArqJobQueue: implements JobQueuePort with arq/Redis
│   │   ├── retries.py              with_retries, continue_with
│   │   ├── memory_guard.py         MemoryGuard (OOM resilience)
│   │   └── redis_settings.py       Settings -> arq RedisSettings
│   └── api/                        FastAPI integration (optional [api] extra)
│       ├── monitoring.py           JSON router
│       └── dashboard.py            HTML dashboard router
└── example/                        runnable demo (app.py = tasks + worker, api.py = FastAPI)
```

- `domain` has no dependencies on the other layers.
- The `ports` layer depends only on `domain`.
- The adapters are the only code that imports arq, Redis, or FastAPI.
- `Tide` (`app.py`) wires an adapter to the port and builds arq's `WorkerSettings`.
- The core package never imports FastAPI, so pure producers and workers don't need it installed.
