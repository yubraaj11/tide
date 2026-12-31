from datetime import UTC, datetime

import pytest
from crontab import CronTab

from tide.adapters.queue.worker import crontab

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)  # a Thursday


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"hour": 2, "minute": 0}, datetime(2027, 1, 1, 2, 0, tzinfo=UTC)),
        ({"minute": {0, 15, 30, 45}}, datetime(2026, 12, 31, 12, 15, tzinfo=UTC)),
        ({"weekday": "mon", "hour": 9, "minute": 0}, datetime(2027, 1, 4, 9, 0, tzinfo=UTC)),
        ({"weekday": 0, "hour": 9, "minute": 0}, datetime(2027, 1, 4, 9, 0, tzinfo=UTC)),
        ({"weekday": {5, 6}, "hour": 9, "minute": 0}, datetime(2027, 1, 2, 9, 0, tzinfo=UTC)),
        # day and weekday must both match: the first Friday the 1st
        ({"day": 1, "weekday": 4, "hour": 0, "minute": 0}, datetime(2027, 1, 1, tzinfo=UTC)),
        ({"day": 1, "weekday": 0, "hour": 0, "minute": 0}, datetime(2027, 2, 1, tzinfo=UTC)),
        ({"month": 3, "day": 5, "hour": 1, "minute": 2, "second": 3}, datetime(2027, 3, 5, 1, 2, 3, tzinfo=UTC)),
        ({"hour": 13}, datetime(2026, 12, 31, 13, 0, tzinfo=UTC)),
    ],
)
def test_crontab_next_run(fields, expected):
    assert CronTab(crontab(**fields)).next(now=NOW, return_datetime=True) == expected
