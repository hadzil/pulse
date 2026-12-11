from datetime import datetime, timezone
import logging
import os
from typing import Protocol

from posthog import Posthog


logger = logging.getLogger(__name__)
DEFAULT_POSTHOG_HOST = "https://eu.i.posthog.com"
EVENT_PROPERTIES = {
    "signed_up": (),
    "list_created": ("list_id",),
    "task_added": ("list_id", "task_id"),
    "task_completed": ("list_id", "task_id"),
    "list_shared": ("list_id", "recipient_id"),
    "upgraded": (),
}


class Analytics(Protocol):
    def record(
        self, event: str, user_id: int, *, occurred_at: datetime, **properties: int
    ) -> None: ...


class NoopAnalytics:
    def record(
        self, event: str, user_id: int, *, occurred_at: datetime, **properties: int
    ) -> None:
        pass


class PostHogAnalytics:
    def __init__(self, client: Posthog):
        self.client = client

    def record(
        self, event: str, user_id: int, *, occurred_at: datetime, **properties: int
    ) -> None:
        allowed = EVENT_PROPERTIES.get(event)
        if allowed is None:
            return
        self.client.capture(
            event,
            distinct_id=str(user_id),
            timestamp=occurred_at.astimezone(timezone.utc),
            properties={
                name: properties[name]
                for name in allowed
                if type(properties.get(name)) is int
            },
            disable_geoip=True,
            options={"process_person_profile": False},
        )

    def shutdown(self) -> None:
        try:
            # The SDK drains its event queue before stopping its workers.
            self.client.shutdown()
        except Exception:
            logger.warning("PostHog analytics shutdown failed.")


def _delivery_failed(_error, _events):
    logger.warning("PostHog analytics batch delivery failed.")


def create_analytics() -> PostHogAnalytics | NoopAnalytics:
    key = os.getenv("POSTHOG_PROJECT_API_KEY", "").strip()
    if not key:
        return NoopAnalytics()

    try:
        client = Posthog(
            key,
            host=os.getenv("POSTHOG_HOST", "").strip() or DEFAULT_POSTHOG_HOST,
            on_error=_delivery_failed,
            timeout=3,
            max_retries=1,
        )
    except Exception:
        logger.warning("PostHog analytics initialization failed. Analytics disabled.")
        return NoopAnalytics()
    return PostHogAnalytics(client)
