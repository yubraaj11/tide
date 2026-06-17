from arq.connections import RedisSettings

from tide.core.config import Settings


def build_redis_settings(settings: Settings) -> RedisSettings:
    """Translate our Settings into arq's RedisSettings.

    A DSN (e.g. redis://:pass@host:6379/0) wins if provided; otherwise the
    discrete host/port/database/password fields are used.
    """
    if settings.redis_dsn:
        return RedisSettings.from_dsn(settings.redis_dsn)
    return RedisSettings(
        host=settings.redis_host,
        port=settings.redis_port,
        database=settings.redis_database,
        password=settings.redis_password,
    )
