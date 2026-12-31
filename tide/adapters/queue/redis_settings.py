from urllib.parse import quote

from tide.core.config import Settings


def build_redis_dsn(settings: Settings) -> str:
    """Return the Redis DSN for our Settings.

    A DSN (e.g. redis://:pass@host:6379/0) wins if provided; otherwise the
    discrete host/port/database/password fields are used.
    """
    if settings.redis_dsn:
        return settings.redis_dsn
    auth = f":{quote(settings.redis_password, safe='')}@" if settings.redis_password else ""
    return f"redis://{auth}{settings.redis_host}:{settings.redis_port}/{settings.redis_database}"
