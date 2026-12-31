import logging
import os
import signal

import psutil

logger = logging.getLogger(__name__)


class MemoryGuard:
    """Proactive OOM protection for a worker process.

    A pod is `OOMKilled` (SIGKILL, no cleanup, in-flight job lost mid-execution)
    when it exceeds its memory limit. This guard watches the process RSS and,
    once it crosses a *soft* limit set below the pod's hard limit, sends itself
    SIGTERM. streaQ then drains gracefully: it stops fetching new work, and any
    in-flight jobs are cancelled and re-queued (durable, retried later). The pod
    exits cleanly and Kubernetes restarts it with fresh memory.

    Net effect: a hard, work-losing OOM kill becomes a clean, work-preserving
    recycle. It cannot make a single runaway job fit in RAM — size the soft
    limit with enough headroom for one job's peak above steady state.
    """

    def __init__(self, soft_limit_mb: int) -> None:
        self._limit_bytes = soft_limit_mb * 1024 * 1024
        self._process = psutil.Process()
        self._triggered = False

    @property
    def enabled(self) -> bool:
        return self._limit_bytes > 0

    def check(self) -> None:
        """Inspect RSS; trigger a graceful recycle if over the soft limit."""
        if self._triggered or not self.enabled:
            return
        rss = self._process.memory_info().rss
        if rss >= self._limit_bytes:
            self._triggered = True
            logger.warning(
                "RSS %.0fMB crossed soft limit %.0fMB; draining for graceful "
                "recycle (SIGTERM)",
                rss / 1024 / 1024,
                self._limit_bytes / 1024 / 1024,
            )
            os.kill(os.getpid(), signal.SIGTERM)
