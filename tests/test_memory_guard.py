import signal
from types import SimpleNamespace

from tide.adapters.queue import memory_guard
from tide.adapters.queue.memory_guard import MemoryGuard

MB = 1024 * 1024


def _guard(monkeypatch, limit_mb: int, rss_mb: int) -> tuple[MemoryGuard, list]:
    kills: list = []
    monkeypatch.setattr(memory_guard.os, "kill", lambda pid, sig: kills.append(sig))
    guard = MemoryGuard(limit_mb)
    monkeypatch.setattr(guard._process, "memory_info", lambda: SimpleNamespace(rss=rss_mb * MB))
    return guard, kills


def test_disabled_when_limit_is_zero(monkeypatch):
    guard, kills = _guard(monkeypatch, 0, 10_000)
    assert not guard.enabled
    guard.check()
    assert kills == []


def test_below_limit_does_nothing(monkeypatch):
    guard, kills = _guard(monkeypatch, 400, 399)
    guard.check()
    assert kills == []


def test_over_limit_sends_sigterm_once(monkeypatch):
    guard, kills = _guard(monkeypatch, 400, 400)
    guard.check()
    guard.check()
    assert kills == [signal.SIGTERM]
