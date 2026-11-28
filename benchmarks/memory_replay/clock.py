"""Intercept wall-clock reads inside an isolated replay, using the UTC+8 calendar.

在独立重放中替换时钟读取，使用 UTC+8 日历。
"""
from __future__ import annotations

from contextlib import contextmanager
import datetime as dt
import sys

_DATE, _DATETIME = dt.date, dt.datetime
UTC8 = dt.timezone(dt.timedelta(hours=8))
_PACKAGES = {"app", "core", "maintain", "perceive", "recall", "services", "store", "webui"}


class Clock:
    """Advance the monotonically increasing simulated local clock / 单调推进模拟的本地时钟。"""

    def __init__(self, now: dt.datetime) -> None:
        self.now = now

    def set(self, now: dt.datetime) -> None:
        """Move to a later point, failing on future data entering an earlier query / 只允许前进，防止未来数据进入较早的查询。"""
        if now < self.now:
            raise ValueError("cannot rewind the replay clock")
        self.now = now

    @contextmanager
    def freeze(self):
        """Restore both direct and lazily imported time aliases on exit / 退出时恢复已导入及延迟导入的时间符号。"""
        clock = self

        class Day(_DATE):
            @classmethod
            def today(cls):
                return cls.fromordinal(clock.now.toordinal())

        class Moment(_DATETIME):
            @classmethod
            def now(cls, tz=None):
                now = cls.fromisoformat(clock.now.isoformat())
                return now if tz is None else now.replace(tzinfo=UTC8).astimezone(tz)

            @classmethod
            def today(cls):
                return cls.now()

            def timestamp(self):
                return _DATETIME.timestamp(self if self.tzinfo else self.replace(tzinfo=UTC8))

            def astimezone(self, tz=None):
                source = self if self.tzinfo else self.replace(tzinfo=UTC8)
                return _DATETIME.astimezone(source, tz or UTC8)

        def replace_aliases(prior, new):
            for name, module in tuple(sys.modules.items()):
                if module is None or name.partition(".")[0] not in _PACKAGES:
                    continue
                for key, value in tuple(vars(module).items()):
                    if value is prior:
                        setattr(module, key, new)

        replace_aliases(_DATE, Day)
        replace_aliases(_DATETIME, Moment)
        dt.date, dt.datetime = Day, Moment
        try:
            yield
        finally:
            dt.date, dt.datetime = _DATE, _DATETIME
            replace_aliases(Day, _DATE)
            replace_aliases(Moment, _DATETIME)
