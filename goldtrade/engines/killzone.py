"""London/New York killzone helper."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time


@dataclass(slots=True, frozen=True)
class SessionWindow:
    name: str
    start_utc: time
    end_utc: time


class KillZoneEngine:
    windows = (
        SessionWindow("london", time(7, 0), time(10, 0)),
        SessionWindow("new_york", time(12, 0), time(16, 0)),
        SessionWindow("asia", time(0, 0), time(3, 0)),
    )

    def current_session(self, moment: datetime | None = None) -> str:
        current_moment = moment or datetime.now(tz=UTC)
        if current_moment.tzinfo is None:
            current_moment = current_moment.replace(tzinfo=UTC)
        current = current_moment.astimezone(UTC).time()
        for window in self.windows:
            if window.start_utc <= current <= window.end_utc:
                return window.name
        return "off_session"

    def is_killzone(self, moment: datetime | None = None) -> bool:
        return self.current_session(moment) in {"london", "new_york"}
