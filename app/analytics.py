from datetime import datetime
from typing import Protocol


class Analytics(Protocol):
    def record(
        self, event: str, user_id: int, *, occurred_at: datetime, **properties: int
    ) -> None: ...


class NoopAnalytics:
    def record(
        self, event: str, user_id: int, *, occurred_at: datetime, **properties: int
    ) -> None:
        pass
