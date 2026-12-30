"""Background worker: replies, deliveries, scheduled messages and calendar sync."""

import logging
import time
from collections.abc import Callable
from datetime import timedelta

import redis

from app.agents.runner import process_inbound
from app.config import get_settings
from app.database import SessionLocal
from app.integrations.google_calendar import push_pending
from app.models import CalendarFeed
from app.redis_client import HEARTBEAT_KEY, WAKE_KEY, get_redis
from app.services.automation import create_due_messages
from app.services.calendar_sync import sync_feed
from app.services.common import DomainError, utc_now
from app.services.messaging import deliver_queued

logger = logging.getLogger("worker")


def sync_due_feeds(session) -> int:
    due_before = utc_now() - timedelta(minutes=get_settings().calendar_sync_minutes)
    feeds = (
        session.query(CalendarFeed)
        .filter(
            CalendarFeed.is_active,
            CalendarFeed.last_synced_at.is_(None) | (CalendarFeed.last_synced_at < due_before),
        )
        .all()
    )
    for feed in feeds:
        # Wait five minutes between attempts, so a broken link is not requested every minute.
        if not get_redis().set(f"calendar-attempt:{feed.id}", "1", nx=True, ex=300):
            continue
        feed_id = feed.id
        try:
            sync_feed(session, feed, wait_seconds=1)
        except Exception as error:  # One calendar must not stop the others.
            session.rollback()
            if not isinstance(error, DomainError):
                logger.exception("Calendar %s was not synced", feed_id)
    return len(feeds)


def run_step(name: str, step: Callable) -> None:
    """Run one step in its own session, so a failure cannot stop the others."""
    try:
        with SessionLocal() as session:
            count = step(session)
        if count:
            logger.info("%s: %s", name, count)
    except Exception:
        logger.exception("%s failed", name)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # HTTP client logs would include private calendar links.
    for name in ("httpx", "httpx2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    next_slow_run = 0.0
    while True:
        run_step("Guest messages answered", process_inbound)
        if time.monotonic() >= next_slow_run:
            next_slow_run = time.monotonic() + 60
            run_step("Scheduled messages written", create_due_messages)
            run_step("Calendars synced", sync_due_feeds)
            run_step("Google Calendar events pushed", push_pending)
        run_step("Messages delivered", deliver_queued)
        try:
            get_redis().set(HEARTBEAT_KEY, utc_now().isoformat(), ex=180)
            get_redis().brpop(WAKE_KEY, timeout=10)
        except redis.RedisError:
            time.sleep(10)


if __name__ == "__main__":
    main()
